"""
Painel executivo — Etapa 7.

Gera um dashboard HTML autocontido e 100% local (nenhum recurso externo,
nenhuma chamada de rede, nada publicado em lugar nenhum) com o relatorio
diario do Diretor de Marketing IA. Pensado para o usuario abrir no navegador
todos os dias — e regenerado a cada execucao de "python main.py painel".

Layout e cores seguem o metodo do skill de dataviz: paleta categorica de
8 hues (aqui so a slot 1 e usada, para o grafico de vendas por dia), paleta
de status fixa (good/warning/serious/critical) para prioridade — nunca cor
sozinha, sempre com rotulo — e tema claro/escuro validado nas duas direcoes.
"""

from __future__ import annotations

import html
from datetime import date, datetime
from pathlib import Path

from jdn_ai_manager.analytics.engine import RelatorioAnalise
from jdn_ai_manager.prediction.goal_predictor import CenariosPrevisao
from jdn_ai_manager.recommendations.models import Confianca, Decisao, Prioridade, RelatorioDiario
from jdn_ai_manager.sales.sales_tracker import SalesTracker
from jdn_ai_manager.utils.helpers import formatar_moeda, formatar_percentual

CAMINHO_PADRAO = Path("reports") / "painel_executivo.html"

_BADGE_PRIORIDADE = {
    Prioridade.ALTA: ("critical", "Alta prioridade"),
    Prioridade.MEDIA: ("warning", "Media prioridade"),
    Prioridade.BAIXA: ("good", "Baixa prioridade"),
}
_LABEL_CONFIANCA = {
    Confianca.ALTA: "Confianca alta",
    Confianca.MEDIA: "Confianca media",
    Confianca.BAIXA: "Confianca baixa",
}


def _esc(texto) -> str:
    return html.escape(str(texto))


def _lista(itens: list[str], ordenada: bool = False) -> str:
    tag = "ol" if ordenada else "ul"
    linhas = "".join(f"<li>{_esc(item)}</li>" for item in itens)
    return f"<{tag}>{linhas}</{tag}>"


def _stat_tile(label: str, valor: str, caption: str = "") -> str:
    caption_html = f'<div class="stat-caption">{_esc(caption)}</div>' if caption else ""
    return (
        f'<div class="stat-tile"><div class="stat-label">{_esc(label)}</div>'
        f'<div class="stat-value">{_esc(valor)}</div>{caption_html}</div>'
    )


def _meter_meta(vendidos: int, meta: int) -> str:
    if not meta:
        return '<div class="empty-state">meta_ingressos nao configurada em config_evento.json.</div>'
    pct = min(vendidos / meta * 100, 100) if meta else 0.0
    return (
        f'<div class="meter-track" role="img" aria-label="Progresso da meta: {pct:.1f}%">'
        f'<div class="meter-fill" style="width:{pct:.1f}%"></div></div>'
        f'<div class="meter-label">{vendidos} / {meta} ingressos ({formatar_percentual(pct)})</div>'
    )


def _grafico_vendas_por_dia(tracker: SalesTracker) -> str:
    grupos = tracker.por_dia()
    if not grupos:
        return (
            '<div class="empty-state">Nenhuma venda importada ainda. '
            'Rode <code>python main.py vendas importar --arquivo &lt;csv&gt;</code>.</div>'
        )

    ultimos = grupos[-30:]
    maximo = max(g.quantidade_ingressos for g in ultimos) or 1
    largura_total, altura_util = 600, 100
    n = len(ultimos)
    gap = 2.0
    largura_barra = max((largura_total - gap * (n - 1)) / n, 3.0)

    barras = []
    for i, g in enumerate(ultimos):
        altura_barra = max((g.quantidade_ingressos / maximo) * altura_util, 2.0)
        x = i * (largura_barra + gap)
        y = altura_util - altura_barra
        barras.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{largura_barra:.1f}" height="{altura_barra:.1f}" '
            f'rx="2" class="bar"><title>{_esc(g.chave)}: {g.quantidade_ingressos} ingresso(s)</title></rect>'
        )

    return (
        f'<svg viewBox="0 0 {largura_total} {altura_util + 4}" class="chart-vendas" role="img" '
        f'aria-label="Ingressos vendidos por dia, ultimos {n} dias com venda">'
        f'<g>{"".join(barras)}'
        f'<line x1="0" y1="{altura_util}" x2="{largura_total}" y2="{altura_util}" class="baseline"/>'
        f"</g></svg>"
    )


def _card_decisao(d: Decisao) -> str:
    cor_prioridade, label_prioridade = _BADGE_PRIORIDADE[d.prioridade]
    label_confianca = _LABEL_CONFIANCA[d.confianca]
    return f"""
    <article class="decisao-card">
      <header class="decisao-header">
        <div>
          <p class="decisao-tema">{_esc(d.tema)}</p>
          <h3 class="decisao-pergunta">{_esc(d.pergunta)}</h3>
        </div>
        <div class="decisao-badges">
          <span class="badge badge-{cor_prioridade}">{_esc(label_prioridade)}</span>
          <span class="badge badge-muted">{_esc(label_confianca)}</span>
        </div>
      </header>
      <p class="decisao-diagnostico">{_esc(d.diagnostico)}</p>
      <div class="decisao-secao">
        <h4>Evidencias</h4>
        {_lista(d.evidencias)}
      </div>
      <div class="decisao-secao">
        <h4>Hipoteses</h4>
        {_lista(d.hipoteses)}
      </div>
      <div class="decisao-secao">
        <h4>Plano de acao</h4>
        {_lista(d.plano_de_acao, ordenada=True)}
      </div>
      <p class="decisao-impacto"><strong>Impacto esperado:</strong> {_esc(d.impacto_esperado)}</p>
    </article>
    """


def gerar_painel_html(
    relatorio_diario: RelatorioDiario,
    relatorio_analise: RelatorioAnalise | None,
    cenarios_previsao: CenariosPrevisao | None,
    sales_tracker: SalesTracker,
    evento_config,
    gerado_em: datetime,
) -> str:
    """Monta o HTML completo e autocontido do painel executivo."""
    nome_evento = evento_config.nome_evento or "Evento"
    meta_ingressos = evento_config.meta_ingressos
    vendidos = sales_tracker.total_ingressos_vendidos()
    arrecadado = sales_tracker.total_arrecadado()

    gasto_ads = relatorio_analise.resumo_geral.gasto if relatorio_analise else 0.0
    roas_geral = relatorio_analise.resumo_geral.roas if relatorio_analise else None
    cpa_geral = relatorio_analise.resumo_geral.cpa if relatorio_analise else None

    preco_medio = sales_tracker.preco_medio_ingresso(evento_config.raw.get("meta_vendas", {}).get("preco_medio_ingresso", 0.0))
    faturamento_previsto = (
        cenarios_previsao.realista.projecao_ingressos_na_data_limite * preco_medio if cenarios_previsao and preco_medio else None
    )

    stat_tiles = "".join([
        _stat_tile("Ingressos vendidos", str(vendidos), f"Meta: {meta_ingressos or 'nao definida'}"),
        _stat_tile("Arrecadado", formatar_moeda(arrecadado), "Vendas importadas"),
        _stat_tile("Gasto em ads", formatar_moeda(gasto_ads), f"Periodo: {relatorio_analise.periodo}" if relatorio_analise else "Meta nao conectada"),
        _stat_tile("ROAS geral", f"{roas_geral:.2f}" if roas_geral is not None else "-", f"CPA geral: {formatar_moeda(cpa_geral) if cpa_geral is not None else '-'}"),
        _stat_tile(
            "Faturamento previsto",
            formatar_moeda(faturamento_previsto) if faturamento_previsto is not None else "-",
            "Cenario realista" if faturamento_previsto is not None else "Dados insuficientes",
        ),
    ])

    resumo_html = "".join(f"<li>{_esc(item)}</li>" for item in relatorio_diario.resumo_executivo)

    decisoes_ordenadas = relatorio_diario.decisoes_por_prioridade()
    decisoes_html = "".join(_card_decisao(d) for d in decisoes_ordenadas)

    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Painel Executivo — {_esc(nome_evento)}</title>
<style>
  :root {{
    --surface-1: #fcfcfb;
    --page-plane: #f9f9f7;
    --text-primary: #0b0b0b;
    --text-secondary: #52514e;
    --text-muted: #898781;
    --gridline: #e1e0d9;
    --baseline: #c3c2b7;
    --border: rgba(11,11,11,0.10);
    --series-1: #2a78d6;
    --status-good: #0ca30c;
    --status-warning: #fab219;
    --status-serious: #ec835a;
    --status-critical: #d03b3b;
    --status-good-bg: #e6f6e6;
    --status-warning-bg: #fff4de;
    --status-critical-bg: #fbe6e6;
    --status-muted-bg: #ececea;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --surface-1: #1a1a19;
      --page-plane: #0d0d0d;
      --text-primary: #ffffff;
      --text-secondary: #c3c2b7;
      --text-muted: #898781;
      --gridline: #2c2c2a;
      --baseline: #383835;
      --border: rgba(255,255,255,0.10);
      --series-1: #3987e5;
      --status-good: #0ca30c;
      --status-warning: #fab219;
      --status-serious: #ec835a;
      --status-critical: #e66767;
      --status-good-bg: #123312;
      --status-warning-bg: #3a2e0f;
      --status-critical-bg: #3a1414;
      --status-muted-bg: #2c2c2a;
    }}
  }}
  :root[data-theme="dark"] {{
    --surface-1: #1a1a19; --page-plane: #0d0d0d; --text-primary: #ffffff; --text-secondary: #c3c2b7;
    --text-muted: #898781; --gridline: #2c2c2a; --baseline: #383835; --border: rgba(255,255,255,0.10);
    --series-1: #3987e5; --status-critical: #e66767;
    --status-good-bg: #123312; --status-warning-bg: #3a2e0f; --status-critical-bg: #3a1414; --status-muted-bg: #2c2c2a;
  }}
  :root[data-theme="light"] {{
    --surface-1: #fcfcfb; --page-plane: #f9f9f7; --text-primary: #0b0b0b; --text-secondary: #52514e;
    --text-muted: #898781; --gridline: #e1e0d9; --baseline: #c3c2b7; --border: rgba(11,11,11,0.10);
    --series-1: #2a78d6; --status-critical: #d03b3b;
    --status-good-bg: #e6f6e6; --status-warning-bg: #fff4de; --status-critical-bg: #fbe6e6; --status-muted-bg: #ececea;
  }}

  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: var(--page-plane); color: var(--text-primary);
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    line-height: 1.5;
  }}
  .wrap {{ max-width: 960px; margin: 0 auto; padding: 24px 16px 64px; }}
  header.topo {{ margin-bottom: 24px; }}
  header.topo h1 {{ margin: 0 0 4px; font-size: 1.5rem; }}
  header.topo .subtitulo {{ color: var(--text-secondary); font-size: 0.95rem; }}
  header.topo .aviso {{ color: var(--text-muted); font-size: 0.8rem; margin-top: 8px; }}

  .stats-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
    gap: 12px; margin-bottom: 20px;
  }}
  .stat-tile {{
    background: var(--surface-1); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px;
  }}
  .stat-label {{ color: var(--text-secondary); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.02em; }}
  .stat-value {{ font-size: 1.6rem; font-weight: 600; margin-top: 4px; font-variant-numeric: tabular-nums; }}
  .stat-caption {{ color: var(--text-muted); font-size: 0.78rem; margin-top: 2px; }}

  section {{
    background: var(--surface-1); border: 1px solid var(--border); border-radius: 10px;
    padding: 18px 20px; margin-bottom: 20px;
  }}
  section > h2 {{ margin: 0 0 12px; font-size: 1.05rem; }}

  .resumo-lista {{ margin: 0; padding-left: 20px; }}
  .resumo-lista li {{ margin-bottom: 6px; }}

  .meter-track {{ background: var(--gridline); border-radius: 999px; height: 10px; overflow: hidden; }}
  .meter-fill {{ background: var(--series-1); height: 100%; border-radius: 999px 0 0 999px; }}
  .meter-label {{ color: var(--text-secondary); font-size: 0.85rem; margin-top: 6px; }}

  .chart-vendas {{ width: 100%; height: auto; display: block; }}
  .chart-vendas .bar {{ fill: var(--series-1); }}
  .chart-vendas .baseline {{ stroke: var(--baseline); stroke-width: 1; }}

  .empty-state {{ color: var(--text-muted); font-size: 0.9rem; padding: 12px 0; }}
  .empty-state code {{ background: var(--status-muted-bg); padding: 1px 5px; border-radius: 4px; }}

  .decisao-card {{
    background: var(--surface-1); border: 1px solid var(--border); border-radius: 10px;
    padding: 16px 20px; margin-bottom: 14px;
  }}
  .decisao-header {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }}
  .decisao-tema {{ color: var(--text-muted); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.02em; margin: 0; }}
  .decisao-pergunta {{ margin: 2px 0 10px; font-size: 1.05rem; }}
  .decisao-badges {{ display: flex; gap: 6px; flex-wrap: wrap; }}
  .badge {{ font-size: 0.75rem; padding: 3px 9px; border-radius: 999px; white-space: nowrap; font-weight: 600; }}
  .badge-critical {{ background: var(--status-critical-bg); color: var(--status-critical); }}
  .badge-warning {{ background: var(--status-warning-bg); color: #8a5a00; }}
  .badge-good {{ background: var(--status-good-bg); color: var(--status-good); }}
  .badge-muted {{ background: var(--status-muted-bg); color: var(--text-secondary); }}

  .decisao-diagnostico {{ font-size: 0.98rem; }}
  .decisao-secao h4 {{ margin: 10px 0 4px; font-size: 0.85rem; color: var(--text-secondary); }}
  .decisao-secao ul, .decisao-secao ol {{ margin: 0; padding-left: 20px; }}
  .decisao-secao li {{ margin-bottom: 3px; }}
  .decisao-impacto {{ margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--gridline); font-size: 0.92rem; }}

  footer {{ color: var(--text-muted); font-size: 0.78rem; text-align: center; margin-top: 24px; }}

  @media (max-width: 480px) {{
    .decisao-header {{ flex-direction: column; }}
  }}
</style>
</head>
<body>
<div class="wrap">
  <header class="topo">
    <h1>Painel Executivo — {_esc(nome_evento)}</h1>
    <div class="subtitulo">Diretor de Marketing IA · {_esc(relatorio_diario.data_referencia.isoformat())}</div>
    <div class="aviso">Sistema somente leitura. Nenhuma campanha, orcamento ou configuracao foi alterado automaticamente — todo plano de acao abaixo e uma recomendacao para execucao manual.</div>
  </header>

  <div class="stats-grid">{stat_tiles}</div>

  <section>
    <h2>O que fazer hoje</h2>
    <ol class="resumo-lista">{resumo_html}</ol>
  </section>

  <section>
    <h2>Progresso da meta</h2>
    {_meter_meta(vendidos, meta_ingressos)}
  </section>

  <section>
    <h2>Ingressos vendidos por dia</h2>
    {_grafico_vendas_por_dia(sales_tracker)}
  </section>

  <section>
    <h2>Decisoes do dia ({len(decisoes_ordenadas)})</h2>
    {decisoes_html}
  </section>

  <footer>
    Gerado localmente em {_esc(gerado_em.strftime("%Y-%m-%d %H:%M"))} por JDN AI Manager.
    Regenere a qualquer momento com <code>python main.py painel</code>.
  </footer>
</div>
</body>
</html>
"""


def salvar_painel_html(
    relatorio_diario: RelatorioDiario,
    relatorio_analise: RelatorioAnalise | None,
    cenarios_previsao: CenariosPrevisao | None,
    sales_tracker: SalesTracker,
    evento_config,
    gerado_em: datetime,
    caminho: Path | None = None,
) -> Path:
    """Gera o painel HTML e salva em disco, criando o diretorio se necessario."""
    destino = caminho or CAMINHO_PADRAO
    destino.parent.mkdir(parents=True, exist_ok=True)
    conteudo = gerar_painel_html(relatorio_diario, relatorio_analise, cenarios_previsao, sales_tracker, evento_config, gerado_em)
    destino.write_text(conteudo, encoding="utf-8")
    return destino
