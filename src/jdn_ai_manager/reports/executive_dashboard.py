"""
Dashboard executivo visual — evolucao do painel da Etapa 7 (Etapa 7.5).

Gera um dashboard HTML/CSS/JS autocontido (nenhum recurso externo, nenhuma
chamada de rede, nada publicado em lugar nenhum), no estilo Power BI/GA4/
Meta Ads Manager: cards de KPI, graficos SVG proprios (sem biblioteca
externa), tabela de campanhas com classificacao por cor, cards de
criativos/publicos, alertas e um resumo executivo curto.

Reaproveita 100% do que ja existe (`PlanoDeAcao`, `RelatorioFunil`,
`RelatorioAnalise`) — este modulo so decide COMO mostrar, nunca recalcula
metricas nem adiciona nova fonte de dado.

*** Somente leitura. Nenhuma acao e executada sobre a Meta a partir daqui. ***

Paleta e marcas seguem o metodo do skill de dataviz: 8 hues categoricas em
ordem fixa (uma por campanha, reaproveitada em todos os graficos), paleta de
status fixa (good/warning/serious/critical, nunca cor sozinha — sempre com
icone/rotulo), tema escuro como padrao (pedido explicito), com alternancia
para claro.
"""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

from jdn_ai_manager.analytics.campaign_analyzer import Classificacao, DesempenhoCampanha
from jdn_ai_manager.analytics.engine import RelatorioAnalise
from jdn_ai_manager.analytics.metrics import Metricas
from jdn_ai_manager.analytics.vendas_meta import VendasAutomaticas
from jdn_ai_manager.recommendations.aprendizado import Aprendizado, resumo_aprendizados_recentes
from jdn_ai_manager.recommendations.ideias_publico import CatalogoIdeias
from jdn_ai_manager.recommendations.linguagem_simples import (
    interpretar_cpa,
    interpretar_cpm,
    interpretar_ctr,
    interpretar_frequencia,
    interpretar_roas,
    resumo_ia_campanha,
)
from jdn_ai_manager.config.settings import EventoConfig
from jdn_ai_manager.recommendations.lab import (
    LABEL_CRIATIVO,
    LABEL_PUBLICO,
    AnaliseCriativo,
    AnalisePublico,
    PlanoEstrategico,
    SugestaoPublico,
    SugestaoTeste,
    calcular_nota_desempenho,
    diagnosticar_campanha,
    montar_ranking_campanhas,
)
from jdn_ai_manager.recommendations.plano_acao import PlanoDeAcao
from jdn_ai_manager.recommendations.relatorio_funil import RelatorioFunil
from jdn_ai_manager.recommendations.vereditos import ROAS_PONTO_DE_EQUILIBRIO
from jdn_ai_manager.utils.helpers import formatar_moeda, formatar_percentual

CAMINHO_PADRAO = Path("reports") / "dashboard.html"

_SLOTS_CATEGORICOS = [
    ("#2a78d6", "#3987e5"),  # 1 blue
    ("#1baf7a", "#199e70"),  # 2 aqua
    ("#eda100", "#c98500"),  # 3 yellow
    ("#008300", "#008300"),  # 4 green
    ("#4a3aa7", "#9085e9"),  # 5 violet
    ("#e34948", "#e66767"),  # 6 red
    ("#e87ba4", "#d55181"),  # 7 magenta
    ("#eb6834", "#d95926"),  # 8 orange
]

_STATUS_ICONE = {"good": "🟢", "warning": "🟡", "critical": "🔴"}
_STATUS_LABEL = {"good": "Excelente", "warning": "Atencao", "critical": "Critica"}

_CLASSIFICACAO_STATUS = {
    Classificacao.VENCEDORA: "good",
    Classificacao.NEUTRA: "warning",
    Classificacao.PERDEDORA: "critical",
}


def _esc(texto) -> str:
    return html.escape(str(texto))


def _fmt_num(v: float | int | None, casas: int = 2) -> str:
    return f"{v:.{casas}f}" if v is not None else "-"


def _status_alerta(chave: str, texto: str) -> str:
    if texto.strip().lower().startswith("ok"):
        return "good"
    if chave == "purchase":
        return "critical"
    return "warning"


def _cores_por_campanha(campanhas: list[DesempenhoCampanha]) -> dict[str, tuple[str, str]]:
    """Atribui uma cor fixa por campanha (ordem de primeira aparicao), reaproveitada em TODOS os graficos — a cor segue a entidade, nunca o rank."""
    cores: dict[str, tuple[str, str]] = {}
    for c in campanhas:
        if c.nome not in cores:
            cores[c.nome] = _SLOTS_CATEGORICOS[len(cores) % len(_SLOTS_CATEGORICOS)]
    return cores


# ----------------------------------------------------------------------
# Cards de KPI
# ----------------------------------------------------------------------

_BADGE_DADO = {
    "real": ("real", "real", "Ao vivo — Meta Ads"),
    "meta_purchase": ("real", "META PURCHASE", "Ao vivo — evento Purchase da Meta"),
    "manual": ("manual", "MANUAL", "Dado manual — config_evento.json"),
    "estimado": ("estimado", "ESTIMADO", "Estimativa — nao e dado medido"),
    "indisponivel": ("indisponivel", "indisponivel", "Indisponivel"),
}


def _badge_dado_html(tipo: str) -> str:
    slug, rotulo, titulo = _BADGE_DADO[tipo]
    return f'<span class="dado-badge dado-badge-{slug}" title="{_esc(titulo)}">{_esc(rotulo)}</span>'


def _kpi_card(icone: str, label: str, valor: str, caption: str = "", status: str | None = None, dado: str = "real") -> str:
    accent = f' data-status="{status}"' if status else ""
    caption_html = f'<div class="kpi-caption">{_esc(caption)}</div>' if caption else ""
    badge = _badge_dado_html(dado if valor != "-" else "indisponivel")
    return f"""
    <div class="kpi-card"{accent}>
      <div class="kpi-top"><span class="kpi-icon">{icone}</span><span class="kpi-label">{_esc(label)}</span>{badge}</div>
      <div class="kpi-value">{_esc(valor)}</div>
      {caption_html}
    </div>"""


def _montar_kpis(evento_config: EventoConfig, plano: PlanoDeAcao, funil: RelatorioFunil) -> str:
    m = funil.metricas_gerais
    ritmo = funil.ritmo

    gasto_hoje = formatar_moeda(funil.gasto_hoje) if funil.gasto_hoje is not None else "-"
    gasto_7d = formatar_moeda(funil.gasto_ultimos_7_dias) if funil.gasto_ultimos_7_dias is not None else "-"
    vendidos = evento_config.vendas_acumuladas
    cpa = formatar_moeda(m.cpa) if m and m.cpa is not None else "-"
    ctr = formatar_percentual(m.ctr) if m else "-"
    cpm = formatar_moeda(m.cpm) if m else "-"
    roas = f"{m.roas:.2f}" if m and m.roas is not None else "-"
    receita = formatar_moeda(m.receita) if m else "R$ 0,00"

    previsao = str(ritmo.projecao_no_ritmo_atual) if ritmo and ritmo.projecao_no_ritmo_atual is not None else "-"
    meta = str(ritmo.meta) if ritmo else (str(evento_config.meta_ingressos) if evento_config.meta_ingressos else "-")

    if ritmo and ritmo.media_diaria_necessaria is not None:
        no_ritmo = ritmo.no_ritmo
        ritmo_valor = f"{ritmo.vendas_hoje} / {ritmo.media_diaria_necessaria:.0f} por dia"
        ritmo_status = "good" if no_ritmo else "critical"
        ritmo_caption = "No ritmo necessario" if no_ritmo else "Abaixo do ritmo necessario"
    else:
        ritmo_valor, ritmo_status, ritmo_caption = "-", None, "Preencha meta_ingressos/data_limite_meta"

    chance = _chance_meta_pct(plano, funil)
    chance_status = "good" if (chance or 0) >= 60 else ("warning" if (chance or 0) >= 30 else "critical")

    ctr_min = evento_config.kpis_alvo.get("ctr_minimo_aceitavel") or 1.0
    cpa_max = evento_config.kpis_alvo.get("cpa_maximo_aceitavel") or None
    roas_min = evento_config.kpis_alvo.get("roas_minimo_aceitavel") or None

    cpa_explicado = interpretar_cpa(m.cpa, cpa_max) if m else "Meta Ads nao conectada."
    ctr_explicado = interpretar_ctr(m.ctr, ctr_min) if m else "Meta Ads nao conectada."
    cpm_explicado = interpretar_cpm(m.cpm) if m else "Meta Ads nao conectada."
    roas_explicado = interpretar_roas(m.roas, roas_min) if m else "Meta Ads nao conectada."

    return "".join([
        _kpi_card("💰", "Gasto hoje", gasto_hoje, dado="real"),
        _kpi_card("💰", "Gasto ultimos 7 dias", gasto_7d, dado="real"),
        _kpi_card("🎟️", "Ingressos vendidos", str(vendidos), "Dado manual — conferencia externa", dado="manual"),
        _kpi_card("🎯", "CPA", cpa, cpa_explicado, dado="real"),
        _kpi_card("📈", "CTR", ctr, ctr_explicado, dado="real"),
        _kpi_card("👀", "CPM", cpm, cpm_explicado, dado="real"),
        _kpi_card("🔥", "ROAS", roas, roas_explicado, dado="real"),
        _kpi_card("📊", "Receita", receita, "Atribuida pela Meta (Purchase)", dado="real"),
        _kpi_card("📅", "Previsao de vendas", previsao, "Projecao no ritmo atual — estimativa, nao e dado medido", dado="estimado"),
        _kpi_card("📅", "Meta do evento", meta, dado="manual"),
        _kpi_card("📉", "Ritmo atual", ritmo_valor, ritmo_caption, ritmo_status, dado="manual"),
        _kpi_card("📈", "Chance de bater a meta", f"{chance}%" if chance is not None else "-", status=chance_status, dado="estimado"),
    ])


def _chance_meta_pct(plano: PlanoDeAcao, funil: RelatorioFunil) -> int | None:
    """
    Usa `plano.chance_meta_pct` quando ha vendas via CSV importado (fonte mais
    precisa). Sem CSV (caso comum deste sistema), deriva uma estimativa
    transparente a partir do ritmo manual — nunca finge precisao que nao tem.
    """
    if plano.chance_meta_pct is not None:
        return plano.chance_meta_pct
    r = funil.ritmo
    if r is None or r.atinge_meta_no_ritmo_atual is None:
        return None
    if r.atinge_meta_no_ritmo_atual:
        return 70
    if r.projecao_no_ritmo_atual and r.meta:
        razao = r.projecao_no_ritmo_atual / r.meta
        if razao >= 0.8:
            return 40
        if razao >= 0.5:
            return 20
    return 10


# ----------------------------------------------------------------------
# Graficos SVG (sem biblioteca externa)
# ----------------------------------------------------------------------

def _bar_chart_svg(pontos: list[tuple[str, float]], cor: str, sufixo: str = "", vazio_msg: str = "Sem dados suficientes ainda.") -> str:
    pontos = [p for p in pontos if p[1] is not None]
    if not pontos:
        return f'<div class="empty-state">{_esc(vazio_msg)}</div>'

    maximo = max(v for _, v in pontos) or 1.0
    largura_total, altura_util = 600, 140
    n = len(pontos)
    gap = 4.0
    largura_barra = max((largura_total - gap * (n - 1)) / n, 4.0)

    barras, rotulos = [], []
    for i, (rotulo, valor) in enumerate(pontos):
        altura_barra = max((valor / maximo) * altura_util, 2.0) if maximo else 2.0
        x = i * (largura_barra + gap)
        y = altura_util - altura_barra
        barras.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{largura_barra:.1f}" height="{altura_barra:.1f}" rx="3" '
            f'fill="{cor}" class="chart-bar"><title>{_esc(rotulo)}: {valor:.2f}{sufixo}</title></rect>'
        )
        if n <= 14:
            rotulos.append(
                f'<text x="{x + largura_barra / 2:.1f}" y="{altura_util + 14}" class="chart-axis-label" '
                f'text-anchor="middle">{_esc(rotulo[-5:])}</text>'
            )

    return (
        f'<svg viewBox="0 0 {largura_total} {altura_util + 22}" class="chart-svg" role="img" '
        f'aria-label="Grafico de barras com {n} pontos">'
        f'<g>{"".join(barras)}'
        f'<line x1="0" y1="{altura_util}" x2="{largura_total}" y2="{altura_util}" class="chart-baseline"/>'
        f'{"".join(rotulos)}'
        "</g></svg>"
    )


def _campanhas_bar_chart_svg(campanhas: list[DesempenhoCampanha], extrator, cores: dict[str, tuple[str, str]], sufixo: str = "") -> str:
    pontos = []
    for c in campanhas:
        valor = extrator(c.metricas)
        if valor is None:
            continue
        pontos.append((c.nome, valor, cores.get(c.nome, _SLOTS_CATEGORICOS[0])[0]))

    if not pontos:
        return '<div class="empty-state">Sem dados suficientes ainda.</div>'

    maximo = max(v for _, v, _ in pontos) or 1.0
    largura_total, altura_util = 600, 140
    n = len(pontos)
    gap = 10.0
    largura_barra = max((largura_total - gap * (n - 1)) / n, 8.0)

    barras = []
    for i, (nome, valor, cor) in enumerate(pontos):
        altura_barra = max((valor / maximo) * altura_util, 2.0) if maximo else 2.0
        x = i * (largura_barra + gap)
        y = altura_util - altura_barra
        barras.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{largura_barra:.1f}" height="{altura_barra:.1f}" rx="3" '
            f'fill="{cor}" class="chart-bar"><title>{_esc(nome)}: {valor:.2f}{sufixo}</title></rect>'
        )

    return (
        f'<svg viewBox="0 0 {largura_total} {altura_util + 4}" class="chart-svg" role="img" '
        f'aria-label="Comparativo por campanha, {n} campanha(s)">'
        f'<g>{"".join(barras)}'
        f'<line x1="0" y1="{altura_util}" x2="{largura_total}" y2="{altura_util}" class="chart-baseline"/>'
        "</g></svg>"
    )


def _funil_svg(estagios: list[tuple[str, int]]) -> str:
    estagios = [(nome, valor) for nome, valor in estagios if valor is not None]
    if not estagios or estagios[0][1] == 0:
        return '<div class="empty-state">Sem dados de funil suficientes ainda.</div>'

    maximo = estagios[0][1] or 1
    linhas = []
    for i, (nome, valor) in enumerate(estagios):
        largura_pct = max((valor / maximo) * 100, 3.0)
        cor = _SLOTS_CATEGORICOS[0][0]
        opacidade = 1.0 - (i * 0.18)
        taxa_html = ""
        if i > 0 and estagios[i - 1][1]:
            taxa = valor / estagios[i - 1][1] * 100
            taxa_html = f'<span class="funil-taxa">{taxa:.1f}% do estagio anterior</span>'
        linhas.append(f"""
        <div class="funil-etapa">
          <div class="funil-rotulo"><strong>{_esc(nome)}</strong><span class="funil-valor">{valor:,}</span></div>
          <div class="funil-track"><div class="funil-fill" style="width:{largura_pct:.1f}%; background:{cor}; opacity:{opacidade:.2f}"></div></div>
          {taxa_html}
        </div>""".replace(",", "."))
    return "".join(linhas)


# ----------------------------------------------------------------------
# Tabela de campanhas
# ----------------------------------------------------------------------

def _tabela_campanhas(campanhas: list[DesempenhoCampanha]) -> str:
    if not campanhas:
        return '<div class="empty-state">Meta Ads nao conectada, ou sem campanhas no periodo analisado.</div>'

    linhas = []
    for c in campanhas:
        m = c.metricas
        status = _CLASSIFICACAO_STATUS.get(c.classificacao, "warning")
        linhas.append(f"""
        <tr>
          <td>{_esc(c.nome)}</td>
          <td><span class="pill pill-{status}">{_STATUS_ICONE[status]} {_STATUS_LABEL[status]}</span></td>
          <td class="num">{formatar_moeda(m.cpa) if m.cpa is not None else '-'}</td>
          <td class="num">{formatar_percentual(m.ctr)}</td>
          <td class="num">{f'{m.roas:.2f}' if m.roas is not None else '-'}</td>
          <td class="num">{m.frequencia:.2f}</td>
          <td class="num">{formatar_moeda(m.gasto)}</td>
          <td class="num">{formatar_moeda(m.receita)}</td>
        </tr>""")

    return f"""
    <div class="table-wrap">
    <table class="tabela-campanhas">
      <thead><tr>
        <th>Nome</th><th>Classificacao</th><th>CPA</th><th>CTR</th><th>ROAS</th>
        <th>Frequencia</th><th>Gasto</th><th>Receita</th>
      </tr></thead>
      <tbody>{"".join(linhas)}</tbody>
    </table>
    </div>"""


# ----------------------------------------------------------------------
# Cards de listas (criativos / publicos / alertas)
# ----------------------------------------------------------------------

def _lista_card(titulo: str, itens: list[str], status: str, vazio: str = "Nenhum no momento.") -> str:
    corpo = "".join(f"<li>{_esc(item)}</li>" for item in itens) if itens else f'<li class="vazio">{_esc(vazio)}</li>'
    return f"""
    <div class="lista-card" data-status="{status}">
      <h3>{_esc(titulo)}</h3>
      <ul>{corpo}</ul>
    </div>"""


def _montar_alertas(alertas: dict[str, str]) -> str:
    rotulos = {
        "pixel": "Pixel", "purchase": "Purchase", "frequencia": "Frequencia",
        "cpa_alto": "CPA alto", "ctr_baixo": "CTR baixo", "cpm_alto": "CPM alto",
    }
    linhas = []
    for chave, rotulo in rotulos.items():
        texto = alertas.get(chave, "Nao verificado.")
        status = _status_alerta(chave, texto)
        linhas.append(f"""
        <div class="alerta-linha" data-status="{status}">
          <span class="alerta-icone">{_STATUS_ICONE[status]}</span>
          <span class="alerta-rotulo">{_esc(rotulo)}</span>
          <span class="alerta-texto">{_esc(texto)}</span>
        </div>""")
    return "".join(linhas)


# ----------------------------------------------------------------------
# Resumo executivo (max 10 linhas, direto ao ponto)
# ----------------------------------------------------------------------

def _resumo_executivo_dashboard(plano: PlanoDeAcao, funil: RelatorioFunil) -> list[str]:
    linhas = []

    acao_hoje = plano.prioridades[0].descricao if plano.prioridades else "Sem prioridade critica identificada hoje."
    linhas.append(f"O que fazer hoje: {acao_hoje}")

    linhas.append(f"Aumentar orcamento: {', '.join(plano.campanhas_aumentar) if plano.campanhas_aumentar else 'nenhuma campanha ainda — sem retorno comprovado suficiente'}.")
    linhas.append(f"Diminuir orcamento: {', '.join(plano.campanhas_diminuir) if plano.campanhas_diminuir else 'nenhuma no momento'}.")
    linhas.append(f"Pausar: {', '.join(plano.campanhas_desligar) if plano.campanhas_desligar else 'nenhuma no momento'}.")

    criativo = plano.criativos_criar_novos[0] if plano.criativos_criar_novos else "Nenhum criativo novo necessario agora."
    linhas.append(f"Criativo a produzir: {criativo}")

    publico = plano.publicos_testar[0] if plano.publicos_testar else "Nenhum publico novo pronto para testar ainda."
    linhas.append(f"Publico a testar: {publico}")

    riscos_ativos = [f"{r}: {t}" for r, t in plano.alertas.items() if not t.lower().startswith("ok")]
    linhas.append(f"Maior risco: {riscos_ativos[0] if riscos_ativos else 'nenhum risco critico identificado no momento'}.")

    impacto_total = sum(p.impacto_financeiro_estimado for p in plano.prioridades)
    linhas.append(f"Impacto financeiro estimado das acoes acima: {formatar_moeda(impacto_total) if impacto_total else 'nao quantificado com os dados atuais'}.")

    return linhas[:10]


# ----------------------------------------------------------------------
# Central de Campanhas
# ----------------------------------------------------------------------

def _nota_pill(nota: int | None) -> str:
    if nota is None:
        return '<span class="pill pill-warning">⚫ -</span>'
    status = "good" if nota >= 70 else ("warning" if nota >= 45 else "critical")
    return f'<span class="pill pill-{status}">{nota}</span>'


def _acao_recomendada_campanha(diag) -> str:
    if diag.pausar == "Sim":
        return "Pausar"
    if diag.escalar.startswith("Sim"):
        return "Escalar"
    if diag.reduzir == "Sim":
        return "Reduzir"
    return "Manter / observar"


def _melhor_pior_campanha(campanhas: list[DesempenhoCampanha], kpis_alvo: dict, cpm_medio: float | None) -> tuple[tuple[str, int] | None, tuple[str, int] | None]:
    """(nome, nota) da melhor e da pior campanha com nota calculavel — reaproveitado pela Central de Campanhas e pela Home."""
    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or 3.0
    melhor, pior = None, None
    for c in campanhas:
        nota, _ = calcular_nota_desempenho(c.metricas, kpis_alvo, cpm_medio, freq_max)
        if nota is None:
            continue
        if melhor is None or nota > melhor[1]:
            melhor = (c.nome, nota)
        if pior is None or nota < pior[1]:
            pior = (c.nome, nota)
    return melhor, pior


def _central_campanhas_html(campanhas: list[DesempenhoCampanha], kpis_alvo: dict, cpm_medio: float | None) -> str:
    if not campanhas:
        return '<div class="empty-state">Meta Ads nao conectada, ou sem campanhas no periodo analisado.</div>'

    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or 3.0
    linhas = []
    escalaveis = criticas = saturadas = sem_conversao = 0
    melhor, pior = None, None
    for c in campanhas:
        m = c.metricas
        nota, _ = calcular_nota_desempenho(m, kpis_alvo, cpm_medio, freq_max)
        diag = diagnosticar_campanha(c, None, kpis_alvo)
        acao = _acao_recomendada_campanha(diag)
        if acao == "Escalar":
            escalaveis += 1
        if diag.pausar == "Sim":
            criticas += 1
        if m.frequencia >= freq_max:
            saturadas += 1
        if m.conversoes == 0 and m.gasto > 0:
            sem_conversao += 1
        if nota is not None and (melhor is None or nota > melhor[1]):
            melhor = (c.nome, nota)
        if nota is not None and (pior is None or nota < pior[1]):
            pior = (c.nome, nota)

        linhas.append(f"""
        <tr>
          <td>{_esc(c.nome)}</td>
          <td class="num">{formatar_moeda(m.gasto)}</td>
          <td class="num">{m.alcance:,}</td>
          <td class="num">{m.impressoes:,}</td>
          <td class="num">{m.frequencia:.2f}</td>
          <td class="num">{formatar_moeda(m.cpm)}</td>
          <td class="num">{formatar_moeda(m.cpc)}</td>
          <td class="num">{formatar_percentual(m.ctr)}</td>
          <td class="num">{m.view_content:,}</td>
          <td class="num">{m.add_to_cart:,}</td>
          <td class="num">{m.initiate_checkout:,}</td>
          <td class="num">{m.conversoes:,}</td>
          <td class="num">{formatar_moeda(m.cpa) if m.cpa is not None else '-'}</td>
          <td class="num">{f'{m.roas:.2f}' if m.roas is not None else '-'}</td>
          <td class="num">{formatar_moeda(m.receita)}</td>
          <td>{_nota_pill(nota)}</td>
          <td><span class="pill pill-{_CLASSIFICACAO_STATUS.get(c.classificacao, 'warning')}">{_STATUS_ICONE[_CLASSIFICACAO_STATUS.get(c.classificacao, 'warning')]} {c.classificacao.value.capitalize()}</span></td>
          <td>{_esc(acao)}</td>
        </tr>""".replace(",", "."))

    resumo = "".join([
        _kpi_card("🏆", "Melhor campanha", melhor[0] if melhor else "-", f"Nota {melhor[1]}" if melhor else "", dado="real"),
        _kpi_card("📉", "Pior campanha", pior[0] if pior else "-", f"Nota {pior[1]}" if pior else "", dado="real"),
        _kpi_card("📈", "Escalaveis", str(escalaveis), dado="real"),
        _kpi_card("🔴", "Criticas", str(criticas), dado="real"),
        _kpi_card("🟠", "Saturadas", str(saturadas), dado="real"),
        _kpi_card("⚫", "Sem conversao", str(sem_conversao), dado="real"),
    ])

    tabela = f"""
    <div class="table-wrap">
    <div class="tabela-toolbar"><input type="search" class="tabela-busca" data-target="tabela-campanhas" placeholder="Buscar campanha..." aria-label="Buscar campanha" /></div>
    <table class="tabela-campanhas tabela-lab" data-sortable="true" id="tabela-campanhas">
      <thead><tr>
        <th>Nome</th><th>Gasto</th><th>Alcance</th><th>Impressoes</th><th>Frequencia</th><th>CPM</th><th>CPC</th><th>CTR</th>
        <th>ViewContent</th><th>AddToCart</th><th>InitiateCheckout</th><th>Purchase</th><th>CPA</th><th>ROAS</th><th>Receita</th>
        <th>Nota</th><th>Classificacao</th><th>Acao recomendada</th>
      </tr></thead>
      <tbody>{"".join(linhas)}</tbody>
    </table>
    </div>"""

    resumos_ia = "".join(
        f'<div class="resumo-ia-campanha-card"><h4>{_esc(c.nome)}</h4><p>{_esc(resumo_ia_campanha(c.nome, c.metricas.ctr, c.metricas.cpa, c.metricas.roas, c.metricas.frequencia, c.metricas.conversoes, c.metricas.gasto, kpis_alvo, freq_max))}</p></div>'
        for c in campanhas if c.metricas.gasto > 0
    )
    resumos_html = f'<h3 class="sub-secao-titulo">Resumo da IA por campanha</h3><div class="cards-grid">{resumos_ia}</div>' if resumos_ia else ""

    return f'<div class="kpi-grid kpi-grid-4">{resumo}</div>{tabela}{resumos_html}'


# ----------------------------------------------------------------------
# Central de Publicos
# ----------------------------------------------------------------------

def _recomendacao_publico(a: AnalisePublico, freq_max: float) -> str:
    if a.metricas.frequencia >= freq_max:
        return "Criar variacao / ampliar alcance"
    if a.classificacao in ("excelente", "bom"):
        return "Escalar"
    if a.classificacao == "promissor":
        return "Testar mais"
    if a.classificacao == "fraco":
        return "Reduzir / pausar"
    if a.classificacao == "insuficiente":
        return "Aguardar dados"
    return "Manter"


def _central_publicos_html(analises: list[AnalisePublico], freq_max: float) -> str:
    if not analises:
        return '<div class="empty-state">Meta Ads nao conectada, ou sem publicos no periodo analisado.</div>'

    melhores = sorted((a for a in analises if a.nota is not None), key=lambda a: -a.nota)[:5]
    escalaveis = [a for a in analises if a.classificacao in ("excelente", "bom")]
    saturando = [a for a in analises if a.metricas.frequencia >= freq_max]
    ruins = [a for a in analises if a.classificacao == "fraco"]
    desperdicio = sorted((a for a in analises if a.metricas.conversoes == 0 and a.metricas.gasto > 0), key=lambda a: -a.metricas.gasto)[:5]

    cards = "".join([
        _lista_card("🏆 Melhores publicos", [f"{a.nome} (nota {a.nota})" for a in melhores], "good"),
        _lista_card("📈 Publicos escalaveis", [f"{a.nome} — {a.motivo}" for a in escalaveis], "good"),
        _lista_card("⚠ Publicos saturando", [f"{a.nome} (freq {a.metricas.frequencia:.2f})" for a in saturando], "warning"),
        _lista_card("❌ Publicos ruins", [f"{a.nome} — {a.motivo}" for a in ruins], "critical"),
        _lista_card("💰 Maior desperdicio", [f"{a.nome} ({formatar_moeda(a.metricas.gasto)} sem compra)" for a in desperdicio], "critical"),
    ])

    linhas = []
    for a in analises:
        m = a.metricas
        linhas.append(f"""
        <tr>
          <td>{_esc(a.nome)}</td>
          <td>{_esc(a.tipo)}</td>
          <td class="num">{formatar_moeda(m.gasto)}</td>
          <td class="num">{m.impressoes:,}</td>
          <td class="num">{m.alcance:,}</td>
          <td class="num">{m.frequencia:.2f}</td>
          <td class="num">{formatar_moeda(m.cpm)}</td>
          <td class="num">{formatar_moeda(m.cpc)}</td>
          <td class="num">{formatar_percentual(m.ctr)}</td>
          <td class="num">{m.view_content:,}</td>
          <td class="num">{m.add_to_cart:,}</td>
          <td class="num">{m.initiate_checkout:,}</td>
          <td class="num">{m.conversoes:,}</td>
          <td class="num">{formatar_moeda(m.cpa) if m.cpa is not None else '-'}</td>
          <td class="num">{f'{m.roas:.2f}' if m.roas is not None else '-'}</td>
          <td>{_nota_pill(a.nota)}</td>
          <td>{_esc(LABEL_PUBLICO.get(a.classificacao, a.classificacao))}</td>
          <td>{_esc(_recomendacao_publico(a, freq_max))}</td>
          <td class="motivo-col">{_esc(a.motivo)}</td>
        </tr>""".replace(",", "."))

    tabela = f"""
    <div class="table-wrap">
    <table class="tabela-campanhas tabela-lab">
      <thead><tr>
        <th>Nome</th><th>Tipo</th><th>Gasto</th><th>Impressoes</th><th>Alcance</th><th>Frequencia</th><th>CPM</th><th>CPC</th><th>CTR</th>
        <th>ViewContent</th><th>AddToCart</th><th>InitiateCheckout</th><th>Purchase</th><th>CPA</th><th>ROAS</th>
        <th>Nota</th><th>Classificacao</th><th>Recomendacao</th><th>Motivo</th>
      </tr></thead>
      <tbody>{"".join(linhas)}</tbody>
    </table>
    </div>"""

    return f'<div class="cards-grid">{cards}</div>{tabela}'


def _sugestoes_publicos_html(sugestoes: list[SugestaoPublico]) -> str:
    if not sugestoes:
        return '<div class="empty-state">Sem sugestoes no momento.</div>'
    itens = []
    for s in sugestoes:
        itens.append(f"""
        <div class="sugestao-card">
          <h4>{_esc(s.nome)}</h4>
          <p><strong>Motivo:</strong> {_esc(s.motivo)}</p>
          <p><strong>Hipotese:</strong> {_esc(s.hipotese)}</p>
          <p><strong>Impacto esperado:</strong> {_esc(s.impacto_esperado)}</p>
          <p><strong>Risco:</strong> {_esc(s.risco)}</p>
          <p class="sugestao-meta"><span class="pill pill-{'good' if s.prioridade == 'Alta' else ('warning' if s.prioridade == 'Media' else 'muted')}">Prioridade {_esc(s.prioridade)}</span>
          <span class="pill pill-muted">Confianca {_esc(s.confianca)}</span></p>
        </div>""")
    return f'<div class="sugestoes-grid">{"".join(itens)}</div>'


# ----------------------------------------------------------------------
# Central de Criativos
# ----------------------------------------------------------------------

def _central_criativos_html(analises: list[AnaliseCriativo]) -> str:
    if not analises:
        return '<div class="empty-state">Meta Ads nao conectada, ou sem criativos no periodo analisado.</div>'

    top10 = sorted((a for a in analises if a.nota is not None), key=lambda a: -a.nota)[:10]
    escalaveis = [a for a in analises if a.classificacao == "excelente"]
    saturados = [a for a in analises if a.classificacao == "saturando"]
    trocar = [a for a in analises if a.classificacao == "fraco"]
    mortos = [a for a in analises if a.classificacao == "trocar"]

    resumo = "".join([
        _lista_card("🏆 Top 10 criativos", [f"{a.nome} (nota {a.nota})" for a in top10], "good"),
        _lista_card("📈 Criativos escalaveis", [a.nome for a in escalaveis], "good"),
        _lista_card("⚠ Criativos saturados", [a.nome for a in saturados], "warning"),
        _lista_card("❌ Precisam ser trocados", [a.nome for a in trocar], "critical"),
        _lista_card("💀 Criativos mortos", [a.nome for a in mortos], "critical"),
    ])

    cards = []
    for a in analises:
        m = a.metricas
        status = {"excelente": "good", "bom": "good", "atencao": "warning", "saturando": "warning", "fraco": "critical", "trocar": "critical", "insuficiente": "muted"}.get(a.classificacao, "muted")
        img_html = f'<img src="{_esc(a.url_preview)}" alt="" loading="lazy" class="criativo-thumb" />' if a.url_preview else '<div class="criativo-thumb criativo-thumb-vazio">Sem preview</div>'
        tempo_txt = f"{a.tempo_uso_dias} dia(s)" if a.tempo_uso_dias is not None else "-"
        diagnostico_html = "".join(f"<li>{_esc(d)}</li>" for d in a.diagnostico)
        cards.append(f"""
        <div class="criativo-card" data-status="{status}">
          {img_html}
          <div class="criativo-body">
            <h4>{_esc(a.nome)}</h4>
            <p class="criativo-meta">{_esc(a.campanha)} · {_esc(a.tipo)} · ativo ha {_esc(tempo_txt)}</p>
            <div class="criativo-metricas">
              <span>Gasto: {formatar_moeda(m.gasto)}</span>
              <span>CTR: {formatar_percentual(m.ctr)}</span>
              <span>CPM: {formatar_moeda(m.cpm)}</span>
              <span>CPC: {formatar_moeda(m.cpc)}</span>
              <span>Freq: {m.frequencia:.2f}</span>
              <span>VC: {m.view_content}</span>
              <span>ATC: {m.add_to_cart}</span>
              <span>IC: {m.initiate_checkout}</span>
              <span>Purchase: {m.conversoes}</span>
              <span>CPA: {formatar_moeda(m.cpa) if m.cpa is not None else '-'}</span>
              <span>ROAS: {f'{m.roas:.2f}' if m.roas is not None else '-'}</span>
            </div>
            <div class="criativo-nota">{_nota_pill(a.nota)} <span class="pill pill-{status}">{_esc(LABEL_CRIATIVO.get(a.classificacao, a.classificacao))}</span></div>
            <ul class="criativo-diagnostico">{diagnostico_html}</ul>
          </div>
        </div>""")

    return f'<div class="cards-grid">{resumo}</div><div class="criativos-grid">{"".join(cards)}</div>'


def _sugestoes_testes_html(testes: list[SugestaoTeste]) -> str:
    if not testes:
        return '<div class="empty-state">Sem sugestoes de teste no momento.</div>'
    itens = []
    for t in testes:
        publico_html = f"<p><strong>Publico sugerido:</strong> {_esc(t.publico_sugerido)}</p>" if t.publico_sugerido else ""
        interesses_html = f"<p><strong>Interesses sugeridos:</strong> {_esc(', '.join(t.interesses_sugeridos))}</p>" if t.interesses_sugeridos else ""
        indicadores = ", ".join(t.indicadores_avaliacao) if t.indicadores_avaliacao else "-"
        itens.append(f"""
        <div class="sugestao-card">
          <h4>[{_esc(t.categoria)}] {_esc(t.titulo)}</h4>
          <p><strong>Objetivo:</strong> {_esc(t.objetivo)}</p>
          <p><strong>Hipotese:</strong> {_esc(t.hipotese)}</p>
          <p><strong>Resultado esperado:</strong> {_esc(t.resultado_esperado)}</p>
          <p><strong>Impacto esperado:</strong> {_esc(t.impacto_esperado)}</p>
          {publico_html}
          {interesses_html}
          <p><strong>Orcamento inicial recomendado:</strong> {_esc(t.orcamento_inicial_recomendado)}</p>
          <p><strong>Tempo minimo do teste:</strong> {_esc(t.tempo_minimo_teste)}</p>
          <p><strong>Indicadores para avaliar:</strong> {_esc(indicadores)}</p>
          <p><strong>Quando encerrar:</strong> {_esc(t.quando_encerrar)}</p>
          <p><strong>Criterios para escalar:</strong> {_esc(t.criterios_escalar)}</p>
          <p class="sugestao-meta"><span class="pill pill-{'good' if t.prioridade == 'Alta' else ('warning' if t.prioridade == 'Media' else 'muted')}">Prioridade {_esc(t.prioridade)}</span>
          <span class="pill pill-muted">Confianca {_esc(t.confianca)}</span></p>
          <p class="sugestao-disclaimer">Sugestao de teste — a decisao final depende dos resultados reais da sua conta.</p>
        </div>""")
    return f'<div class="sugestoes-grid">{"".join(itens)}</div>'


# ----------------------------------------------------------------------
# Central de Ideias de Publicos (interesses confirmados na Meta + tipos de publico)
# ----------------------------------------------------------------------

def _ideias_publicos_html(catalogo: CatalogoIdeias | None) -> str:
    if catalogo is None:
        return (
            '<div class="empty-state">Nenhum catalogo gerado ainda. '
            'Rode <code>python main.py ideias-publico</code> para pesquisar interesses reais na Meta '
            '(sem chamar essa pesquisa a cada regeneracao do dashboard, ja que o catalogo muda pouco).</div>'
        )

    blocos_interesse = []
    for categoria, sugestoes in catalogo.interesses_por_categoria.items():
        linhas = []
        for s in sugestoes:
            if s.encontrado:
                tamanho = ""
                if s.tamanho_audiencia_min is not None:
                    tamanho = f" — alcance estimado {s.tamanho_audiencia_min:,}-{s.tamanho_audiencia_max:,} pessoas".replace(",", ".")
                linhas.append(f'<li><span class="pill pill-good">confirmado</span> {_esc(s.nome_confirmado or s.termo_buscado)}{tamanho}</li>')
            else:
                linhas.append(f'<li><span class="pill pill-warning">nao encontrado</span> {_esc(s.termo_buscado)} — {_esc(s.nota)}</li>')
        blocos_interesse.append(f'<div class="lista-card" data-status="good"><h3>{_esc(categoria)}</h3><ul>{"".join(linhas)}</ul></div>')

    tipos_html = "".join(
        f'<div class="lista-card" data-status="neutral"><h3>{_esc(t["nome"])}</h3><ul><li>{_esc(t["motivo"])}</li></ul></div>'
        for t in catalogo.tipos_publico
    )

    aviso = '<p class="lab-intro">Interesses marcados "confirmado" foram verificados agora mesmo via busca real na Meta. Os demais nao foram encontrados com esse nome exato — confirme no Gerenciador de Anuncios antes de usar. Nunca inventamos um interesse.</p>'

    return f"""
    {aviso}
    <h3 class="sub-secao-titulo">Interesses (por categoria, verificados na Meta)</h3>
    <div class="cards-grid">{"".join(blocos_interesse)}</div>
    <h3 class="sub-secao-titulo">Tipos de publico para testar</h3>
    <div class="cards-grid">{tipos_html}</div>
    <p class="ideias-gerado-em">Catalogo gerado em {_esc(catalogo.gerado_em[:16].replace('T', ' '))}. Rode <code>python main.py ideias-publico</code> para atualizar.</p>
    """


# ----------------------------------------------------------------------
# Aprendizado continuo
# ----------------------------------------------------------------------

def _aprendizado_continuo_html(aprendizados: list[Aprendizado]) -> str:
    if not aprendizados:
        return (
            '<div class="empty-state">Nenhum teste concluido registrado ainda. '
            "Quando um teste de publico/criativo terminar, registre com "
            '<code>python main.py aprendizado registrar --titulo "..." --funcionou "..." --nao-funcionou "..."</code> '
            "para essas informacoes alimentarem as proximas sugestoes.</div>"
        )
    linhas = resumo_aprendizados_recentes(aprendizados, limite=8)
    return "<ul class=\"estrategias-lista\">" + "".join(f"<li>{_esc(linha)}</li>" for linha in linhas) + "</ul>"


# ----------------------------------------------------------------------
# Estrategias da IA (linguagem simples)
# ----------------------------------------------------------------------

def _estrategias_ia_html(campanhas: list[DesempenhoCampanha], kpis_alvo: dict) -> str:
    if not campanhas:
        return '<div class="empty-state">Sem campanhas para analisar ainda.</div>'

    cpa_max = kpis_alvo.get("cpa_maximo_aceitavel")
    ctr_min = kpis_alvo.get("ctr_minimo_aceitavel") or 1.0
    freq_max = kpis_alvo.get("frequencia_maxima_aceitavel") or 3.0
    frases = []
    for c in campanhas:
        m = c.metricas
        if m.gasto == 0:
            continue
        if m.ctr >= ctr_min * 1.5 and cpa_max and m.cpa is not None and m.cpa <= cpa_max:
            frases.append(f"A campanha '{c.nome}' possui CTR acima da media ({formatar_percentual(m.ctr)}) e CPA dentro do esperado ({formatar_moeda(m.cpa)}). Recomenda-se aumentar orcamento em ate 20%.")
        elif m.frequencia >= freq_max and m.ctr < ctr_min:
            frases.append(f"A campanha '{c.nome}' apresenta frequencia elevada ({m.frequencia:.2f}) e CTR abaixo do esperado ({formatar_percentual(m.ctr)}). Recomenda-se criar nova variacao de criativo.")
        elif m.conversoes == 0 and m.gasto >= GASTO_MINIMO_PARA_DESPERDICIO_LOCAL:
            frases.append(f"A campanha '{c.nome}' ja gastou {formatar_moeda(m.gasto)} sem nenhuma compra registrada. Recomenda-se pausar e revisar segmentacao/criativo antes de continuar investindo.")
        elif m.roas is not None and m.roas < ROAS_PONTO_DE_EQUILIBRIO:
            frases.append(f"A campanha '{c.nome}' tem ROAS de {m.roas:.2f}, abaixo do ponto de equilibrio. Recomenda-se reduzir o orcamento ate melhorar o retorno.")
        else:
            frases.append(f"A campanha '{c.nome}' esta com {_resumo_metricas_curto(m)}, sem sinal forte de mudanca. Recomenda-se manter e monitorar.")

    if not frases:
        return '<div class="empty-state">Nenhuma campanha com gasto suficiente para gerar estrategia ainda.</div>'
    return "<ul class=\"estrategias-lista\">" + "".join(f"<li>{_esc(f)}</li>" for f in frases) + "</ul>"


def _resumo_metricas_curto(m: Metricas) -> str:
    return f"CTR {formatar_percentual(m.ctr)} e CPA {formatar_moeda(m.cpa) if m.cpa is not None else 'sem compra'}"


GASTO_MINIMO_PARA_DESPERDICIO_LOCAL = 20.0


# ----------------------------------------------------------------------
# Alertas inteligentes (cards com emoji, nunca cor sozinha)
# ----------------------------------------------------------------------

def _alertas_inteligentes_html(
    alertas: dict[str, str], campanhas: list[DesempenhoCampanha],
    analises_publicos: list[AnalisePublico], analises_criativos: list[AnaliseCriativo],
) -> str:
    cards = []

    purchase_txt = alertas.get("purchase", "")
    if not purchase_txt.lower().startswith("ok"):
        cards.append(("critical", "🔴", "Pixel sem Purchase", purchase_txt or "Nao verificado."))

    freq_txt = alertas.get("frequencia", "")
    if not freq_txt.lower().startswith("ok"):
        cards.append(("critical", "🔴", "Frequencia alta", freq_txt))

    cpm_txt = alertas.get("cpm_alto", "")
    if not cpm_txt.lower().startswith("ok"):
        cards.append(("warning", "🟠", "CPM aumentando", cpm_txt))

    ctr_txt = alertas.get("ctr_baixo", "")
    if not ctr_txt.lower().startswith("ok"):
        cards.append(("warning", "🟠", "CTR caindo", ctr_txt))

    vencedora = next((c for c in campanhas if c.classificacao == Classificacao.VENCEDORA), None)
    if vencedora:
        cards.append(("good", "🟢", "Campanha vencedora", f"'{vencedora.nome}' com ROAS {vencedora.metricas.roas:.2f}" if vencedora.metricas.roas is not None else vencedora.nome))

    melhor_publico = max((a for a in analises_publicos if a.classificacao in ("excelente", "bom")), key=lambda a: a.nota or 0, default=None)
    if melhor_publico:
        cards.append(("good", "🟢", "Publico vencedor", f"'{melhor_publico.nome}' (nota {melhor_publico.nota})"))

    melhor_criativo = max((a for a in analises_criativos if a.classificacao in ("excelente", "bom")), key=lambda a: a.nota or 0, default=None)
    if melhor_criativo:
        cards.append(("good", "🟢", "Criativo vencedor", f"'{melhor_criativo.nome}' (nota {melhor_criativo.nota})"))

    if not cards:
        cards.append(("good", "🟢", "Sem alertas criticos", "Nenhum sinal de risco ou vitoria clara identificado no momento."))

    html_cards = "".join(f"""
    <div class="alerta-card" data-status="{status}">
      <span class="alerta-card-icone">{icone}</span>
      <div><strong>{_esc(titulo)}</strong><p>{_esc(texto)}</p></div>
    </div>""" for status, icone, titulo, texto in cards)
    return f'<div class="alertas-cards-grid">{html_cards}</div>'


# ----------------------------------------------------------------------
# Historico multi-janela
# ----------------------------------------------------------------------

def _historico_html(janelas: list[tuple[str, Metricas]]) -> str:
    if not janelas:
        return '<div class="empty-state">Sem dados suficientes para o historico ainda.</div>'

    metricas_linhas = [
        ("CTR", lambda m: formatar_percentual(m.ctr)),
        ("CPA", lambda m: formatar_moeda(m.cpa) if m.cpa is not None else "-"),
        ("CPM", lambda m: formatar_moeda(m.cpm)),
        ("CPC", lambda m: formatar_moeda(m.cpc)),
        ("ROAS", lambda m: f"{m.roas:.2f}" if m.roas is not None else "-"),
        ("Frequencia", lambda m: f"{m.frequencia:.2f}"),
        ("Gasto", lambda m: formatar_moeda(m.gasto)),
        ("Receita", lambda m: formatar_moeda(m.receita)),
        ("ViewContent", lambda m: f"{m.view_content:,}".replace(",", ".")),
        ("AddToCart", lambda m: f"{m.add_to_cart:,}".replace(",", ".")),
        ("InitiateCheckout", lambda m: f"{m.initiate_checkout:,}".replace(",", ".")),
        ("Purchase", lambda m: f"{m.conversoes:,}".replace(",", ".")),
    ]

    cabecalho = "".join(f"<th>{_esc(nome)}</th>" for nome, _ in janelas)
    linhas = []
    for label, fn in metricas_linhas:
        celulas = "".join(f"<td class='num'>{fn(m)}</td>" for _, m in janelas)
        linhas.append(f"<tr><td>{_esc(label)}</td>{celulas}</tr>")

    return f"""
    <div class="table-wrap">
    <table class="tabela-campanhas tabela-lab">
      <thead><tr><th>Metrica</th>{cabecalho}</tr></thead>
      <tbody>{"".join(linhas)}</tbody>
    </table>
    </div>"""


# ----------------------------------------------------------------------
# Plano de Acao "O QUE FAZER HOJE" (ordenado por impacto financeiro)
# ----------------------------------------------------------------------

def _estrelas_confianca(confianca: str) -> str:
    preenchidas = {"ALTA": 3, "MEDIA": 2, "BAIXA": 1}.get(str(confianca).upper(), 1)
    return "★" * preenchidas + "☆" * (3 - preenchidas)


def _plano_de_acao_hoje_html(plano: PlanoDeAcao) -> str:
    prioridades = sorted(plano.prioridades, key=lambda p: -p.impacto_financeiro_estimado)
    if not prioridades:
        return '<div class="empty-state">Nenhuma acao prioritaria identificada hoje.</div>'
    linhas = []
    for i, p in enumerate(prioridades, 1):
        impacto = formatar_moeda(p.impacto_financeiro_estimado) if p.impacto_financeiro_estimado else "nao quantificado"
        estrelas = _estrelas_confianca(p.confianca)
        linhas.append(f"""
        <div class="acao-hoje-item">
          <span class="acao-hoje-numero">{i}</span>
          <div>
            <strong>{_esc(p.titulo)}</strong>
            <p>{_esc(p.descricao)}</p>
            <p class="acao-hoje-meta">Impacto financeiro: {impacto} · Urgencia: {_esc(p.urgencia)} · <span class="estrelas-confianca" title="Confianca: {_esc(p.confianca)}">{estrelas}</span></p>
          </div>
        </div>""")
    return "".join(linhas)


# ----------------------------------------------------------------------
# Home — pagina inicial extremamente simples (JDN AI Manager 2.0)
# ----------------------------------------------------------------------

_SITUACAO_GERAL = {
    "Excelente": ("good", "🟢 Tudo indo bem"),
    "Bom": ("good", "🟢 Indo bem"),
    "Atencao": ("warning", "🟡 Precisa de atencao"),
    "Critico": ("critical", "🔴 Situacao critica"),
}


def _home_hero_html(
    evento_config: EventoConfig, plano: PlanoDeAcao, funil: RelatorioFunil, campanhas: list[DesempenhoCampanha],
    analises_publicos: list[AnalisePublico], analises_criativos: list[AnaliseCriativo],
    vendas_automaticas: VendasAutomaticas | None, kpis_alvo: dict, cpm_medio: float | None,
) -> str:
    """Pagina inicial: 'como estamos hoje' em uma unica tela, sem precisar entender Meta Ads."""
    status_cor, status_label = _SITUACAO_GERAL.get(plano.status_geral, ("warning", "🟡 Situacao incerta"))

    gasto_hoje = formatar_moeda(funil.gasto_hoje) if funil.gasto_hoje is not None else "-"
    vendas_disponivel = bool(vendas_automaticas and vendas_automaticas.disponivel)
    receita_hoje = formatar_moeda(vendas_automaticas.receita_hoje) if (vendas_disponivel and vendas_automaticas.receita_hoje is not None) else "-"
    compras_hoje = str(vendas_automaticas.vendas_hoje) if (vendas_disponivel and vendas_automaticas.vendas_hoje is not None) else "-"

    meta = str(funil.ritmo.meta) if funil.ritmo else (str(evento_config.meta_ingressos) if evento_config.meta_ingressos else "-")
    falta = str(funil.ritmo.faltam) if funil.ritmo else "-"
    chance = _chance_meta_pct(plano, funil)

    melhor_campanha, pior_campanha = _melhor_pior_campanha(campanhas, kpis_alvo, cpm_medio)
    melhor_publico = max((a for a in analises_publicos if a.nota is not None), key=lambda a: a.nota, default=None)
    melhor_criativo = max((a for a in analises_criativos if a.nota is not None), key=lambda a: a.nota, default=None)

    if plano.prioridades and plano.prioridades[0].urgencia == "Imediata (hoje)":
        principal_problema = plano.prioridades[0].descricao
    elif plano.campanhas_desligar:
        principal_problema = f"Campanha '{plano.campanhas_desligar[0]}' gastando sem retorno."
    else:
        principal_problema = "Nenhum problema critico identificado agora."

    if plano.campanhas_aumentar:
        principal_oportunidade = f"Aumentar orcamento de '{plano.campanhas_aumentar[0]}'."
    elif melhor_publico and melhor_publico.classificacao in ("excelente", "bom"):
        principal_oportunidade = f"Escalar o publico '{melhor_publico.nome}' (nota {melhor_publico.nota})."
    else:
        principal_oportunidade = "Nenhuma oportunidade clara de escala identificada ainda — continue testando."

    cards = "".join([
        _kpi_card("💰", "Gasto hoje", gasto_hoje, dado="real"),
        _kpi_card("📊", "Receita hoje", receita_hoje, dado="meta_purchase"),
        _kpi_card("🎟️", "Compras hoje", compras_hoje, dado="meta_purchase"),
        _kpi_card("🎯", "Meta", meta, dado="manual"),
        _kpi_card("📉", "Quanto falta", falta, dado="manual"),
        _kpi_card("📈", "Chance de bater a meta", f"{chance}%" if chance is not None else "-", dado="estimado"),
        _kpi_card("🏆", "Melhor campanha", melhor_campanha[0] if melhor_campanha else "-", dado="real"),
        _kpi_card("📉", "Pior campanha", pior_campanha[0] if pior_campanha else "-", dado="real"),
        _kpi_card("🏆", "Melhor publico", melhor_publico.nome if melhor_publico else "-", dado="real"),
        _kpi_card("🏆", "Melhor criativo", melhor_criativo.nome if melhor_criativo else "-", dado="real"),
    ])

    return f"""
    <div class="home-status-geral" data-status="{status_cor}">{status_label}</div>
    <div class="kpi-grid">{cards}</div>
    <div class="home-problema-oportunidade">
      <div class="home-po-card home-po-problema"><strong>🚫 Principal problema</strong><p>{_esc(principal_problema)}</p></div>
      <div class="home-po-card home-po-oportunidade"><strong>💡 Principal oportunidade</strong><p>{_esc(principal_oportunidade)}</p></div>
    </div>
    """


# ----------------------------------------------------------------------
# "O que eu faria se essa conta fosse minha" — plano hora a hora
# ----------------------------------------------------------------------

_HORARIOS_PLANO = ["08:00", "09:00", "10:00", "11:00", "14:00", "15:00", "16:00", "17:00"]


def _plano_conta_fosse_minha_html(plano_estrategico: PlanoEstrategico | None) -> str:
    if not plano_estrategico:
        return '<div class="empty-state">Sem dados suficientes para montar o plano ainda.</div>'

    itens = [i for i in plano_estrategico.fazer_hoje if "Nenhuma acao" not in i] + [i for i in plano_estrategico.fazer_semana if "Nenhuma acao" not in i][:3]
    if not itens:
        return '<div class="empty-state">Nenhuma acao critica identificada agora — se essa conta fosse minha, eu so continuaria monitorando hoje.</div>'

    linhas = []
    for horario, item in zip(_HORARIOS_PLANO, itens):
        linhas.append(f'<div class="plano-hora-item"><span class="plano-hora">{_esc(horario)}</span><p>{_esc(item)}</p></div>')
    aviso = '<p class="lab-intro">Ordem sugerida para organizar o dia, priorizando o que tem maior impacto primeiro — nao e um agendamento automatico de nada, e so um guia.</p>'
    return aviso + f'<div class="plano-hora-lista">{"".join(linhas)}</div>'


# ----------------------------------------------------------------------
# Resumo executivo (max 10 linhas, direto ao ponto)
# ----------------------------------------------------------------------

def _resumo_diretor_html(plano: PlanoDeAcao, funil: RelatorioFunil, plano_estrategico: PlanoEstrategico | None) -> str:
    """Painel grande 'DIRETOR DE MARKETING IA' — prosa automatica cobrindo o que aconteceu, o que melhorou/piorou, onde ha desperdicio, oportunidades e riscos."""
    m = funil.metricas_gerais
    linhas = []
    if m:
        linhas.append(f"O que aconteceu hoje: gasto de {formatar_moeda(funil.gasto_hoje) if funil.gasto_hoje is not None else 'nao verificado'}, {m.conversoes} compra(s) confirmada(s), CTR de {formatar_percentual(m.ctr)}.")
    else:
        linhas.append("O que aconteceu hoje: Meta Ads nao conectada — sem dados para resumir.")

    if funil.tendencia_melhorando:
        linhas.append("O que melhorou: " + "; ".join(f"{v.nome} ({v.valor_anterior:.2f} -> {v.valor_atual:.2f})" for v in funil.tendencia_melhorando[:3]) + ".")
    else:
        linhas.append("O que melhorou: nenhuma metrica com melhora clara identificada ainda.")

    if funil.tendencia_piorando:
        linhas.append("O que piorou: " + "; ".join(f"{v.nome} ({v.valor_anterior:.2f} -> {v.valor_atual:.2f})" for v in funil.tendencia_piorando[:3]) + ".")
    else:
        linhas.append("O que piorou: nenhuma metrica com piora clara identificada ainda.")

    linhas.append(f"Onde estou desperdicando dinheiro: {'; '.join(plano_estrategico.cortar[:2]) if plano_estrategico and plano_estrategico.cortar else 'nada identificado agora'}.")
    linhas.append(f"Campanha que merece investimento: {plano.campanhas_aumentar[0] if plano.campanhas_aumentar else 'nenhuma com retorno comprovado suficiente ainda'}.")
    linhas.append(f"Campanha que deve reduzir orcamento: {plano.campanhas_diminuir[0] if plano.campanhas_diminuir else 'nenhuma no momento'}.")
    linhas.append(f"Criativo a trocar: {plano.criativos_piores[0] if plano.criativos_piores else 'nenhum identificado'}.")
    linhas.append(f"Publico a testar: {plano.publicos_testar[0] if plano.publicos_testar else 'nenhum pronto ainda'}.")
    linhas.append(f"Publico a pausar: {plano.publicos_excluir[0] if plano.publicos_excluir else 'nenhum no momento'}.")

    riscos = [f"{r}: {t}" for r, t in plano.alertas.items() if not t.lower().startswith("ok")]
    linhas.append(f"Riscos: {'; '.join(riscos) if riscos else 'nenhum risco critico identificado'}.")

    impacto_total = sum(p.impacto_financeiro_estimado for p in plano.prioridades)
    linhas.append(f"Impacto financeiro esperado das acoes recomendadas: {formatar_moeda(impacto_total) if impacto_total else 'nao quantificado com os dados atuais'}.")

    return "<ul class=\"resumo-diretor-lista\">" + "".join(f"<li>{_esc(linha)}</li>" for linha in linhas) + "</ul>"


# ----------------------------------------------------------------------
# Vendas automaticas (Meta Purchase como fonte principal)
# ----------------------------------------------------------------------

def _origem_badge(origem: str) -> str:
    slugs = {"META PURCHASE": "real", "MANUAL": "manual", "ESTIMADO": "estimado"}
    slug = slugs.get(origem, "indisponivel")
    return f'<span class="dado-badge dado-badge-{slug}">{_esc(origem)}</span>'


def _vendas_automaticas_html(vendas_auto: VendasAutomaticas | None, evento_config: EventoConfig) -> str:
    vendidos_manual = evento_config.vendas_acumuladas
    faturamento_manual = evento_config.faturamento_acumulado

    if vendas_auto is None or not vendas_auto.disponivel:
        mensagem = vendas_auto.mensagem_indisponivel if vendas_auto else "Vendas automaticas indisponiveis — Meta Ads nao conectada."
        aviso = f"""
        <div class="stale-banner" style="margin-bottom:14px;">⚠ {_esc(mensagem)}</div>"""
        conferencia = f"""
        <div class="vendas-conferencia">
          {_origem_badge("MANUAL")}
          <span>Conferencia externa (config_evento.json): <strong>{vendidos_manual}</strong> ingressos, {formatar_moeda(faturamento_manual)} — nunca atribuido a campanhas, e a UNICA fonte disponivel agora.</span>
        </div>"""
        return aviso + conferencia

    atualizado_em = vendas_auto.ultima_atualizacao.strftime("%d/%m/%Y %H:%M:%S") if vendas_auto.ultima_atualizacao else "-"
    cards = "".join([
        _kpi_card("🎟️", "Vendas hoje", str(vendas_auto.vendas_hoje) if vendas_auto.vendas_hoje is not None else "-", dado="meta_purchase"),
        _kpi_card("🎟️", "Vendas ontem", str(vendas_auto.vendas_ontem) if vendas_auto.vendas_ontem is not None else "-", dado="meta_purchase"),
        _kpi_card("🎟️", "Vendas ultimos 7 dias", str(vendas_auto.vendas_7_dias) if vendas_auto.vendas_7_dias is not None else "-", dado="meta_purchase"),
        _kpi_card("🎟️", "Vendas no periodo disponivel", str(vendas_auto.vendas_periodo_disponivel) if vendas_auto.vendas_periodo_disponivel is not None else "-", dado="meta_purchase"),
        _kpi_card("📊", "Receita (Meta Purchase)", formatar_moeda(vendas_auto.receita_periodo_disponivel), dado="meta_purchase"),
        _kpi_card("🎯", "CPA (Meta Purchase)", formatar_moeda(vendas_auto.cpa) if vendas_auto.cpa is not None else "-", dado="meta_purchase"),
        _kpi_card("🔥", "ROAS (Meta Purchase)", f"{vendas_auto.roas:.2f}" if vendas_auto.roas is not None else "-", dado="meta_purchase"),
    ])

    conferencia = f"""
    <div class="vendas-conferencia">
      {_origem_badge("MANUAL")}
      <span>Conferencia externa (config_evento.json): <strong>{vendidos_manual}</strong> ingressos, {formatar_moeda(faturamento_manual)} — apenas para comparar, nunca atribuido a campanhas.</span>
    </div>"""

    return f'<div class="kpi-grid">{cards}</div>{conferencia}<p class="vendas-atualizado">Ultima atualizacao de vendas: {_esc(atualizado_em)}</p>'


# ----------------------------------------------------------------------
# Montagem final
# ----------------------------------------------------------------------

def gerar_dashboard_html(
    evento_config: EventoConfig,
    gerado_em: datetime,
    plano: PlanoDeAcao,
    funil: RelatorioFunil,
    relatorio_analise: RelatorioAnalise | None,
    meta_online: bool,
    pixel_status: str,
    gasto_diario: list[tuple[str, float]] | None = None,
    vendas_diarias: list[tuple[str, float]] | None = None,
    purchase_status: str | None = None,
    proxima_atualizacao: datetime | None = None,
    servidor_ativo: bool = False,
    intervalo_atualizacao_seg: int = 300,
    analises_publicos: list[AnalisePublico] | None = None,
    analises_criativos: list[AnaliseCriativo] | None = None,
    sugestoes_publicos: list[SugestaoPublico] | None = None,
    sugestoes_testes: list[SugestaoTeste] | None = None,
    plano_estrategico: PlanoEstrategico | None = None,
    historico: list[tuple[str, Metricas]] | None = None,
    cpm_medio_conta: float | None = None,
    vendas_automaticas: VendasAutomaticas | None = None,
    catalogo_ideias: CatalogoIdeias | None = None,
    aprendizados: list[Aprendizado] | None = None,
) -> str:
    """
    Monta o HTML completo e autocontido do dashboard executivo.

    `servidor_ativo=True` habilita o botao "ATUALIZAR AGORA" (fala com
    /api/atualizar e /api/status do servidor local) e o banner de dados
    desatualizados. Sem servidor (arquivo aberto direto via file://), o
    botao fica desabilitado — nao ha endpoint para ele chamar.

    `analises_publicos`/`analises_criativos`/`sugestoes_*`/`plano_estrategico`
    vem do Laboratorio de Publicos e Criativos (`recommendations.lab`) — sao
    opcionais para o dashboard continuar funcionando (com secoes em estado
    vazio) mesmo antes desses dados serem calculados pelo chamador.

    *** As miniaturas de criativos (Central de Criativos) apontam para a
    CDN da propria Meta (`image_url`/`thumbnail_url`) — a UNICA excecao ao
    principio de "100% local, sem recursos externos" do resto do painel,
    necessaria para mostrar a imagem/video real de cada criativo. ***
    """
    nome_evento = evento_config.nome_evento or "Evento"
    campanhas = relatorio_analise.campanhas if relatorio_analise else []
    cores_campanha = _cores_por_campanha(campanhas)
    analises_publicos = analises_publicos or []
    analises_criativos = analises_criativos or []
    sugestoes_publicos = sugestoes_publicos or []
    sugestoes_testes = sugestoes_testes or []
    freq_max_lab = evento_config.kpis_alvo.get("frequencia_maxima_aceitavel") or 3.0

    kpis_html = _montar_kpis(evento_config, plano, funil)

    gasto_diario_html = _bar_chart_svg(gasto_diario or [], _SLOTS_CATEGORICOS[0][0], sufixo=" R$", vazio_msg="Conecte a Meta Ads para ver o gasto diario.")
    vendas_html = _bar_chart_svg(vendas_diarias or [], _SLOTS_CATEGORICOS[1][0], vazio_msg="Sem serie diaria de vendas — preencha vendas_manuais.vendas_hoje diariamente para acompanhar aqui.")

    roas_chart = _campanhas_bar_chart_svg(campanhas, lambda m: m.roas, cores_campanha)
    cpa_chart = _campanhas_bar_chart_svg(campanhas, lambda m: m.cpa, cores_campanha, sufixo=" R$")
    ctr_chart = _campanhas_bar_chart_svg(campanhas, lambda m: m.ctr, cores_campanha, sufixo="%")
    cpm_chart = _campanhas_bar_chart_svg(campanhas, lambda m: m.cpm, cores_campanha, sufixo=" R$")
    freq_chart = _campanhas_bar_chart_svg(campanhas, lambda m: m.frequencia, cores_campanha)

    m = funil.metricas_gerais
    funil_html = _funil_svg([
        ("ViewContent", m.view_content if m else None),
        ("AddToCart", m.add_to_cart if m else None),
        ("InitiateCheckout", m.initiate_checkout if m else None),
        ("Purchase", m.conversoes if m else None),
    ])

    alertas_html = _montar_alertas(plano.alertas)

    resumo_linhas = _resumo_executivo_dashboard(plano, funil)
    resumo_html = "".join(f"<li>{_esc(linha)}</li>" for linha in resumo_linhas)

    home_hero_html = _home_hero_html(
        evento_config, plano, funil, campanhas, analises_publicos, analises_criativos,
        vendas_automaticas, evento_config.kpis_alvo, cpm_medio_conta,
    )
    plano_conta_fosse_minha_html = _plano_conta_fosse_minha_html(plano_estrategico)
    resumo_diretor_html = _resumo_diretor_html(plano, funil, plano_estrategico)
    central_campanhas_html = _central_campanhas_html(campanhas, evento_config.kpis_alvo, cpm_medio_conta)
    central_publicos_html = _central_publicos_html(analises_publicos, freq_max_lab)
    central_criativos_html = _central_criativos_html(analises_criativos)
    sugestoes_publicos_html = _sugestoes_publicos_html(sugestoes_publicos)
    sugestoes_testes_html = _sugestoes_testes_html(sugestoes_testes)
    ideias_publicos_html = _ideias_publicos_html(catalogo_ideias)
    aprendizado_continuo_html = _aprendizado_continuo_html(aprendizados or [])
    estrategias_ia_html = _estrategias_ia_html(campanhas, evento_config.kpis_alvo)
    alertas_inteligentes_html = _alertas_inteligentes_html(plano.alertas, campanhas, analises_publicos, analises_criativos)
    plano_de_acao_hoje_html = _plano_de_acao_hoje_html(plano)
    historico_html = _historico_html(historico or [])
    vendas_automaticas_html = _vendas_automaticas_html(vendas_automaticas, evento_config)

    api_status_label = "Online" if meta_online else "Offline"
    api_status_cor = "good" if meta_online else "critical"
    pixel_status_cor = "good" if pixel_status.lower().startswith("ok") else "warning"
    purchase_status_texto = purchase_status or "Nao verificado."
    purchase_status_cor = "good" if purchase_status_texto.lower().startswith("ok") else "critical"
    servidor_cor = "good" if servidor_ativo else "warning"
    servidor_label = f"Servidor local ativo" if servidor_ativo else "Arquivo local (sem servidor)"

    proxima_txt = proxima_atualizacao.strftime("%d/%m/%Y %H:%M:%S") if proxima_atualizacao else "-"
    gerado_em_iso = gerado_em.isoformat()

    status_painel_html = f"""
    <section class="panel-section status-painel">
      <h2>Status do sistema</h2>
      <div class="status-grid">
        <div class="status-item"><span class="status-item-label">Ultima coleta da Meta</span><span class="status-item-valor">{_esc(gerado_em.strftime("%d/%m/%Y %H:%M:%S"))}</span></div>
        <div class="status-item"><span class="status-item-label">Ultima atualizacao do Pixel</span><span class="status-item-valor">{_esc(gerado_em.strftime("%d/%m/%Y %H:%M:%S"))}</span></div>
        <div class="status-item"><span class="status-item-label">Ultima geracao do relatorio</span><span class="status-item-valor">{_esc(gerado_em.strftime("%d/%m/%Y %H:%M:%S"))}</span></div>
        <div class="status-item"><span class="status-item-label">Proxima atualizacao programada</span><span class="status-item-valor" id="proxima-atualizacao">{_esc(proxima_txt)}</span></div>
      </div>
      <div class="status-grid">
        <span class="status-chip" data-status="{api_status_cor}" id="chip-status-coleta">{_STATUS_ICONE[api_status_cor]} Coleta {api_status_label}</span>
        <span class="status-chip" data-status="{api_status_cor}">{_STATUS_ICONE[api_status_cor]} API {api_status_label}</span>
        <span class="status-chip" data-status="{pixel_status_cor}">{_STATUS_ICONE[pixel_status_cor]} Pixel</span>
        <span class="status-chip" data-status="{purchase_status_cor}">{_STATUS_ICONE[purchase_status_cor]} Purchase</span>
        <span class="status-chip" data-status="{servidor_cor}">{_STATUS_ICONE[servidor_cor]} {_esc(servidor_label)}</span>
      </div>
      <div id="stale-banner" class="stale-banner" hidden></div>
      <div class="atualizar-agora-wrap">
        <button id="btn-atualizar" class="btn-atualizar" {"disabled title=\"Disponivel apenas no modo servidor (python main.py dashboard --server)\"" if not servidor_ativo else ""}>ATUALIZAR AGORA</button>
        <span id="atualizar-progresso" class="atualizar-progresso" role="status" aria-live="polite"></span>
      </div>
    </section>"""

    previsao_html = "".join([
        _kpi_card("📅", "Hoje", str(plano.previsao_hoje), dado="manual"),
        _kpi_card("📅", "7 dias", str(plano.previsao_7dias) if plano.previsao_7dias is not None else "-", dado="estimado"),
        _kpi_card("📅", "15 dias", str(plano.previsao_15dias) if plano.previsao_15dias is not None else "-", dado="estimado"),
        _kpi_card("📅", "Data do evento", str(plano.previsao_data_evento) if plano.previsao_data_evento is not None else "-", dado="estimado"),
    ])

    return f"""<!doctype html>
<html lang="pt-BR" data-theme="dark">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>JDN AI Manager — Dashboard Executivo</title>
<style>
{_CSS}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <div class="brand">
      <span class="brand-logo">🎟️ JDN AI Manager</span>
      <span class="brand-evento">{_esc(nome_evento)}</span>
    </div>
    <div class="topbar-status">
      <span class="status-chip" data-status="{api_status_cor}">{_STATUS_ICONE[api_status_cor]} Meta {api_status_label}</span>
      <span class="status-chip" data-status="{pixel_status_cor}">{_STATUS_ICONE[pixel_status_cor]} Pixel</span>
      <span class="status-chip" data-status="{api_status_cor}">{_STATUS_ICONE[api_status_cor]} API</span>
      <button id="theme-toggle" class="theme-toggle" aria-label="Alternar tema" title="Alternar tema claro/escuro">🌓</button>
    </div>
  </div>
  <div class="topbar-sub">
    Atualizado em <time id="gerado-em">{_esc(gerado_em.strftime("%d/%m/%Y %H:%M:%S"))}</time> ·
    <span id="auto-refresh-label">proxima atualizacao automatica em <span id="countdown">5:00</span></span> ·
    Somente leitura — nenhuma campanha e alterada por este painel.
  </div>
</header>

<main class="wrap">

  <section class="panel-section home-hero-painel">
    <h2>🏠 Como estamos hoje</h2>
    {home_hero_html}
  </section>

  <section class="panel-section resumo-diretor-painel">
    <h2>🧭 Diretor de Marketing IA</h2>
    {resumo_diretor_html}
  </section>

  <section class="panel-section">
    <h2>🕐 O que eu faria se essa conta fosse minha</h2>
    {plano_conta_fosse_minha_html}
  </section>

  <section class="panel-section">
    <h2>🎟️ Vendas automaticas (Meta Purchase)</h2>
    {vendas_automaticas_html}
  </section>

  {status_painel_html}

  <section class="kpi-grid" aria-label="Indicadores principais">{kpis_html}</section>

  <section class="panel-section">
    <h2>Graficos</h2>
    <div class="charts-grid">
      <div class="chart-card"><h3>Gasto diario</h3>{gasto_diario_html}</div>
      <div class="chart-card"><h3>Vendas</h3>{vendas_html}</div>
      <div class="chart-card"><h3>ROAS por campanha</h3>{roas_chart}</div>
      <div class="chart-card"><h3>CPA por campanha</h3>{cpa_chart}</div>
      <div class="chart-card"><h3>CTR por campanha</h3>{ctr_chart}</div>
      <div class="chart-card"><h3>CPM por campanha</h3>{cpm_chart}</div>
      <div class="chart-card"><h3>Frequencia por campanha</h3>{freq_chart}</div>
      <div class="chart-card chart-card-wide"><h3>Funil completo</h3><div class="funil-wrap">{funil_html}</div></div>
    </div>
  </section>

  <section class="panel-section">
    <h2>🔥 O que fazer hoje (ordenado por impacto financeiro)</h2>
    <div class="acao-hoje-lista">{plano_de_acao_hoje_html}</div>
  </section>

  <section class="panel-section">
    <h2>📣 Estrategias da IA</h2>
    {estrategias_ia_html}
  </section>

  <section class="panel-section">
    <h2>🚨 Alertas inteligentes</h2>
    {alertas_inteligentes_html}
  </section>

  <section class="panel-section">
    <h2>Central de Campanhas</h2>
    {central_campanhas_html}
  </section>

  <section class="panel-section">
    <h2>🧠 Laboratorio de Publicos e Criativos</h2>
    <p class="lab-intro">Analise automatica com nota de desempenho (0-100), classificacao e recomendacoes — nunca inventa publicos que nao existam na conta.</p>
  </section>

  <section class="panel-section">
    <h3>Central de Publicos</h3>
    {central_publicos_html}
  </section>

  <section class="panel-section">
    <h3>Sugestao de novos publicos</h3>
    {sugestoes_publicos_html}
  </section>

  <section class="panel-section">
    <h3>Central de Criativos</h3>
    {central_criativos_html}
  </section>

  <section class="panel-section">
    <h2>🎯 Ideias de Publicos para Testar</h2>
    {ideias_publicos_html}
  </section>

  <section class="panel-section">
    <h2>🧪 Proximos Testes Recomendados</h2>
    {sugestoes_testes_html}
  </section>

  <section class="panel-section">
    <h2>📚 Aprendizado Continuo</h2>
    {aprendizado_continuo_html}
  </section>

  <section class="panel-section">
    <h2>Historico (comparacao entre janelas)</h2>
    {historico_html}
  </section>

  <section class="panel-section">
    <h2>Alertas</h2>
    <div class="alertas-list">{alertas_html}</div>
  </section>

  <section class="panel-section">
    <h2>Previsao</h2>
    <div class="kpi-grid kpi-grid-4">{previsao_html}</div>
  </section>

  <section class="panel-section resumo-section">
    <h2>Resumo Executivo (curto)</h2>
    <ol class="resumo-lista">{resumo_html}</ol>
  </section>

  <footer>
    Gerado localmente por JDN AI Manager. Regenere a qualquer momento com <code>python main.py dashboard</code>.
    Nenhum dado sai desta maquina — arquivo 100% local.
  </footer>
</main>

<script>
window.JDN_CONFIG = {{
  servidorAtivo: {"true" if servidor_ativo else "false"},
  geradoEmIso: {gerado_em_iso!r},
  intervaloAtualizacaoSeg: {intervalo_atualizacao_seg}
}};
</script>
<script>
{_JS}
</script>
</body>
</html>
"""


def salvar_dashboard_html(
    evento_config: EventoConfig,
    gerado_em: datetime,
    plano: PlanoDeAcao,
    funil: RelatorioFunil,
    relatorio_analise: RelatorioAnalise | None,
    meta_online: bool,
    pixel_status: str,
    gasto_diario: list[tuple[str, float]] | None = None,
    vendas_diarias: list[tuple[str, float]] | None = None,
    caminho: Path | None = None,
    purchase_status: str | None = None,
    proxima_atualizacao: datetime | None = None,
    servidor_ativo: bool = False,
    intervalo_atualizacao_seg: int = 300,
    analises_publicos: list[AnalisePublico] | None = None,
    analises_criativos: list[AnaliseCriativo] | None = None,
    sugestoes_publicos: list[SugestaoPublico] | None = None,
    sugestoes_testes: list[SugestaoTeste] | None = None,
    plano_estrategico: PlanoEstrategico | None = None,
    historico: list[tuple[str, Metricas]] | None = None,
    cpm_medio_conta: float | None = None,
    vendas_automaticas: VendasAutomaticas | None = None,
    catalogo_ideias: CatalogoIdeias | None = None,
    aprendizados: list[Aprendizado] | None = None,
) -> Path:
    """Gera o dashboard HTML e salva em disco, criando o diretorio se necessario."""
    destino = caminho or CAMINHO_PADRAO
    destino.parent.mkdir(parents=True, exist_ok=True)
    conteudo = gerar_dashboard_html(
        evento_config, gerado_em, plano, funil, relatorio_analise, meta_online, pixel_status, gasto_diario, vendas_diarias,
        purchase_status=purchase_status, proxima_atualizacao=proxima_atualizacao,
        servidor_ativo=servidor_ativo, intervalo_atualizacao_seg=intervalo_atualizacao_seg,
        vendas_automaticas=vendas_automaticas, catalogo_ideias=catalogo_ideias, aprendizados=aprendizados,
        analises_publicos=analises_publicos, analises_criativos=analises_criativos,
        sugestoes_publicos=sugestoes_publicos, sugestoes_testes=sugestoes_testes,
        plano_estrategico=plano_estrategico, historico=historico, cpm_medio_conta=cpm_medio_conta,
    )
    destino.write_text(conteudo, encoding="utf-8")
    return destino


_CSS = """
:root {
  --surface-1: #1a1a19; --page-plane: #0d0d0d; --text-primary: #ffffff; --text-secondary: #c3c2b7;
  --text-muted: #898781; --gridline: #2c2c2a; --baseline: #383835; --border: rgba(255,255,255,0.10);
  --status-good: #0ca30c; --status-warning: #fab219; --status-critical: #e66767;
  --status-good-bg: #123312; --status-warning-bg: #3a2e0f; --status-critical-bg: #3a1414; --status-muted-bg: #2c2c2a;
  --series-1: #3987e5;
}
:root[data-theme="light"] {
  --surface-1: #fcfcfb; --page-plane: #f9f9f7; --text-primary: #0b0b0b; --text-secondary: #52514e;
  --text-muted: #898781; --gridline: #e1e0d9; --baseline: #c3c2b7; --border: rgba(11,11,11,0.10);
  --status-good: #0ca30c; --status-warning: #fab219; --status-critical: #d03b3b;
  --status-good-bg: #e6f6e6; --status-warning-bg: #fff4de; --status-critical-bg: #fbe6e6; --status-muted-bg: #ececea;
  --series-1: #2a78d6;
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--page-plane); color: var(--text-primary);
  font-family: system-ui, -apple-system, "Segoe UI", sans-serif; line-height: 1.5;
}
.wrap { max-width: 1280px; margin: 0 auto; padding: 20px 20px 64px; }

.topbar { position: sticky; top: 0; z-index: 10; background: var(--surface-1); border-bottom: 1px solid var(--border); }
.topbar-inner { max-width: 1280px; margin: 0 auto; padding: 12px 20px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
.brand { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.brand-logo { font-weight: 700; font-size: 1.1rem; }
.brand-evento { color: var(--text-secondary); font-size: 0.9rem; }
.topbar-status { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.topbar-sub { max-width: 1280px; margin: 0 auto; padding: 0 20px 10px; color: var(--text-muted); font-size: 0.78rem; }

.status-chip { font-size: 0.78rem; padding: 4px 10px; border-radius: 999px; font-weight: 600; white-space: nowrap; }
.status-chip[data-status="good"] { background: var(--status-good-bg); color: var(--status-good); }
.status-chip[data-status="warning"] { background: var(--status-warning-bg); color: #d99a1a; }
.status-chip[data-status="critical"] { background: var(--status-critical-bg); color: var(--status-critical); }
.theme-toggle { background: var(--status-muted-bg); border: 1px solid var(--border); color: var(--text-primary); border-radius: 8px; padding: 4px 8px; cursor: pointer; font-size: 0.95rem; }

.kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin: 20px 0; }
.kpi-grid-4 { grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); }
.kpi-card {
  background: var(--surface-1); border: 1px solid var(--border); border-radius: 12px; padding: 16px;
  animation: fade-in 0.4s ease-out both;
}
.kpi-card[data-status] { border-left: 4px solid transparent; }
.kpi-card[data-status="good"] { border-left-color: var(--status-good); }
.kpi-card[data-status="warning"] { border-left-color: var(--status-warning); }
.kpi-card[data-status="critical"] { border-left-color: var(--status-critical); }
.kpi-top { display: flex; align-items: center; gap: 6px; color: var(--text-secondary); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.02em; }
.kpi-icon { font-size: 1rem; }
.kpi-value { font-size: 1.7rem; font-weight: 700; margin-top: 6px; font-variant-numeric: tabular-nums; }
.kpi-caption { color: var(--text-muted); font-size: 0.78rem; margin-top: 2px; }

.panel-section {
  background: var(--surface-1); border: 1px solid var(--border); border-radius: 12px;
  padding: 20px; margin-bottom: 20px; animation: fade-in 0.4s ease-out both;
}
.panel-section h2 { margin: 0 0 14px; font-size: 1.05rem; }

.charts-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; }
.chart-card { background: var(--page-plane); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
.chart-card h3 { margin: 0 0 10px; font-size: 0.85rem; color: var(--text-secondary); font-weight: 600; }
.chart-card-wide { grid-column: 1 / -1; }
.chart-svg { width: 100%; height: auto; display: block; }
.chart-bar { transition: opacity 0.15s; }
.chart-bar:hover { opacity: 0.75; }
.chart-baseline { stroke: var(--baseline); stroke-width: 1; }
.chart-axis-label { fill: var(--text-muted); font-size: 9px; }

.funil-wrap { display: flex; flex-direction: column; gap: 14px; }
.funil-etapa { display: flex; flex-direction: column; gap: 4px; }
.funil-rotulo { display: flex; justify-content: space-between; font-size: 0.9rem; }
.funil-valor { font-variant-numeric: tabular-nums; color: var(--text-secondary); }
.funil-track { background: var(--gridline); border-radius: 6px; height: 22px; overflow: hidden; }
.funil-fill { height: 100%; border-radius: 6px; transition: width 0.4s ease; }
.funil-taxa { color: var(--text-muted); font-size: 0.78rem; }

.table-wrap { overflow-x: auto; }
.tabela-toolbar { margin-bottom: 10px; }
.tabela-busca { width: 100%; max-width: 320px; padding: 8px 12px; border-radius: 8px; border: 1px solid var(--border); background: var(--page-plane); color: var(--text-primary); font-size: 0.85rem; }
.tabela-campanhas { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
table[data-sortable="true"] th { cursor: pointer; user-select: none; }
table[data-sortable="true"] th:hover { color: var(--text-primary); }
table[data-sortable="true"] th.sort-asc::after { content: " \\25B2"; }
table[data-sortable="true"] th.sort-desc::after { content: " \\25BC"; }
.tabela-campanhas th { text-align: left; color: var(--text-secondary); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.02em; padding: 8px 10px; border-bottom: 1px solid var(--gridline); white-space: nowrap; }
.tabela-campanhas td { padding: 10px; border-bottom: 1px solid var(--gridline); white-space: nowrap; }
.tabela-campanhas td.num { font-variant-numeric: tabular-nums; text-align: right; }
.tabela-campanhas tbody tr:hover { background: var(--page-plane); }

.pill { font-size: 0.78rem; padding: 3px 10px; border-radius: 999px; font-weight: 600; white-space: nowrap; }
.pill-good { background: var(--status-good-bg); color: var(--status-good); }
.pill-warning { background: var(--status-warning-bg); color: #d99a1a; }
.pill-critical { background: var(--status-critical-bg); color: var(--status-critical); }

.cards-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 14px; }
.lista-card { background: var(--page-plane); border: 1px solid var(--border); border-radius: 10px; padding: 14px; border-top: 3px solid transparent; }
.lista-card[data-status="good"] { border-top-color: var(--status-good); }
.lista-card[data-status="warning"] { border-top-color: var(--status-warning); }
.lista-card[data-status="critical"] { border-top-color: var(--status-critical); }
.lista-card[data-status="neutral"] { border-top-color: var(--series-1); }
.lista-card h3 { margin: 0 0 8px; font-size: 0.9rem; }
.lista-card ul { margin: 0; padding-left: 18px; font-size: 0.88rem; }
.lista-card li { margin-bottom: 4px; }
.lista-card li.vazio { color: var(--text-muted); list-style: none; margin-left: -18px; }

.alertas-list { display: flex; flex-direction: column; gap: 6px; }
.alerta-linha { display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-radius: 8px; background: var(--page-plane); font-size: 0.88rem; flex-wrap: wrap; }
.alerta-rotulo { font-weight: 600; min-width: 90px; }
.alerta-texto { color: var(--text-secondary); }

.resumo-lista { margin: 0; padding-left: 20px; }
.resumo-lista li { margin-bottom: 8px; }

.empty-state { color: var(--text-muted); font-size: 0.85rem; padding: 20px 0; text-align: center; }

footer { color: var(--text-muted); font-size: 0.78rem; text-align: center; margin-top: 24px; }
footer code { background: var(--status-muted-bg); padding: 1px 5px; border-radius: 4px; }

.dado-badge { margin-left: auto; font-size: 0.65rem; padding: 1px 6px; border-radius: 999px; text-transform: uppercase; letter-spacing: 0.03em; font-weight: 700; }
.dado-badge-real { background: var(--status-good-bg); color: var(--status-good); }
.dado-badge-manual { background: var(--status-muted-bg); color: var(--text-secondary); }
.dado-badge-estimado { background: var(--status-warning-bg); color: #d99a1a; }
.dado-badge-indisponivel { background: var(--status-muted-bg); color: var(--text-muted); }

.status-painel { }
.status-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; margin-bottom: 10px; }
.status-item { display: flex; flex-direction: column; gap: 2px; }
.status-item-label { color: var(--text-muted); font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.02em; }
.status-item-valor { font-variant-numeric: tabular-nums; font-size: 0.92rem; }

.stale-banner {
  background: var(--status-critical-bg); color: var(--status-critical); border-radius: 8px;
  padding: 10px 14px; font-size: 0.88rem; font-weight: 600; margin: 10px 0;
}

.atualizar-agora-wrap { display: flex; align-items: center; gap: 12px; margin-top: 12px; flex-wrap: wrap; }
.btn-atualizar {
  background: var(--series-1); color: #fff; border: none; border-radius: 8px; padding: 10px 20px;
  font-weight: 700; font-size: 0.88rem; letter-spacing: 0.02em; cursor: pointer; transition: opacity 0.15s;
}
.btn-atualizar:hover:not(:disabled) { opacity: 0.85; }
.btn-atualizar:disabled { background: var(--status-muted-bg); color: var(--text-muted); cursor: not-allowed; }
.atualizar-progresso { font-size: 0.85rem; color: var(--text-secondary); }
.atualizar-progresso[data-status="erro"] { color: var(--status-critical); font-weight: 600; }
.atualizar-progresso[data-status="ok"] { color: var(--status-good); font-weight: 600; }

.resumo-diretor-painel { border: 1px solid var(--series-1); }
.resumo-diretor-painel h2 { font-size: 1.15rem; }
.resumo-diretor-lista { margin: 0; padding-left: 20px; }
.resumo-diretor-lista li { margin-bottom: 8px; font-size: 0.95rem; }

.pill-muted { background: var(--status-muted-bg); color: var(--text-secondary); }

.vendas-conferencia { display: flex; align-items: center; gap: 10px; background: var(--page-plane); border: 1px solid var(--border); border-radius: 8px; padding: 10px 14px; margin-top: 10px; font-size: 0.85rem; color: var(--text-secondary); flex-wrap: wrap; }
.vendas-atualizado { color: var(--text-muted); font-size: 0.78rem; margin: 10px 0 0; }

.tabela-lab th, .tabela-lab td { white-space: nowrap; }
.tabela-lab .motivo-col { white-space: normal; min-width: 220px; color: var(--text-secondary); font-size: 0.85rem; }

.lab-intro { color: var(--text-secondary); font-size: 0.9rem; margin: 0; }

.sugestoes-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; }
.sugestao-card { background: var(--page-plane); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
.sugestao-card h4 { margin: 0 0 8px; font-size: 0.95rem; }
.sugestao-card p { margin: 4px 0; font-size: 0.85rem; color: var(--text-secondary); }
.sugestao-card p strong { color: var(--text-primary); }
.sugestao-meta { display: flex; gap: 6px; margin-top: 8px !important; }
.sugestao-disclaimer { font-style: italic; font-size: 0.76rem !important; color: var(--text-muted) !important; margin-top: 6px !important; }
.sub-secao-titulo { font-size: 0.9rem; color: var(--text-secondary); margin: 18px 0 10px; }
.resumo-ia-campanha-card { background: var(--page-plane); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }
.resumo-ia-campanha-card h4 { margin: 0 0 6px; font-size: 0.9rem; }
.resumo-ia-campanha-card p { margin: 0; font-size: 0.86rem; color: var(--text-secondary); line-height: 1.5; }
.ideias-gerado-em { color: var(--text-muted); font-size: 0.78rem; margin-top: 14px; }
.estrelas-confianca { color: var(--status-warning); letter-spacing: 1px; cursor: help; }

.home-status-geral { font-size: 1.3rem; font-weight: 700; padding: 14px 18px; border-radius: 12px; margin-bottom: 16px; background: var(--page-plane); border: 1px solid var(--border); }
.home-status-geral[data-status="good"] { color: var(--status-good); border-color: var(--status-good); }
.home-status-geral[data-status="warning"] { color: var(--status-warning); border-color: var(--status-warning); }
.home-status-geral[data-status="critical"] { color: var(--status-critical); border-color: var(--status-critical); }
.home-problema-oportunidade { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; margin-top: 16px; }
.home-po-card { background: var(--page-plane); border: 1px solid var(--border); border-radius: 10px; padding: 16px; }
.home-po-card strong { display: block; margin-bottom: 6px; font-size: 0.92rem; }
.home-po-card p { margin: 0; font-size: 0.88rem; color: var(--text-secondary); line-height: 1.5; }
.home-po-problema { border-left: 3px solid var(--status-critical); }
.home-po-oportunidade { border-left: 3px solid var(--status-good); }

.plano-hora-lista { display: flex; flex-direction: column; gap: 10px; margin-top: 12px; }
.plano-hora-item { display: flex; gap: 14px; align-items: flex-start; background: var(--page-plane); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; }
.plano-hora-item .plano-hora { font-weight: 700; color: var(--series-1); min-width: 52px; }
.plano-hora-item p { margin: 0; font-size: 0.88rem; color: var(--text-secondary); }

.criativos-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; margin-top: 14px; }
.criativo-card { background: var(--page-plane); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; border-top: 3px solid transparent; }
.criativo-card[data-status="good"] { border-top-color: var(--status-good); }
.criativo-card[data-status="warning"] { border-top-color: var(--status-warning); }
.criativo-card[data-status="critical"] { border-top-color: var(--status-critical); }
.criativo-card[data-status="muted"] { border-top-color: var(--text-muted); }
.criativo-thumb { width: 100%; height: 140px; object-fit: cover; display: block; background: var(--gridline); }
.criativo-thumb-vazio { display: flex; align-items: center; justify-content: center; color: var(--text-muted); font-size: 0.8rem; }
.criativo-body { padding: 12px; }
.criativo-body h4 { margin: 0 0 2px; font-size: 0.92rem; }
.criativo-meta { color: var(--text-muted); font-size: 0.76rem; margin: 0 0 8px; }
.criativo-metricas { display: flex; flex-wrap: wrap; gap: 6px 10px; font-size: 0.78rem; color: var(--text-secondary); margin-bottom: 8px; }
.criativo-nota { display: flex; align-items: center; gap: 6px; margin-bottom: 8px; }
.criativo-diagnostico { margin: 0; padding-left: 16px; font-size: 0.8rem; color: var(--text-secondary); }
.criativo-diagnostico li { margin-bottom: 3px; }

.estrategias-lista { margin: 0; padding-left: 20px; }
.estrategias-lista li { margin-bottom: 8px; font-size: 0.92rem; }

.alertas-cards-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.alerta-card { display: flex; gap: 10px; align-items: flex-start; background: var(--page-plane); border: 1px solid var(--border); border-radius: 10px; padding: 12px; border-left: 4px solid transparent; }
.alerta-card[data-status="good"] { border-left-color: var(--status-good); }
.alerta-card[data-status="warning"] { border-left-color: var(--status-warning); }
.alerta-card[data-status="critical"] { border-left-color: var(--status-critical); }
.alerta-card-icone { font-size: 1.3rem; }
.alerta-card p { margin: 2px 0 0; font-size: 0.82rem; color: var(--text-secondary); }

.acao-hoje-lista { display: flex; flex-direction: column; gap: 10px; }
.acao-hoje-item { display: flex; gap: 12px; align-items: flex-start; background: var(--page-plane); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; }
.acao-hoje-numero { background: var(--series-1); color: #fff; font-weight: 700; border-radius: 999px; width: 24px; height: 24px; display: flex; align-items: center; justify-content: center; font-size: 0.8rem; flex-shrink: 0; }
.acao-hoje-item p { margin: 2px 0; font-size: 0.88rem; color: var(--text-secondary); }
.acao-hoje-meta { font-size: 0.76rem !important; color: var(--text-muted) !important; }

@keyframes fade-in { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: translateY(0); } }
@media (prefers-reduced-motion: reduce) {
  .kpi-card, .panel-section { animation: none; }
  .funil-fill, .chart-bar { transition: none; }
}
@media (max-width: 640px) {
  .topbar-inner { flex-direction: column; align-items: flex-start; }
  .tabela-campanhas { font-size: 0.8rem; }
}
"""

_JS = """
(function () {
  var cfg = window.JDN_CONFIG || {};
  var root = document.documentElement;
  var toggle = document.getElementById('theme-toggle');
  var saved = localStorage.getItem('jdn-theme');
  if (saved) root.setAttribute('data-theme', saved);
  toggle.addEventListener('click', function () {
    var atual = root.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
    root.setAttribute('data-theme', atual);
    localStorage.setItem('jdn-theme', atual);
  });

  // Atualizacao automatica: recarrega a pagina no intervalo configurado
  // (padrao 5 min). So mostra dados novos se o arquivo tiver sido
  // regenerado nesse meio-tempo — no modo --server isso acontece sozinho
  // em segundo piano; sem servidor, rode 'python main.py dashboard'
  // de novo (ou use --watch) para o reload trazer algo novo.
  var intervaloSeg = cfg.intervaloAtualizacaoSeg || 300;
  var segundosRestantes = intervaloSeg;
  var countdownEl = document.getElementById('countdown');
  setInterval(function () {
    segundosRestantes -= 1;
    if (segundosRestantes <= 0) {
      location.reload();
      return;
    }
    var m = Math.floor(segundosRestantes / 60);
    var s = segundosRestantes % 60;
    if (countdownEl) countdownEl.textContent = m + ':' + (s < 10 ? '0' : '') + s;
  }, 1000);

  // Banner "dados desatualizados": compara agora com o horario da ultima
  // coleta embutido na pagina. Nunca esconde o resto do painel — so avisa,
  // o ultimo dado valido continua visivel embaixo do banner.
  var LIMIAR_DESATUALIZADO_MS = Math.max(intervaloSeg * 2, 600) * 1000;
  var geradoEm = cfg.geradoEmIso ? new Date(cfg.geradoEmIso) : null;
  var staleBanner = document.getElementById('stale-banner');

  function checarDesatualizado() {
    if (!geradoEm || !staleBanner) return;
    var idadeMs = Date.now() - geradoEm.getTime();
    if (idadeMs > LIMIAR_DESATUALIZADO_MS) {
      var dd = geradoEm.toLocaleDateString('pt-BR');
      var hh = geradoEm.toLocaleTimeString('pt-BR');
      staleBanner.textContent = 'Dados desatualizados — ultima coleta em ' + dd + ' ' + hh;
      staleBanner.hidden = false;
    } else {
      staleBanner.hidden = true;
    }
  }
  checarDesatualizado();
  setInterval(checarDesatualizado, 15000);

  // Botao "ATUALIZAR AGORA" — so funciona no modo --server (endpoints
  // /api/atualizar e /api/status). Dispara a coleta, mostra progresso,
  // e recarrega a pagina quando uma geracao mais nova que a atual estiver
  // pronta. Em caso de erro, mostra o motivo e MANTEM os dados antigos na
  // tela — nunca apaga o ultimo painel valido.
  var btn = document.getElementById('btn-atualizar');
  var progresso = document.getElementById('atualizar-progresso');
  if (btn && !btn.disabled) {
    btn.addEventListener('click', function () {
      btn.disabled = true;
      progresso.removeAttribute('data-status');
      progresso.textContent = 'Buscando dados novos da Meta Ads...';

      fetch('/api/atualizar', { method: 'POST' })
        .then(function (resp) {
          if (resp.status === 409) {
            progresso.textContent = 'Ja existe uma atualizacao em andamento — aguardando...';
            return;
          }
          if (!resp.ok) throw new Error('Falha ao iniciar atualizacao (HTTP ' + resp.status + ')');
          progresso.textContent = 'Coleta iniciada — recalculando campanhas, funil e recomendacoes...';
        })
        .catch(function (err) {
          progresso.setAttribute('data-status', 'erro');
          progresso.textContent = 'Erro: ' + err.message;
          btn.disabled = false;
          return;
        })
        .then(pollStatus);
    });
  }

  function pollStatus() {
    var tentativas = 0;
    var limiteTentativas = 120; // ~4 min a cada 2s
    var poll = setInterval(function () {
      tentativas += 1;
      fetch('/api/status').then(function (r) { return r.json(); }).then(function (estado) {
        if (estado.status_coleta === 'ok') {
          clearInterval(poll);
          progresso.setAttribute('data-status', 'ok');
          progresso.textContent = 'Atualizado com sucesso — recarregando...';
          setTimeout(function () { location.reload(); }, 800);
        } else if (estado.status_coleta === 'erro') {
          clearInterval(poll);
          progresso.setAttribute('data-status', 'erro');
          progresso.textContent = 'Erro na atualizacao: ' + (estado.ultimo_erro || 'motivo desconhecido') + ' — dados anteriores mantidos.';
          if (btn) btn.disabled = false;
        } else if (tentativas >= limiteTentativas) {
          clearInterval(poll);
          progresso.setAttribute('data-status', 'erro');
          progresso.textContent = 'Atualizacao demorou mais que o esperado — tente novamente.';
          if (btn) btn.disabled = false;
        }
      }).catch(function () { /* rede instavel — tenta de novo no proximo ciclo */ });
    }, 2000);
  }

  // Tabelas ordenaveis (data-sortable="true"): clique no cabecalho ordena
  // pela coluna, alternando asc/desc. Ordenacao numerica quando a coluna
  // e' toda numerica (moeda/percentual sao normalizados antes de comparar),
  // texto (locale pt-BR) caso contrario.
  function textoCelula(tr, idx) {
    var td = tr.children[idx];
    return td ? td.textContent.trim() : '';
  }
  function paraNumero(txt) {
    var limpo = txt.replace(/[R$%\\s.]/g, '').replace(',', '.');
    var n = parseFloat(limpo);
    return isNaN(n) ? null : n;
  }
  document.querySelectorAll('table[data-sortable="true"]').forEach(function (tabela) {
    var thead = tabela.querySelector('thead');
    var tbody = tabela.querySelector('tbody');
    if (!thead || !tbody) return;
    var ths = Array.prototype.slice.call(thead.querySelectorAll('th'));
    ths.forEach(function (th, idx) {
      th.addEventListener('click', function () {
        var atual = th.classList.contains('sort-asc') ? 'asc' : (th.classList.contains('sort-desc') ? 'desc' : null);
        var proxima = atual === 'asc' ? 'desc' : 'asc';
        ths.forEach(function (t) { t.classList.remove('sort-asc', 'sort-desc'); });
        th.classList.add(proxima === 'asc' ? 'sort-asc' : 'sort-desc');

        var linhas = Array.prototype.slice.call(tbody.querySelectorAll('tr'));
        var todasNumericas = linhas.every(function (tr) { return paraNumero(textoCelula(tr, idx)) !== null; });
        linhas.sort(function (a, b) {
          var va = textoCelula(a, idx), vb = textoCelula(b, idx);
          var cmp;
          if (todasNumericas) {
            cmp = paraNumero(va) - paraNumero(vb);
          } else {
            cmp = va.localeCompare(vb, 'pt-BR');
          }
          return proxima === 'asc' ? cmp : -cmp;
        });
        linhas.forEach(function (tr) { tbody.appendChild(tr); });
      });
    });
  });

  // Busca nas tabelas: filtra linhas cujo texto nao contem o termo buscado.
  document.querySelectorAll('.tabela-busca').forEach(function (input) {
    input.addEventListener('input', function () {
      var alvoId = input.getAttribute('data-target');
      var tabela = alvoId ? document.getElementById(alvoId) : null;
      if (!tabela) return;
      var termo = input.value.trim().toLowerCase();
      tabela.querySelectorAll('tbody tr').forEach(function (tr) {
        tr.style.display = !termo || tr.textContent.toLowerCase().indexOf(termo) !== -1 ? '' : 'none';
      });
    });
  });
})();
"""
