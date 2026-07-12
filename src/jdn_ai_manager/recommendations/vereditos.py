"""
Vereditos por entidade — Head de Growth (evolucao do Diretor de Marketing IA).

Para cada CAMPANHA, CONJUNTO de anuncios, ANUNCIO, PUBLICO e CRIATIVO, gera
um veredito entre sete decisoes fixas:

    Continuar | Escalar | Reduzir orcamento | Pausar | Duplicar |
    Criar variacao | Excluir

Sempre com motivo explicito (nunca so numeros) e grau de confianca. Toda
decisao prioriza lucro/vendas (ROAS e volume de conversoes) e reducao de CPA,
conforme pedido.

*** REGRA INEGOCIAVEL: este modulo APENAS CLASSIFICA. Nao executa nenhuma
acao sobre a Meta — pausar/duplicar/excluir aqui sao RECOMENDACOES de texto,
nunca chamadas de API. A integracao com a Meta continua somente leitura. ***

Duas lentes de decisao distintas, aplicadas conforme o tipo de entidade:

- **Orcamento/entrega** (campanha, conjunto, anuncio): "quanto investir
  aqui" — Continuar/Escalar/Reduzir orcamento/Pausar/Duplicar, com base em
  CPA/ROAS vs `kpis_alvo` e frequencia.
- **Curadoria de ativo** (publico, criativo): "esse ativo em si ainda vale
  a pena, independente do orcamento atual" — Continuar/Duplicar/Criar
  variacao/Excluir, com base em saturacao (frequencia) e retorno.

Conjunto e Publico compartilham a mesma fonte de dados (`DesempenhoPublico`,
um por conjunto de anuncios), assim como Anuncio e Criativo
(`DesempenhoCriativo`) — mas respondem perguntas diferentes, por isso podem
chegar a vereditos diferentes para a mesma entidade.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from jdn_ai_manager.analytics.audience_analyzer import DesempenhoPublico
from jdn_ai_manager.analytics.campaign_analyzer import DesempenhoCampanha
from jdn_ai_manager.analytics.creative_analyzer import DesempenhoCriativo
from jdn_ai_manager.analytics.engine import RelatorioAnalise
from jdn_ai_manager.analytics.metrics import MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL, Metricas
from jdn_ai_manager.recommendations.models import Confianca
from jdn_ai_manager.recommendations.regras import (
    FREQUENCIA_MAXIMA_PADRAO,
    GASTO_MINIMO_PARA_DESPERDICIO,
    severidade_perdedora,
)
from jdn_ai_manager.utils.helpers import formatar_moeda, formatar_percentual

GASTO_MULTIPLICADOR_EXCLUIR = 2.0
"""Gasto >= GASTO_MINIMO_PARA_DESPERDICIO * este multiplicador, sem nenhuma
conversao, e forte o suficiente para recomendar EXCLUIR em vez de so PAUSAR."""


class Decisao7(str, Enum):
    CONTINUAR = "Continuar"
    ESCALAR = "Escalar"
    REDUZIR_ORCAMENTO = "Reduzir orcamento"
    PAUSAR = "Pausar"
    DUPLICAR = "Duplicar"
    CRIAR_VARIACAO = "Criar variacao"
    EXCLUIR = "Excluir"


@dataclass
class Veredito:
    """Veredito individual de uma entidade — nunca so um numero, sempre com motivo."""

    tipo_entidade: str  # "campanha" | "conjunto" | "anuncio" | "publico" | "criativo"
    entidade_id: str
    nome: str
    decisao: Decisao7
    motivo: str
    confianca: Confianca
    metricas_resumo: str


def _resumo_metricas(m: Metricas) -> str:
    cpa_txt = formatar_moeda(m.cpa) if m.cpa is not None else "sem conversao"
    roas_txt = f"{m.roas:.2f}" if m.roas is not None else "sem receita"
    return (
        f"gasto {formatar_moeda(m.gasto)}, {m.conversoes} conversao(oes), "
        f"CPA {cpa_txt}, ROAS {roas_txt}, CTR {formatar_percentual(m.ctr)}, frequencia {m.frequencia:.2f}"
    )


def _decidir_orcamento(m: Metricas, kpis_alvo: dict, freq_max: float) -> tuple[Decisao7, str, Confianca]:
    """
    Decisao de orcamento/entrega — usada para campanha, conjunto e anuncio.
    Prioriza sempre lucro (ROAS), volume de vendas (conversoes) e reducao de CPA.
    """
    if m.gasto == 0:
        return Decisao7.CONTINUAR, "Sem gasto registrado no periodo — nada a decidir ainda.", Confianca.BAIXA

    if m.conversoes == 0:
        if m.gasto >= GASTO_MINIMO_PARA_DESPERDICIO * GASTO_MULTIPLICADOR_EXCLUIR:
            return (
                Decisao7.EXCLUIR,
                f"{formatar_moeda(m.gasto)} gastos sem nenhuma conversao — muito acima do razoavel para continuar dando chance.",
                Confianca.ALTA,
            )
        if m.gasto >= GASTO_MINIMO_PARA_DESPERDICIO:
            return Decisao7.PAUSAR, f"{formatar_moeda(m.gasto)} gastos sem nenhuma conversao ate agora.", Confianca.MEDIA
        return (
            Decisao7.CONTINUAR,
            f"Gasto de {formatar_moeda(m.gasto)} ainda e baixo para julgar — sem conversao, mas tambem sem volume suficiente para descartar.",
            Confianca.BAIXA,
        )

    if m.conversoes < MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL:
        return (
            Decisao7.CONTINUAR,
            f"Apenas {m.conversoes} compra(s) registrada(s) — amostra insuficiente para confiar no CPA/ROAS "
            f"calculado ({_resumo_metricas(m)}; minimo recomendado: {MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL} compras). "
            "Aguarde mais dados antes de escalar ou reduzir orcamento.",
            Confianca.BAIXA,
        )

    cpa_max = kpis_alvo.get("cpa_maximo_aceitavel") or None
    roas_min = kpis_alvo.get("roas_minimo_aceitavel") or None
    if not (cpa_max or roas_min):
        return (
            Decisao7.CONTINUAR,
            f"Ha conversoes registradas ({_resumo_metricas(m)}), mas kpis_alvo nao configurado em config_evento.json "
            "para decidir escalar ou reduzir com precisao.",
            Confianca.BAIXA,
        )

    bate_cpa = cpa_max is None or (m.cpa is not None and m.cpa <= cpa_max)
    bate_roas = roas_min is None or (m.roas is not None and m.roas >= roas_min)

    if bate_cpa and bate_roas:
        roas_txt = f"{m.roas:.2f}" if m.roas is not None else "sem receita registrada"
        if m.frequencia >= freq_max:
            return (
                Decisao7.DUPLICAR,
                f"CPA {formatar_moeda(m.cpa)} e ROAS {roas_txt} dentro da meta, mas frequencia {m.frequencia:.2f} ja no "
                f"limite ({freq_max:.1f}) — duplique para um publico novo em vez de aumentar o mesmo.",
                Confianca.ALTA,
            )
        return (
            Decisao7.ESCALAR,
            f"CPA {formatar_moeda(m.cpa)} e ROAS {roas_txt} dentro da meta, com espaco de frequencia "
            f"({m.frequencia:.2f} de {freq_max:.1f}) — aumente o investimento.",
            Confianca.ALTA,
        )

    if bate_cpa or bate_roas:
        return (
            Decisao7.CONTINUAR,
            f"Atende parcialmente aos KPIs-alvo (CPA ou ROAS, nao os dois — {_resumo_metricas(m)}) — mantenha e monitore antes de mudar o orcamento.",
            Confianca.MEDIA,
        )

    severidade = severidade_perdedora(m, kpis_alvo)
    if severidade == "critica":
        return (
            Decisao7.PAUSAR,
            f"CPA e ROAS fora da meta com gasto relevante ({_resumo_metricas(m)}) — pause e reavalie antes de continuar investindo.",
            Confianca.ALTA,
        )
    return (
        Decisao7.REDUZIR_ORCAMENTO,
        f"CPA e ROAS fora da meta ({_resumo_metricas(m)}), mas ainda com pouco gasto acumulado — reduza e reavalie em poucos dias antes de pausar de vez.",
        Confianca.MEDIA,
    )


ROAS_PONTO_DE_EQUILIBRIO = 1.0
"""
ROAS abaixo disso significa que a receita atribuida nao cobre nem o proprio
gasto de ads — economicamente uma perda, mesmo com conversoes > 0. Usado
como piso absoluto quando `roas_minimo_aceitavel` nao esta configurado, para
que "ja provou retorno" nunca seja dito sobre um ativo que da prejuizo.
"""


def _decidir_ativo(m: Metricas, freq_max: float, roas_min: float | None = None) -> tuple[Decisao7, str, Confianca]:
    """
    Decisao de curadoria de ativo — usada para publico e criativo. Nao e
    sobre orcamento: e sobre se o ativo em si (segmentacao ou peca criativa)
    ainda vale a pena manter na "biblioteca" de testes.

    `roas_min`: limiar de ROAS considerado "retorno comprovado" — usa
    `roas_minimo_aceitavel` de kpis_alvo quando configurado, senao o ponto de
    equilibrio (1.0). Nunca recomenda Duplicar so por haver ROAS > 0: um ROAS
    de 0.77, por exemplo, significa que o ativo da prejuizo, nao retorno.
    """
    limiar = roas_min if roas_min else ROAS_PONTO_DE_EQUILIBRIO

    if m.gasto == 0:
        return Decisao7.CONTINUAR, "Sem gasto suficiente para avaliar este ativo ainda.", Confianca.BAIXA

    if m.frequencia >= freq_max:
        return (
            Decisao7.CRIAR_VARIACAO,
            f"Frequencia {m.frequencia:.2f} ja no limite ({freq_max:.1f}) — sinal de saturacao. Crie uma variacao antes que o desempenho caia.",
            Confianca.ALTA,
        )

    if m.conversoes == 0 and m.gasto >= GASTO_MINIMO_PARA_DESPERDICIO * GASTO_MULTIPLICADOR_EXCLUIR:
        return (
            Decisao7.EXCLUIR,
            f"{formatar_moeda(m.gasto)} gastos sem nenhuma conversao — considere excluir esse ativo do proximo ciclo de testes.",
            Confianca.MEDIA,
        )

    if 0 < m.conversoes < MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL:
        roas_txt = f"{m.roas:.2f}" if m.roas is not None else "sem receita registrada"
        return (
            Decisao7.CONTINUAR,
            f"Apenas {m.conversoes} compra(s) registrada(s) (ROAS {roas_txt}) — amostra insuficiente para confiar "
            f"no retorno (minimo recomendado: {MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL} compras). Aguardando mais dados antes de duplicar.",
            Confianca.BAIXA,
        )

    if m.conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL:
        if m.roas is not None and m.roas >= limiar:
            return (
                Decisao7.DUPLICAR,
                f"Ja provou retorno (ROAS {m.roas:.2f}, {m.conversoes} conversao(oes)) — duplique esse formato/segmentacao em uma nova campanha ou conjunto.",
                Confianca.MEDIA,
            )
        roas_txt = f"{m.roas:.2f}" if m.roas is not None else "sem receita registrada"
        return (
            Decisao7.CONTINUAR,
            f"{m.conversoes} conversao(oes), mas ROAS {roas_txt} fica abaixo do limiar de retorno comprovado ({limiar:.2f}) "
            "— gera conversao, mas nao cobre o proprio gasto de ads o suficiente para justificar duplicar ainda.",
            Confianca.MEDIA,
        )

    return Decisao7.CONTINUAR, f"Sem sinal forte para mudar ainda ({_resumo_metricas(m)}) — continue monitorando.", Confianca.BAIXA


def vereditos_campanhas(campanhas: list[DesempenhoCampanha], kpis_alvo: dict) -> list[Veredito]:
    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or FREQUENCIA_MAXIMA_PADRAO
    resultado = []
    for c in campanhas:
        decisao, motivo, confianca = _decidir_orcamento(c.metricas, kpis_alvo, freq_max)
        resultado.append(Veredito("campanha", c.campanha_id, c.nome, decisao, motivo, confianca, _resumo_metricas(c.metricas)))
    return resultado


def vereditos_conjuntos(publicos: list[DesempenhoPublico], kpis_alvo: dict) -> list[Veredito]:
    """Decisao de orcamento/entrega por conjunto de anuncios (cobre tambem o publico que ele carrega)."""
    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or FREQUENCIA_MAXIMA_PADRAO
    resultado = []
    for p in publicos:
        decisao, motivo, confianca = _decidir_orcamento(p.metricas, kpis_alvo, freq_max)
        resultado.append(Veredito("conjunto", p.adset_id, p.nome_conjunto, decisao, motivo, confianca, _resumo_metricas(p.metricas)))
    return resultado


def vereditos_anuncios(criativos: list[DesempenhoCriativo], kpis_alvo: dict) -> list[Veredito]:
    """Decisao de orcamento/entrega por anuncio (cobre tambem o criativo que ele usa)."""
    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or FREQUENCIA_MAXIMA_PADRAO
    resultado = []
    for cr in criativos:
        decisao, motivo, confianca = _decidir_orcamento(cr.metricas, kpis_alvo, freq_max)
        resultado.append(Veredito("anuncio", cr.ad_id, cr.nome_anuncio, decisao, motivo, confianca, _resumo_metricas(cr.metricas)))
    return resultado


def vereditos_publicos(publicos: list[DesempenhoPublico], kpis_alvo: dict) -> list[Veredito]:
    """Decisao de curadoria de audiencia — essa segmentacao continua valendo a pena?"""
    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or FREQUENCIA_MAXIMA_PADRAO
    roas_min = kpis_alvo.get("roas_minimo_aceitavel") or None
    resultado = []
    for p in publicos:
        decisao, motivo, confianca = _decidir_ativo(p.metricas, freq_max, roas_min)
        nome = p.publico.nome if p.publico else p.nome_conjunto
        resultado.append(Veredito("publico", p.adset_id, nome, decisao, motivo, confianca, _resumo_metricas(p.metricas)))
    return resultado


def vereditos_criativos(criativos: list[DesempenhoCriativo], kpis_alvo: dict) -> list[Veredito]:
    """Decisao de curadoria do ativo criativo — essa peca continua valendo a pena?"""
    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or FREQUENCIA_MAXIMA_PADRAO
    roas_min = kpis_alvo.get("roas_minimo_aceitavel") or None
    resultado = []
    for cr in criativos:
        decisao, motivo, confianca = _decidir_ativo(cr.metricas, freq_max, roas_min)
        nome = cr.criativo.nome if cr.criativo else cr.nome_anuncio
        resultado.append(Veredito("criativo", cr.ad_id, nome, decisao, motivo, confianca, _resumo_metricas(cr.metricas)))
    return resultado


def gerar_todos_vereditos(relatorio_analise: RelatorioAnalise | None, kpis_alvo: dict) -> dict[str, list[Veredito]]:
    """
    Gera os vereditos das cinco camadas (campanha/conjunto/anuncio/publico/
    criativo) a partir de um `RelatorioAnalise` ja calculado. Retorna um
    dicionario vazio (nao None) quando nao ha analise disponivel — cada
    chamador decide como comunicar a ausencia de dados.
    """
    if relatorio_analise is None:
        return {"campanha": [], "conjunto": [], "anuncio": [], "publico": [], "criativo": []}

    return {
        "campanha": vereditos_campanhas(relatorio_analise.campanhas, kpis_alvo),
        "conjunto": vereditos_conjuntos(relatorio_analise.todos_publicos, kpis_alvo),
        "anuncio": vereditos_anuncios(relatorio_analise.todos_criativos, kpis_alvo),
        "publico": vereditos_publicos(relatorio_analise.todos_publicos, kpis_alvo),
        "criativo": vereditos_criativos(relatorio_analise.todos_criativos, kpis_alvo),
    }


NOMES_TIPO_ENTIDADE = {
    "campanha": "Campanhas",
    "conjunto": "Conjuntos de anuncios",
    "anuncio": "Anuncios",
    "publico": "Publicos",
    "criativo": "Criativos",
}


def resumir_vereditos(vereditos_por_tipo: dict[str, list[Veredito]]) -> dict[str, dict[str, int]]:
    """Conta quantas entidades de cada tipo caem em cada decisao — usado em resumos rapidos (ex.: Plano de Acao)."""
    resumo: dict[str, dict[str, int]] = {}
    for tipo, lista in vereditos_por_tipo.items():
        contagem: dict[str, int] = {}
        for v in lista:
            contagem[v.decisao.value] = contagem.get(v.decisao.value, 0) + 1
        resumo[tipo] = contagem
    return resumo


def listar_vereditos_acionaveis(vereditos_por_tipo: dict[str, list[Veredito]], limite_por_tipo: int = 5) -> list[str]:
    """
    Lista entidades cujo veredito exige acao (qualquer decisao != Continuar),
    formatadas como texto pronto para exibir, priorizando as de maior
    confianca. Limitada por tipo para manter relatorios executivos enxutos —
    a lista completa fica disponivel via `python main.py diretor`.
    """
    ordem_confianca = {Confianca.ALTA: 0, Confianca.MEDIA: 1, Confianca.BAIXA: 2}
    linhas = []
    for tipo, lista in vereditos_por_tipo.items():
        acionaveis = sorted(
            [v for v in lista if v.decisao != Decisao7.CONTINUAR],
            key=lambda v: ordem_confianca[v.confianca],
        )
        restantes = len(acionaveis) - limite_por_tipo
        for v in acionaveis[:limite_por_tipo]:
            linhas.append(f"[{NOMES_TIPO_ENTIDADE.get(tipo, tipo)}] {v.nome}: {v.decisao.value} — {v.motivo}")
        if restantes > 0:
            linhas.append(f"[{NOMES_TIPO_ENTIDADE.get(tipo, tipo)}] +{restantes} outra(s) — ver 'python main.py diretor' para a lista completa.")
    return linhas
