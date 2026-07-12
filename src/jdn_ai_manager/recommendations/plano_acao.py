"""
Centro de Decisoes — GESTOR IA - PLANO DE ACAO.

Consolida o `RelatorioDiario` do `DiretorMarketingIA` (Etapa 7) em um unico
relatorio executivo de formato fixo, pensado para ser lido em menos de um
minuto e, no futuro, enviado automaticamente por WhatsApp/Telegram/E-mail
(por isso o renderizador padrao e texto simples, sem HTML/markdown pesado).

Este modulo NAO adiciona nenhuma nova fonte de dado alem do que
`analytics`/`prediction`/`sales`/`integrations.meta_ads` ja calculam — apenas
reformata e resume. Nenhuma acao e executada sobre a Meta.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from jdn_ai_manager.analytics.engine import RelatorioAnalise
from jdn_ai_manager.analytics.metrics import MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL, Metricas
from jdn_ai_manager.config.settings import EventoConfig
from jdn_ai_manager.integrations.meta_ads.pixels import PixelInfo
from jdn_ai_manager.prediction.goal_predictor import CenariosPrevisao, GoalPredictor
from jdn_ai_manager.recommendations.regras import GASTO_MINIMO_PARA_DESPERDICIO, severidade_perdedora
from jdn_ai_manager.recommendations.models import Prioridade, RelatorioDiario
from jdn_ai_manager.recommendations.vereditos import NOMES_TIPO_ENTIDADE, listar_vereditos_acionaveis, resumir_vereditos
from jdn_ai_manager.sales.sales_tracker import SalesTracker
from jdn_ai_manager.utils.helpers import formatar_moeda, formatar_percentual

_URGENCIA = {
    Prioridade.ALTA: "Imediata (hoje)",
    Prioridade.MEDIA: "Esta semana",
    Prioridade.BAIXA: "Quando possivel",
}

CTR_MINIMO_PADRAO = 1.0
"""Usado como alerta de CTR baixo quando ctr_minimo_aceitavel nao esta configurado."""

DIAS_SEM_DISPARO_PARA_ALERTA_PIXEL = 2


@dataclass
class ItemPrioridade:
    numero: int
    titulo: str
    descricao: str
    impacto_esperado: str
    urgencia: str
    responsavel: str
    confianca: str
    impacto_financeiro_estimado: float = 0.0


@dataclass
class PlanoDeAcao:
    """Estrutura de dados do 'GESTOR IA - PLANO DE ACAO' — ver `renderizar_plano_texto`."""

    data_referencia: date
    status_geral: str
    chance_meta_pct: int | None
    ingressos_vendidos: int
    meta_ingressos: int
    faltam: int
    receita: float
    investimento: float
    cpa_atual: float | None
    roas_atual: float | None
    prioridades: list[ItemPrioridade] = field(default_factory=list)
    campanhas_aumentar: list[str] = field(default_factory=list)
    campanhas_diminuir: list[str] = field(default_factory=list)
    campanhas_desligar: list[str] = field(default_factory=list)
    campanhas_criar: list[str] = field(default_factory=list)
    criativos_melhores: list[str] = field(default_factory=list)
    criativos_piores: list[str] = field(default_factory=list)
    criativos_saturados: list[str] = field(default_factory=list)
    criativos_criar_novos: list[str] = field(default_factory=list)
    publicos_escalar: list[str] = field(default_factory=list)
    publicos_testar: list[str] = field(default_factory=list)
    publicos_excluir: list[str] = field(default_factory=list)
    publicos_sobreposicao: list[str] = field(default_factory=list)
    alertas: dict[str, str] = field(default_factory=dict)
    previsao_hoje: int = 0
    previsao_7dias: int | None = None
    previsao_15dias: int | None = None
    previsao_data_evento: int | None = None
    resumo_executivo: str = ""
    vereditos_resumo: dict[str, dict[str, int]] = field(default_factory=dict)
    """Contagem de decisoes (Continuar/Escalar/.../Excluir) por tipo de entidade."""
    vereditos_acionaveis: list[str] = field(default_factory=list)
    """Entidades cujo veredito exige acao, ja formatadas — lista completa via 'python main.py diretor'."""


def _responsavel_por_tema(tema: str) -> str:
    tema_lower = tema.lower()
    if "criativo" in tema_lower:
        return "Time de criacao"
    if "risco" in tema_lower:
        return "Gestor de trafego + plataforma de ticketing"
    return "Gestor de trafego"


def _calcular_chance_meta(cenarios: CenariosPrevisao | None) -> int | None:
    """
    Heuristica transparente (nao um modelo estatistico) que converte os tres
    cenarios de `GoalPredictor` (pessimista/realista/otimista) em uma unica
    probabilidade percentual. Nunca retorna 0% ou 100% — o metodo e simples
    demais (3 pontos, nao uma distribuicao real) para justificar certeza
    absoluta em qualquer direcao.
    """
    if cenarios is None:
        return None
    if cenarios.pessimista.atingira_meta:
        return 90
    if cenarios.realista.atingira_meta:
        return 65
    if cenarios.otimista.atingira_meta:
        return 30
    if cenarios.meta_ingressos:
        razao = cenarios.otimista.projecao_ingressos_na_data_limite / cenarios.meta_ingressos
        if razao >= 0.8:
            return 15
        if razao >= 0.5:
            return 10
    return 5


def _calcular_status_geral(chance_pct: int | None, relatorio_analise: RelatorioAnalise | None, relatorio_diario: RelatorioDiario) -> str:
    """Status geral em 4 niveis fixos: Excelente / Bom / Atencao / Critico."""
    riscos = next((d for d in relatorio_diario.decisoes if d.tema == "Riscos identificados"), None)
    tem_risco_alto = bool(riscos and riscos.prioridade == Prioridade.ALTA)

    n_vencedoras = len(relatorio_analise.campanhas_vencedoras) if relatorio_analise else 0
    n_perdedoras = len(relatorio_analise.campanhas_perdedoras) if relatorio_analise else 0

    if chance_pct is None:
        return "Atencao"

    if chance_pct >= 80 and n_vencedoras >= n_perdedoras and not tem_risco_alto:
        return "Excelente"
    if chance_pct >= 50 and not tem_risco_alto:
        return "Bom"
    if chance_pct >= 20:
        return "Atencao"
    return "Critico"


def _campanhas_criar(relatorio_analise: RelatorioAnalise | None, kpis_alvo: dict) -> list[str]:
    """Recomenda nova campanha quando a melhor vencedora ja esta perto do limite de frequencia (sem espaco para so aumentar orcamento)."""
    if not relatorio_analise or not relatorio_analise.campanhas_vencedoras:
        return []
    melhor = max(relatorio_analise.campanhas_vencedoras, key=lambda d: d.metricas.roas or 0.0)
    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or 3.0
    if melhor.metricas.frequencia >= freq_max:
        return [f"Nova campanha espelhando '{melhor.nome}' com publico ampliado (frequencia atual {melhor.metricas.frequencia:.2f}, proxima do limite de {freq_max:.1f})."]
    return []


def _publicos_escalar(relatorio_analise: RelatorioAnalise | None, kpis_alvo: dict) -> list[str]:
    """
    Publicos com retorno REALMENTE comprovado — ROAS precisa superar o
    minimo aceitavel (ou ao menos o ponto de equilibrio 1.0, quando nao
    configurado). Um ROAS < 1.0 significa que o publico da prejuizo mesmo
    tendo conversoes, e nunca deveria aparecer aqui como candidato a escalar.

    Exige o mesmo minimo de amostra usado em todo o resto do sistema
    (`MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL`) — antes bastava 1 conversao,
    o que podia fazer este Plano de Acao recomendar "escalar" um publico que
    o Head de Growth (vereditos.py) classificaria como amostra insuficiente,
    uma contradicao entre duas secoes do mesmo relatorio executivo.
    """
    if not relatorio_analise:
        return []
    limiar = kpis_alvo.get("roas_minimo_aceitavel") or 1.0
    return [
        f"{d.nome_conjunto} (ROAS {d.metricas.roas:.2f})"
        for d in relatorio_analise.melhores_publicos
        if d.metricas.conversoes >= MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL
        and d.metricas.roas is not None
        and d.metricas.roas >= limiar
    ][:3]


def _publicos_testar(relatorio_analise: RelatorioAnalise | None, nomes_excluidos: set[str]) -> list[str]:
    """
    Sugere um publico para testar variacao, evitando contradizer a lista de
    exclusao (nunca sugere testar o mesmo conjunto recomendado para excluir)
    e sendo honesto quando o "melhor" candidato nao tem nenhuma conversao
    comprovada (o que, com a fila atual toda zerada, e o caso mais comum).
    """
    if not relatorio_analise or not relatorio_analise.melhores_publicos:
        return ["Aguardando dados suficientes para sugerir um novo teste de publico."]

    candidatos = [d for d in relatorio_analise.melhores_publicos if d.nome_conjunto not in nomes_excluidos]
    if not candidatos:
        return ["Nenhum candidato no momento — os publicos com melhor CTR ja estao na lista de exclusao por falta de conversao."]

    top = candidatos[0]
    if top.metricas.conversoes == 0:
        return [f"'{top.nome_conjunto}' tem o melhor CTR, mas nenhuma conversao comprovada ainda — teste variacoes com cautela, nao escale ainda."]
    if top.publico and top.publico.interesses:
        return [f"Variacao de '{top.nome_conjunto}' com interesses adjacentes aos ja usados."]
    return ["Teste um novo publico baseado no perfil de compradores reais, quando houver volume suficiente de vendas importadas."]


def _candidatos_publicos_excluir(relatorio_analise: RelatorioAnalise | None) -> list:
    if not relatorio_analise:
        return []
    return [
        d for d in relatorio_analise.piores_publicos
        if d.metricas.gasto >= GASTO_MINIMO_PARA_DESPERDICIO and d.metricas.conversoes == 0
    ]


def _publicos_sobreposicao(relatorio_analise: RelatorioAnalise | None) -> list[str]:
    """
    Heuristica APROXIMADA: compara faixa etaria + interesses apenas entre os
    publicos que o sistema ja rankeou (melhores + piores) — nao e a ferramenta
    oficial de Sobreposicao de Publico da Meta, que exige permissao/endpoint
    proprio. Use o Gerenciador de Anuncios para uma checagem completa.
    """
    if not relatorio_analise:
        return []
    candidatos = {
        d.nome_conjunto: d.publico
        for d in (relatorio_analise.melhores_publicos + relatorio_analise.piores_publicos)
        if d.publico and (d.publico.interesses or d.publico.faixa_etaria_min)
    }
    nomes = list(candidatos.keys())
    sobreposicoes = []
    for i in range(len(nomes)):
        for j in range(i + 1, len(nomes)):
            p1, p2 = candidatos[nomes[i]], candidatos[nomes[j]]
            mesma_idade = p1.faixa_etaria_min == p2.faixa_etaria_min and p1.faixa_etaria_max == p2.faixa_etaria_max
            interesses_comuns = set(p1.interesses) & set(p2.interesses)
            if mesma_idade and interesses_comuns:
                sobreposicoes.append(f"{nomes[i]} × {nomes[j]}: mesma faixa etaria, interesses em comum ({', '.join(list(interesses_comuns)[:3])}).")
    return sobreposicoes


def gerar_alertas(relatorio_analise: RelatorioAnalise | None, kpis_alvo: dict, pixels: list[PixelInfo] | None, agora: datetime) -> dict[str, str]:
    alertas: dict[str, str] = {}

    if pixels:
        mais_recente = max((p.ultimo_disparo_em for p in pixels if p.ultimo_disparo_em), default=None)
        if mais_recente is None:
            alertas["pixel"] = "Nenhum pixel com disparo registrado ainda."
        else:
            agora_utc = agora if agora.tzinfo else agora.replace(tzinfo=timezone.utc)
            dias_sem_disparo = (agora_utc - mais_recente.astimezone(timezone.utc)).days
            alertas["pixel"] = (
                f"Sem disparo ha {dias_sem_disparo} dia(s) — verifique se o pixel ainda esta ativo no site."
                if dias_sem_disparo >= DIAS_SEM_DISPARO_PARA_ALERTA_PIXEL
                else "OK — disparo recente."
            )
    else:
        alertas["pixel"] = "Nao verificado (Meta nao conectada, ou sem pixel associado a conta)."

    if relatorio_analise:
        r = relatorio_analise.resumo_geral
        alertas["purchase"] = (
            f"0 conversoes de Purchase com {formatar_moeda(r.gasto)} investidos — ver 'Riscos identificados'."
            if (r.gasto > 0 and r.conversoes == 0)
            else "OK — conversoes de Purchase sendo registradas."
        )
    else:
        alertas["purchase"] = "Nao verificado (Meta nao conectada)."

    if relatorio_analise:
        freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or 3.0
        acima = [c for c in relatorio_analise.campanhas if c.metricas.frequencia > freq_max]
        alertas["frequencia"] = f"{len(acima)} campanha(s) acima de {freq_max:.1f} de frequencia." if acima else "OK — frequencia dentro do limite."
    else:
        alertas["frequencia"] = "Nao verificado (Meta nao conectada)."

    if relatorio_analise and relatorio_analise.campanhas:
        cpms = [c.metricas.cpm for c in relatorio_analise.campanhas if c.metricas.gasto > 0]
        if cpms:
            media_cpm = sum(cpms) / len(cpms)
            acima = [c for c in relatorio_analise.campanhas if c.metricas.gasto > 0 and c.metricas.cpm > media_cpm * 1.5]
            alertas["cpm_alto"] = (
                f"{len(acima)} campanha(s) com CPM 50%+ acima da media da conta ({formatar_moeda(media_cpm)})." if acima else "OK — CPM dentro do esperado."
            )
        else:
            alertas["cpm_alto"] = "Sem dados suficientes."
    else:
        alertas["cpm_alto"] = "Nao verificado (Meta nao conectada)."

    if relatorio_analise:
        cpa_max = kpis_alvo.get("cpa_maximo_aceitavel") or None
        if cpa_max:
            acima = [c for c in relatorio_analise.campanhas if c.metricas.cpa and c.metricas.cpa > cpa_max]
            alertas["cpa_alto"] = f"{len(acima)} campanha(s) com CPA acima de {formatar_moeda(cpa_max)}." if acima else "OK — CPA dentro do limite configurado."
        else:
            alertas["cpa_alto"] = "cpa_maximo_aceitavel nao configurado em config_evento.json."
    else:
        alertas["cpa_alto"] = "Nao verificado (Meta nao conectada)."

    if relatorio_analise:
        ctr_min = kpis_alvo.get("ctr_minimo_aceitavel") or None
        limite = ctr_min or CTR_MINIMO_PADRAO
        abaixo = [c for c in relatorio_analise.campanhas if c.metricas.gasto > 0 and c.metricas.ctr < limite]
        sufixo = "" if ctr_min else f" (limiar padrao {CTR_MINIMO_PADRAO:.1f}% — configure ctr_minimo_aceitavel para um valor especifico)"
        alertas["ctr_baixo"] = f"{len(abaixo)} campanha(s) com CTR abaixo de {limite:.1f}%{sufixo}." if abaixo else f"OK — CTR acima de {limite:.1f}%{sufixo}."
    else:
        alertas["ctr_baixo"] = "Nao verificado (Meta nao conectada)."

    return alertas


def _previsoes_horizontes(
    sales_tracker: SalesTracker, meta_ingressos: int, evento_config: EventoConfig, data_referencia: date
) -> tuple[int, int | None, int | None, int | None]:
    hoje = sales_tracker.total_ingressos_vendidos()
    if not meta_ingressos or not sales_tracker.vendas:
        return hoje, None, None, None

    predictor = GoalPredictor(sales_tracker, meta_ingressos=meta_ingressos)
    c7 = predictor.prever_cenarios(data_limite=data_referencia + timedelta(days=7), data_referencia=data_referencia)
    c15 = predictor.prever_cenarios(data_limite=data_referencia + timedelta(days=15), data_referencia=data_referencia)

    data_evento = evento_config.data_evento or evento_config.data_limite_meta
    previsao_evento = None
    if data_evento and data_evento > data_referencia:
        c_evento = predictor.prever_cenarios(data_limite=data_evento, data_referencia=data_referencia)
        previsao_evento = round(c_evento.realista.projecao_ingressos_na_data_limite)

    return hoje, round(c7.realista.projecao_ingressos_na_data_limite), round(c15.realista.projecao_ingressos_na_data_limite), previsao_evento


def montar_plano_de_acao(
    relatorio_diario: RelatorioDiario,
    relatorio_analise: RelatorioAnalise | None,
    cenarios_previsao: CenariosPrevisao | None,
    sales_tracker: SalesTracker,
    evento_config: EventoConfig,
    data_referencia: date,
    pixels: list[PixelInfo] | None = None,
    agora: datetime | None = None,
) -> PlanoDeAcao:
    """Monta o Centro de Decisoes a partir do que ja foi calculado por analytics/prediction/sales/director."""
    kpis_alvo = evento_config.kpis_alvo
    agora = agora or datetime.now()

    vendidos = sales_tracker.total_ingressos_vendidos()
    meta = evento_config.meta_ingressos
    faltam = max(meta - vendidos, 0) if meta else 0
    receita = sales_tracker.total_arrecadado()

    resumo_meta: Metricas = relatorio_analise.resumo_geral if relatorio_analise else Metricas()
    investimento = resumo_meta.gasto
    cpa_atual = resumo_meta.cpa
    roas_atual = resumo_meta.roas

    chance_pct = _calcular_chance_meta(cenarios_previsao)
    status_geral = _calcular_status_geral(chance_pct, relatorio_analise, relatorio_diario)

    decisoes_ordenadas = relatorio_diario.decisoes_por_prioridade()
    prioridades = [
        ItemPrioridade(
            numero=i + 1,
            titulo=d.tema,
            descricao=d.diagnostico,
            impacto_esperado=d.impacto_esperado,
            urgencia=_URGENCIA[d.prioridade],
            responsavel=_responsavel_por_tema(d.tema),
            confianca=d.confianca.value,
            impacto_financeiro_estimado=d.impacto_financeiro_estimado,
        )
        for i, d in enumerate(decisoes_ordenadas[:5])
    ]

    campanhas_vencedoras_ordenadas = (
        sorted(relatorio_analise.campanhas_vencedoras, key=lambda d: d.metricas.roas or 0.0, reverse=True) if relatorio_analise else []
    )
    campanhas_aumentar = [
        f"{c.nome} (ROAS {c.metricas.roas:.2f})" if c.metricas.roas is not None else f"{c.nome} (CPA dentro da meta, sem receita confirmada ainda)"
        for c in campanhas_vencedoras_ordenadas[1:]
    ]
    campanhas_diminuir = (
        [c.nome for c in relatorio_analise.campanhas_perdedoras if severidade_perdedora(c.metricas, kpis_alvo) == "moderada"]
        if relatorio_analise else []
    )
    campanhas_desligar = (
        [c.nome for c in relatorio_analise.campanhas_perdedoras if severidade_perdedora(c.metricas, kpis_alvo) == "critica"]
        if relatorio_analise else []
    )
    campanhas_criar = _campanhas_criar(relatorio_analise, kpis_alvo)

    criativos_melhores = [d.criativo.nome if d.criativo else d.nome_anuncio for d in relatorio_analise.melhores_criativos] if relatorio_analise else []
    criativos_piores = (
        [d.criativo.nome if d.criativo else d.nome_anuncio for d in relatorio_analise.piores_criativos if d.metricas.gasto > 0]
        if relatorio_analise else []
    )
    criativos_saturados = (
        [d.criativo.nome if d.criativo else d.nome_anuncio for d in relatorio_analise.criativos_com_fadiga] if relatorio_analise else []
    )
    criativos_criar_novos = (
        [f"Produza {min(len(set(criativos_saturados) | set(criativos_piores)), 3)} novo(s) criativo(s) para substituir saturados/fracos."]
        if (criativos_saturados or criativos_piores) else []
    )

    candidatos_excluir = _candidatos_publicos_excluir(relatorio_analise)
    publicos_excluir = [f"{d.nome_conjunto} (gasto {formatar_moeda(d.metricas.gasto)}, 0 conversoes)" for d in candidatos_excluir]
    nomes_publicos_excluidos = {d.nome_conjunto for d in candidatos_excluir}

    previsao_hoje, previsao_7, previsao_15, previsao_evento = _previsoes_horizontes(sales_tracker, meta, evento_config, data_referencia)

    resumo_executivo = " ".join(relatorio_diario.resumo_executivo)

    vereditos_resumo = resumir_vereditos(relatorio_diario.vereditos)
    vereditos_acionaveis = listar_vereditos_acionaveis(relatorio_diario.vereditos, limite_por_tipo=3)

    return PlanoDeAcao(
        data_referencia=data_referencia,
        status_geral=status_geral,
        chance_meta_pct=chance_pct,
        ingressos_vendidos=vendidos,
        meta_ingressos=meta,
        faltam=faltam,
        receita=receita,
        investimento=investimento,
        cpa_atual=cpa_atual,
        roas_atual=roas_atual,
        prioridades=prioridades,
        campanhas_aumentar=campanhas_aumentar,
        campanhas_diminuir=campanhas_diminuir,
        campanhas_desligar=campanhas_desligar,
        campanhas_criar=campanhas_criar,
        criativos_melhores=criativos_melhores,
        criativos_piores=criativos_piores,
        criativos_saturados=criativos_saturados,
        criativos_criar_novos=criativos_criar_novos,
        publicos_escalar=_publicos_escalar(relatorio_analise, kpis_alvo),
        publicos_testar=_publicos_testar(relatorio_analise, nomes_publicos_excluidos),
        publicos_excluir=publicos_excluir,
        publicos_sobreposicao=_publicos_sobreposicao(relatorio_analise),
        alertas=gerar_alertas(relatorio_analise, kpis_alvo, pixels, agora),
        previsao_hoje=previsao_hoje,
        previsao_7dias=previsao_7,
        previsao_15dias=previsao_15,
        previsao_data_evento=previsao_evento,
        resumo_executivo=resumo_executivo,
        vereditos_resumo=vereditos_resumo,
        vereditos_acionaveis=vereditos_acionaveis,
    )


def _linha_lista(itens: list[str], vazio: str = "Nenhuma no momento.") -> str:
    if not itens:
        return f"  {vazio}"
    return "\n".join(f"  - {item}" for item in itens)


def renderizar_plano_texto(plano: PlanoDeAcao) -> str:
    """
    Renderiza o Centro de Decisoes como texto simples, no formato exato
    pedido: cabecalho fixo, blocos separados por linhas de traco. Pensado
    para ser copiavel diretamente em WhatsApp/Telegram/E-mail no futuro —
    por isso nao usa HTML nem markdown pesado (so os emojis pedidos).
    """
    L = []
    add = L.append

    add("===========================")
    add("GESTOR IA - PLANO DE ACAO")
    add("===========================")
    add("")
    add(f"Data: {plano.data_referencia.isoformat()}")
    add("")
    add(f"Status Geral do Evento: {plano.status_geral}")
    add("")
    add(f"Chance de bater a meta: {plano.chance_meta_pct}%" if plano.chance_meta_pct is not None else "Chance de bater a meta: dados insuficientes")
    add("")
    add(f"Ingressos vendidos: {plano.ingressos_vendidos}")
    add(f"Meta: {plano.meta_ingressos}")
    add(f"Faltam: {plano.faltam}")
    add("")
    add(f"Receita: {formatar_moeda(plano.receita)}")
    add(f"Investimento: {formatar_moeda(plano.investimento)}")
    add(f"CPA Atual: {formatar_moeda(plano.cpa_atual) if plano.cpa_atual is not None else '-'}")
    add(f"ROAS: {plano.roas_atual:.2f}" if plano.roas_atual is not None else "ROAS: -")

    for item in plano.prioridades:
        add("")
        add("-------------------------")
        add("")
        add(f"PRIORIDADE {item.numero}: {item.titulo}")
        add("")
        add(f"Descricao: {item.descricao}")
        add("")
        add(f"Impacto esperado: {item.impacto_esperado}")
        if item.impacto_financeiro_estimado:
            add(f"Impacto financeiro estimado: {formatar_moeda(item.impacto_financeiro_estimado)}")
        add("")
        add(f"Urgencia: {item.urgencia}")
        add("")
        add(f"Responsavel: {item.responsavel}")
        add("")
        add(f"Confianca: {item.confianca}")

    add("")
    add("-------------------------")
    add("")
    add("Vereditos por entidade (Head de Growth)")
    add("")
    for tipo, contagem in plano.vereditos_resumo.items():
        nome_tipo = NOMES_TIPO_ENTIDADE.get(tipo, tipo)
        if not contagem:
            add(f"{nome_tipo}: sem dados no periodo.")
            continue
        partes = ", ".join(f"{qtd} {decisao}" for decisao, qtd in contagem.items())
        add(f"{nome_tipo}: {partes}")
    add("")
    add("Requerem acao (motivo completo — lista integral em 'python main.py diretor'):")
    add(_linha_lista(plano.vereditos_acionaveis, vazio="Nenhuma entidade precisa de acao imediata."))

    add("")
    add("-------------------------")
    add("")
    add("Campanhas que devem:")
    add("")
    add("⬆ Aumentar orcamento")
    add(_linha_lista(plano.campanhas_aumentar))
    add("")
    add("⬇ Diminuir orcamento")
    add(_linha_lista(plano.campanhas_diminuir))
    add("")
    add("❌ Desligar")
    add(_linha_lista(plano.campanhas_desligar))
    add("")
    add("\U0001f195 Criar")
    add(_linha_lista(plano.campanhas_criar))

    add("")
    add("-------------------------")
    add("")
    add("Criativos")
    add("")
    add("Melhores:")
    add(_linha_lista(plano.criativos_melhores))
    add("")
    add("Piores:")
    add(_linha_lista(plano.criativos_piores))
    add("")
    add("Saturados:")
    add(_linha_lista(plano.criativos_saturados))
    add("")
    add("Criar novos:")
    add(_linha_lista(plano.criativos_criar_novos))

    add("")
    add("-------------------------")
    add("")
    add("Publicos")
    add("")
    add("Escalar:")
    add(_linha_lista(plano.publicos_escalar))
    add("")
    add("Testar:")
    add(_linha_lista(plano.publicos_testar))
    add("")
    add("Excluir:")
    add(_linha_lista(plano.publicos_excluir))
    add("")
    add("Sobreposicao (verificacao aproximada — use o Gerenciador de Anuncios para o oficial):")
    add(_linha_lista(plano.publicos_sobreposicao, vazio="Nenhuma sobreposicao aparente detectada."))

    add("")
    add("-------------------------")
    add("")
    add("Alertas")
    add("")
    add(f"Pixel: {plano.alertas.get('pixel', '-')}")
    add(f"Purchase: {plano.alertas.get('purchase', '-')}")
    add(f"Frequencia: {plano.alertas.get('frequencia', '-')}")
    add(f"CPM alto: {plano.alertas.get('cpm_alto', '-')}")
    add(f"CPA alto: {plano.alertas.get('cpa_alto', '-')}")
    add(f"CTR baixo: {plano.alertas.get('ctr_baixo', '-')}")

    add("")
    add("-------------------------")
    add("")
    add("Previsao")
    add("")
    add(f"Hoje: {plano.previsao_hoje}")
    add(f"7 dias: {plano.previsao_7dias if plano.previsao_7dias is not None else '-'}")
    add(f"15 dias: {plano.previsao_15dias if plano.previsao_15dias is not None else '-'}")
    add(f"Data do evento: {plano.previsao_data_evento if plano.previsao_data_evento is not None else '-'}")

    add("")
    add("-------------------------")
    add("")
    add("Resumo Executivo")
    add("")
    add(plano.resumo_executivo or "Sem resumo disponivel — configure kpis_alvo/orcamento/meta e importe vendas para um resumo completo.")
    add("")

    return "\n".join(L)
