"""
Relatorio diario do funil — visao operacional de Meta Ads + Meta Pixel,
complementada por diagnostico de funil (ViewContent/AddToCart/
InitiateCheckout) e, so como conferencia externa, os numeros digitados
manualmente em config_evento.json (sem CSV automatico/webhook/painel
tecnico de ticketing).

*** REGRAS INEGOCIAVEIS DESTE MODULO ***
1. Purchase e a conversao PRINCIPAL para compras/CPA/receita
   atribuida/ROAS/ranking de campanhas/recomendacoes de escalar e
   reduzir (ver `analytics/metrics.py`, `TIPOS_ACAO_VENDA`). ViewContent/
   AddToCart/InitiateCheckout continuam servindo so para diagnostico de
   funil (gargalo, fadiga, saturacao) — nunca como substituto de venda.
2. Nunca trata InitiateCheckout como venda.
3. Nunca calcula ROAS sem receita confirmada (ver `analytics/metrics.py`).
4. Nunca recomenda mudanca (escalar/reduzir/pausar/duplicar) com base em
   uma unica compra ou amostra insuficiente — ver
   `MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL` em `analytics/metrics.py`.
5. Vendas manuais (`vendas_manuais` em config_evento.json) sao usadas
   SOMENTE como conferencia externa (ritmo/meta/comparacao em nivel de
   CONTA) — nunca atribuidas a campanhas especificas e nunca substituem o
   Purchase da Meta como fonte de CPA/ROAS/ranking
   (ver `prediction/modo_manual.py`).
6. Sempre mostra o nivel de confianca de cada recomendacao.
7. Somente leitura — nenhuma acao e executada sobre a Meta.

Reaproveita tudo que ja existe (vereditos por entidade, tendencia entre
periodos, alertas de rastreamento, modo manual) — este modulo apenas
organiza no formato de relatorio pedido.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from jdn_ai_manager.analytics.engine import RelatorioAnalise
from jdn_ai_manager.analytics.metrics import Metricas
from jdn_ai_manager.analytics.tendencia import VariacaoMetrica, melhorando, piorando
from jdn_ai_manager.config.settings import EventoConfig
from jdn_ai_manager.integrations.meta_ads.pixels import PixelInfo
from jdn_ai_manager.prediction.modo_manual import (
    ComparacaoInvestimento,
    OrcamentoRestante,
    RitmoNecessario,
    calcular_orcamento_restante,
    calcular_ritmo_necessario,
    comparar_investimento,
)
from jdn_ai_manager.recommendations.models import Confianca
from jdn_ai_manager.recommendations.plano_acao import gerar_alertas
from jdn_ai_manager.recommendations.vereditos import NOMES_TIPO_ENTIDADE, Decisao7, Veredito
from jdn_ai_manager.utils.helpers import formatar_moeda, formatar_percentual

_ORDEM_CONFIANCA = {Confianca.ALTA: 0, Confianca.MEDIA: 1, Confianca.BAIXA: 2}


@dataclass
class RelatorioFunil:
    """Relatorio diario operando somente com sinais de funil (sem depender de Purchase)."""

    data_referencia: date
    metricas_gerais: Metricas | None = None
    """Metricas do periodo principal analisado (CTR/CPC/CPM/frequencia/funil) — de `RelatorioAnalise.resumo_geral`."""
    gasto_hoje: float | None = None
    gasto_ultimos_7_dias: float | None = None
    tendencia_melhorando: list[VariacaoMetrica] = field(default_factory=list)
    tendencia_piorando: list[VariacaoMetrica] = field(default_factory=list)
    melhor_campanha: str | None = None
    pior_campanha: str | None = None
    melhor_conjunto: str | None = None
    melhor_anuncio: str | None = None
    sinais_fadiga: list[str] = field(default_factory=list)
    sinais_saturacao: list[str] = field(default_factory=list)
    gargalo_funil: str = ""
    confianca_gargalo: Confianca = Confianca.BAIXA
    escalar: list[str] = field(default_factory=list)
    manter_resumo: str = ""
    reduzir: list[str] = field(default_factory=list)
    observar: list[str] = field(default_factory=list)
    testar: list[str] = field(default_factory=list)
    verificar_rastreamento: list[str] = field(default_factory=list)
    ritmo: RitmoNecessario | None = None
    comparacao_investimento: ComparacaoInvestimento | None = None
    orcamento_restante: OrcamentoRestante | None = None


def _flatten(todos_vereditos: dict[str, list[Veredito]]) -> list[Veredito]:
    return [v for lista in todos_vereditos.values() for v in lista]


def _fmt_veredito(v: Veredito) -> str:
    return f"[{NOMES_TIPO_ENTIDADE.get(v.tipo_entidade, v.tipo_entidade)}] {v.nome}: {v.decisao.value} ({v.confianca.value}) — {v.motivo}"


def _melhor_entidade(vereditos: list[Veredito]) -> str | None:
    positivos = sorted(
        [v for v in vereditos if v.decisao in (Decisao7.ESCALAR, Decisao7.DUPLICAR)],
        key=lambda v: _ORDEM_CONFIANCA[v.confianca],
    )
    return _fmt_veredito(positivos[0]) if positivos else None


def _pior_entidade(vereditos: list[Veredito]) -> str | None:
    negativos = sorted(
        [v for v in vereditos if v.decisao in (Decisao7.EXCLUIR, Decisao7.PAUSAR)],
        key=lambda v: _ORDEM_CONFIANCA[v.confianca],
    )
    return _fmt_veredito(negativos[0]) if negativos else None


def _gargalo_funil(relatorio_analise: RelatorioAnalise | None) -> tuple[str, Confianca]:
    """Identifica o estagio do funil (clique->pagina, pagina->carrinho, carrinho->checkout) com maior perda relativa."""
    if relatorio_analise is None:
        return "Meta Ads nao conectada — sem dados de funil para identificar o gargalo.", Confianca.BAIXA

    m = relatorio_analise.resumo_geral
    estagios = []
    if m.cliques and m.taxa_clique_para_pagina is not None:
        estagios.append(("Clique -> Pagina (ViewContent)", m.taxa_clique_para_pagina))
    if m.view_content and m.taxa_pagina_para_carrinho is not None:
        estagios.append(("Pagina -> Carrinho (AddToCart)", m.taxa_pagina_para_carrinho))
    if m.add_to_cart and m.taxa_carrinho_para_checkout is not None:
        estagios.append(("Carrinho -> Checkout (InitiateCheckout)", m.taxa_carrinho_para_checkout))

    if not estagios:
        return "Dados insuficientes (sem cliques/ViewContent/AddToCart no periodo) para identificar o gargalo do funil.", Confianca.BAIXA

    nome_estagio, pior_taxa = min(estagios, key=lambda t: t[1])
    motivo = f"{nome_estagio} tem a menor taxa de passagem entre os estagios medidos ({formatar_percentual(pior_taxa)})."
    confianca = Confianca.ALTA if len(estagios) == 3 else Confianca.MEDIA
    return motivo, confianca


def _sinais_por_tipo_e_decisao(vereditos: list[Veredito], tipo_entidade: str) -> list[str]:
    return [f"{v.nome}: {v.motivo}" for v in vereditos if v.tipo_entidade == tipo_entidade and v.decisao == Decisao7.CRIAR_VARIACAO]


def _observar(vereditos: list[Veredito], limite: int = 5) -> list[str]:
    """Entidades com decisao acionavel mas confianca baixa — vale acompanhar antes de agir com forca."""
    candidatos = [v for v in vereditos if v.decisao != Decisao7.CONTINUAR and v.confianca == Confianca.BAIXA]
    return [_fmt_veredito(v) for v in candidatos[:limite]]


def _verificar_rastreamento(relatorio_analise: RelatorioAnalise | None, kpis_alvo: dict, pixels: list[PixelInfo] | None, agora: datetime) -> list[str]:
    alertas = gerar_alertas(relatorio_analise, kpis_alvo, pixels, agora)
    linhas = []
    if "sem disparo" in alertas.get("pixel", "").lower() or "nao verificado" in alertas.get("pixel", "").lower():
        linhas.append(f"Pixel: {alertas['pixel']}")
    if not alertas.get("purchase", "").startswith("OK"):
        linhas.append(
            f"Purchase: {alertas['purchase']} — Purchase e a conversao principal do sistema; confirme com urgencia "
            "no Gerenciador de Eventos se o evento esta sendo recebido, ou se ha um problema de configuracao no "
            "Pixel/pagina de confirmacao (enquanto isso, CPA/ROAS/ranking ficam sem base confiavel)."
        )
    if not linhas:
        linhas.append("Nenhum problema de rastreamento detectado no momento.")
    return linhas


def montar_relatorio_funil(
    relatorio_analise: RelatorioAnalise | None,
    todos_vereditos: dict[str, list[Veredito]],
    tendencia: list[VariacaoMetrica],
    evento_config: EventoConfig,
    data_referencia: date,
    pixels: list[PixelInfo] | None = None,
    agora: datetime | None = None,
    gasto_hoje: float | None = None,
    gasto_ultimos_7_dias: float | None = None,
) -> RelatorioFunil:
    """
    Monta o relatorio diario do funil a partir do que ja foi calculado por
    analytics/prediction/recommendations. `gasto_hoje`/`gasto_ultimos_7_dias`
    sao opcionais porque exigem chamadas extras a Meta (nivel=account,
    date_preset="today"/"last_7d") que o chamador (CLI) faz e repassa aqui.
    """
    agora = agora or datetime.now()
    kpis_alvo = evento_config.kpis_alvo

    vereditos_flat = _flatten(todos_vereditos)
    vereditos_campanhas = todos_vereditos.get("campanha", [])
    vereditos_conjuntos = todos_vereditos.get("conjunto", [])
    vereditos_anuncios = todos_vereditos.get("anuncio", [])
    vereditos_publicos = todos_vereditos.get("publico", [])
    vereditos_criativos = todos_vereditos.get("criativo", [])

    gargalo_motivo, gargalo_confianca = _gargalo_funil(relatorio_analise)

    escalar = [_fmt_veredito(v) for v in vereditos_flat if v.decisao == Decisao7.ESCALAR]
    reduzir = [_fmt_veredito(v) for v in vereditos_flat if v.decisao in (Decisao7.REDUZIR_ORCAMENTO, Decisao7.PAUSAR, Decisao7.EXCLUIR)]
    testar = [_fmt_veredito(v) for v in vereditos_flat if v.decisao in (Decisao7.CRIAR_VARIACAO, Decisao7.DUPLICAR)]
    n_manter = sum(1 for v in vereditos_flat if v.decisao == Decisao7.CONTINUAR)
    manter_resumo = (
        f"{n_manter} entidade(s) sem sinal forte de mudanca — manter como esta e monitorar."
        if vereditos_flat else "Sem dados de campanhas ainda."
    )

    return RelatorioFunil(
        data_referencia=data_referencia,
        metricas_gerais=relatorio_analise.resumo_geral if relatorio_analise else None,
        gasto_hoje=gasto_hoje,
        gasto_ultimos_7_dias=gasto_ultimos_7_dias,
        tendencia_melhorando=melhorando(tendencia),
        tendencia_piorando=piorando(tendencia),
        melhor_campanha=_melhor_entidade(vereditos_campanhas),
        pior_campanha=_pior_entidade(vereditos_campanhas),
        melhor_conjunto=_melhor_entidade(vereditos_conjuntos),
        melhor_anuncio=_melhor_entidade(vereditos_anuncios),
        sinais_fadiga=_sinais_por_tipo_e_decisao(vereditos_criativos, "criativo"),
        sinais_saturacao=_sinais_por_tipo_e_decisao(vereditos_publicos, "publico"),
        gargalo_funil=gargalo_motivo,
        confianca_gargalo=gargalo_confianca,
        escalar=escalar,
        manter_resumo=manter_resumo,
        reduzir=reduzir,
        observar=_observar(vereditos_flat),
        testar=testar,
        verificar_rastreamento=_verificar_rastreamento(relatorio_analise, kpis_alvo, pixels, agora),
        ritmo=calcular_ritmo_necessario(evento_config, data_referencia),
        comparacao_investimento=comparar_investimento(evento_config),
        orcamento_restante=calcular_orcamento_restante(evento_config),
    )


def _lista_ou_vazio(itens: list[str], vazio: str) -> str:
    if not itens:
        return f"  {vazio}"
    return "\n".join(f"  - {item}" for item in itens)


def renderizar_relatorio_funil_texto(relatorio: RelatorioFunil) -> str:
    """Renderiza o relatorio diario do funil como texto simples."""
    L = []
    add = L.append

    add("===========================")
    add("RELATORIO DIARIO DO FUNIL")
    add("(Purchase como conversao principal — funil e dados manuais como apoio)")
    add("===========================")
    add("")
    add(f"Data: {relatorio.data_referencia.isoformat()}")

    add("")
    add("-------------------------")
    add("Metricas gerais")
    add("-------------------------")
    add(f"Gasto hoje: {formatar_moeda(relatorio.gasto_hoje) if relatorio.gasto_hoje is not None else 'nao verificado'}")
    add(f"Gasto ultimos 7 dias: {formatar_moeda(relatorio.gasto_ultimos_7_dias) if relatorio.gasto_ultimos_7_dias is not None else 'nao verificado'}")
    if relatorio.metricas_gerais:
        m = relatorio.metricas_gerais
        add(f"Compras (Purchase): {m.conversoes}")
        add(f"CPA: {formatar_moeda(m.cpa) if m.cpa is not None else 'sem compra registrada'}")
        add(f"Receita atribuida (Purchase): {formatar_moeda(m.receita)}")
        add(f"ROAS: {m.roas:.2f}" if m.roas is not None else "ROAS: sem receita confirmada")
        add(f"CTR: {formatar_percentual(m.ctr)}")
        add(f"CPC: {formatar_moeda(m.cpc)}")
        add(f"CPM: {formatar_moeda(m.cpm)}")
        add(f"Frequencia: {m.frequencia:.2f}")
        add(f"ViewContent: {m.view_content}")
        add(f"AddToCart: {m.add_to_cart}")
        add(f"InitiateCheckout: {m.initiate_checkout}")
        add(
            f"Custo por InitiateCheckout: {formatar_moeda(m.custo_por_initiate_checkout)}"
            if m.custo_por_initiate_checkout is not None else "Custo por InitiateCheckout: sem dados (0 InitiateCheckout no periodo)."
        )
    else:
        add("Meta Ads nao conectada — sem metricas gerais disponiveis.")

    add("")
    add("-------------------------")
    add("O que esta melhorando")
    add("-------------------------")
    if relatorio.tendencia_melhorando:
        for v in relatorio.tendencia_melhorando:
            add(f"  - {v.nome}: {v.valor_anterior:.2f} -> {v.valor_atual:.2f} ({v.variacao_pct:+.1f}%)")
    else:
        add("  Nenhuma metrica com melhora clara no periodo (ou dados insuficientes para comparar).")

    add("")
    add("-------------------------")
    add("O que esta piorando")
    add("-------------------------")
    if relatorio.tendencia_piorando:
        for v in relatorio.tendencia_piorando:
            add(f"  - {v.nome}: {v.valor_anterior:.2f} -> {v.valor_atual:.2f} ({v.variacao_pct:+.1f}%)")
    else:
        add("  Nenhuma metrica com piora clara no periodo (ou dados insuficientes para comparar).")

    add("")
    add("-------------------------")
    add("Melhores e piores")
    add("-------------------------")
    add(f"Melhor campanha: {relatorio.melhor_campanha or 'Nenhuma com sinal claro de destaque ainda.'}")
    add(f"Pior campanha: {relatorio.pior_campanha or 'Nenhuma com sinal claro de problema ainda.'}")
    add(f"Melhor conjunto: {relatorio.melhor_conjunto or 'Nenhum com sinal claro de destaque ainda.'}")
    add(f"Melhor anuncio: {relatorio.melhor_anuncio or 'Nenhum com sinal claro de destaque ainda.'}")

    add("")
    add("-------------------------")
    add("Sinais de fadiga (criativos) e saturacao (publicos)")
    add("-------------------------")
    add("Fadiga criativa:")
    add(_lista_ou_vazio(relatorio.sinais_fadiga, "Nenhum criativo com sinal de fadiga no momento."))
    add("Saturacao de publico:")
    add(_lista_ou_vazio(relatorio.sinais_saturacao, "Nenhum publico com sinal de saturacao no momento."))

    add("")
    add("-------------------------")
    add("Gargalo do funil")
    add("-------------------------")
    add(f"  {relatorio.gargalo_funil}")
    add(f"  Confianca: {relatorio.confianca_gargalo.value}")

    add("")
    add("-------------------------")
    add("O que escalar")
    add("-------------------------")
    add(_lista_ou_vazio(relatorio.escalar, "Nada pronto para escalar agressivamente ainda."))

    add("")
    add("-------------------------")
    add("O que manter")
    add("-------------------------")
    add(f"  {relatorio.manter_resumo}")

    add("")
    add("-------------------------")
    add("O que reduzir")
    add("-------------------------")
    add(_lista_ou_vazio(relatorio.reduzir, "Nada precisando de corte agora."))

    add("")
    add("-------------------------")
    add("O que observar (confianca baixa — acompanhar antes de agir com forca)")
    add("-------------------------")
    add(_lista_ou_vazio(relatorio.observar, "Nada em zona de duvida no momento."))

    add("")
    add("-------------------------")
    add("O que testar")
    add("-------------------------")
    add(_lista_ou_vazio(relatorio.testar, "Nenhuma sugestao de teste/variacao no momento."))

    add("")
    add("-------------------------")
    add("O que verificar no rastreamento")
    add("-------------------------")
    add(_lista_ou_vazio(relatorio.verificar_rastreamento, "Nada a verificar."))

    add("")
    add("-------------------------")
    add("Ritmo de vendas (dados manuais — nao atribuidos a campanhas)")
    add("-------------------------")
    if relatorio.ritmo:
        r = relatorio.ritmo
        add(f"  Vendidos: {r.vendidos} / Meta: {r.meta} / Faltam: {r.faltam}")
        add(f"  Dias restantes: {r.dias_restantes}")
        if r.media_diaria_necessaria is not None:
            add(f"  Media diaria necessaria: {r.media_diaria_necessaria:.1f}")
            add(f"  Vendas hoje: {r.vendas_hoje} — {'no ritmo' if r.no_ritmo else 'ABAIXO do ritmo necessario'}")
        else:
            add("  Sem dias restantes para calcular media diaria necessaria (prazo ja no limite ou vencido).")
        if r.projecao_no_ritmo_atual is not None:
            add(
                f"  Projecao ate o evento (se o ritmo de hoje se mantiver): {r.projecao_no_ritmo_atual} ingressos "
                f"({'atinge a meta' if r.atinge_meta_no_ritmo_atual else 'NAO atinge a meta'}) "
                "— baseado em 1 dia, ruidoso; use como sinal rapido, nao previsao precisa."
            )
    else:
        add("  Preencha meta_ingressos e vendas_manuais.vendas_acumuladas em config_evento.json para calcular o ritmo.")

    add("")
    add("-------------------------")
    add("Investimento x resultado geral (visao de conta — nao por campanha)")
    add("-------------------------")
    if relatorio.metricas_gerais and relatorio.metricas_gerais.receita:
        m = relatorio.metricas_gerais
        add(f"  Receita atribuida pela Meta (Purchase): {formatar_moeda(m.receita)}")
        add(f"  ROAS (Meta): {m.roas:.2f}" if m.roas is not None else "  ROAS (Meta): sem receita confirmada.")
    else:
        add("  Meta ainda nao atribuiu receita via Purchase no periodo — sem ROAS confiavel a partir da Meta.")
    add("  Conferencia externa (dados manuais digitados em config_evento.json — NAO atribuidos a campanhas):")
    if relatorio.comparacao_investimento:
        c = relatorio.comparacao_investimento
        add(f"    Investimento acumulado (manual): {formatar_moeda(c.investimento_acumulado)}")
        add(f"    Faturamento acumulado (manual): {formatar_moeda(c.faturamento_acumulado)}")
        add(f"    ROI geral (manual): {c.roi_geral:.2f}" if c.roi_geral is not None else "    ROI geral (manual): sem investimento informado.")
        add(
            f"    Custo medio por venda (manual): {formatar_moeda(c.custo_por_venda_geral)}"
            if c.custo_por_venda_geral is not None else "    Custo medio por venda (manual): sem dados suficientes."
        )
    else:
        add("    Preencha vendas_manuais.investimento_acumulado e/ou faturamento_acumulado em config_evento.json.")

    if relatorio.orcamento_restante:
        o = relatorio.orcamento_restante
        add(f"  Orcamento total planejado: {formatar_moeda(o.orcamento_total_ads)}")
        add(f"  Orcamento restante: {formatar_moeda(o.restante)} ({formatar_percentual(o.percentual_utilizado)} ja utilizado)")
    else:
        add("  Preencha orcamento.orcamento_total_ads em config_evento.json para acompanhar o orcamento restante.")

    add("")
    return "\n".join(L)
