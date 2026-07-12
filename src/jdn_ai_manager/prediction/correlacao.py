"""
Correlacao entre investimento em ads e vendas (Etapa 6).

Correlaciona o GASTO DIARIO em anuncios (via insights da Meta, nivel=account,
quebrado por dia) com o VOLUME DIARIO DE VENDAS reais (via `SalesTracker`,
alimentado pela plataforma de ticketing) — nao com as "conversoes" que a
Meta atribui a si mesma, que atualmente nao capturam o evento de Purchase
(ver investigacao registrada em `docs/PLANO_DESENVOLVIMENTO.md`, Etapa 4).
Por isso essa correlacao usa vendas reais como base, nao a atribuicao da Meta.

Correlacao != causalidade: um coeficiente alto sugere associacao entre gasto
e vendas no periodo analisado, mas nao prova que o gasto causou as vendas
(outros fatores, como proximidade do evento ou fim de lote, tambem influenciam).
"""

from __future__ import annotations

from jdn_ai_manager.integrations.meta_ads.insights import InsightRecord
from jdn_ai_manager.sales.sales_tracker import SalesTracker


def correlacao_pearson(x: list[float], y: list[float]) -> float | None:
    """Coeficiente de correlacao de Pearson entre duas series numericas de mesmo tamanho."""
    n = len(x)
    if n < 3 or n != len(y):
        return None

    media_x = sum(x) / n
    media_y = sum(y) / n
    covariancia = sum((xi - media_x) * (yi - media_y) for xi, yi in zip(x, y))
    variancia_x = sum((xi - media_x) ** 2 for xi in x)
    variancia_y = sum((yi - media_y) ** 2 for yi in y)

    if variancia_x == 0 or variancia_y == 0:
        return None
    return covariancia / (variancia_x**0.5 * variancia_y**0.5)


def correlacionar_gasto_vendas(insights_diarios: list[InsightRecord], sales_tracker: SalesTracker) -> dict:
    """
    Retorna `{"correlacao": float | None, "dias_com_dados_em_comum": int}` entre
    gasto diario (Meta) e ingressos vendidos por dia (SalesTracker), considerando
    apenas as datas presentes em ambas as series.
    """
    gasto_por_dia: dict[str, float] = {}
    for insight in insights_diarios:
        if insight.date_start:
            gasto_por_dia[insight.date_start] = gasto_por_dia.get(insight.date_start, 0.0) + insight.spend

    vendas_por_dia = {g.chave: g.quantidade_ingressos for g in sales_tracker.por_dia()}

    datas_comuns = sorted(set(gasto_por_dia) & set(vendas_por_dia))
    if len(datas_comuns) < 3:
        return {"correlacao": None, "dias_com_dados_em_comum": len(datas_comuns)}

    x = [gasto_por_dia[d] for d in datas_comuns]
    y = [float(vendas_por_dia[d]) for d in datas_comuns]
    return {"correlacao": correlacao_pearson(x, y), "dias_com_dados_em_comum": len(datas_comuns)}
