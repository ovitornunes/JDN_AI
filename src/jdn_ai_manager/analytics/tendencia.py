"""
Comparacao de tendencia entre dois periodos (ex.: ultimos 7 dias vs os 7 dias
anteriores a esses) — para responder "o que esta melhorando" / "o que esta
piorando", nao so mostrar o estado atual isolado.

Funciona inteiramente sobre metricas de funil e custo (CTR, CPM, CPC,
frequencia, custo por ViewContent/AddToCart/InitiateCheckout, taxas de
funil) — nunca sobre ROAS/CPA, que dependem de receita confirmada e nao sao
comparaveis de forma confiavel quando essa receita normalmente nao existe
(ver `analytics/metrics.py`).
"""

from __future__ import annotations

from dataclasses import dataclass

from jdn_ai_manager.analytics.metrics import Metricas

LIMIAR_ESTAVEL_PCT = 5.0
"""Variacoes menores que isso (em modulo) sao consideradas ruido normal, nao uma tendencia real."""


@dataclass
class VariacaoMetrica:
    nome: str
    valor_atual: float | None
    valor_anterior: float | None
    variacao_pct: float | None
    direcao: str  # "melhorando" | "piorando" | "estavel" | "sem_dado"


def _variacao(nome: str, atual: float | None, anterior: float | None, quanto_menor_melhor: bool = False) -> VariacaoMetrica:
    if atual is None or anterior is None or anterior == 0:
        return VariacaoMetrica(nome, atual, anterior, None, "sem_dado")

    variacao_pct = (atual - anterior) / anterior * 100
    if abs(variacao_pct) < LIMIAR_ESTAVEL_PCT:
        direcao = "estavel"
    elif (variacao_pct > 0) != quanto_menor_melhor:
        direcao = "melhorando"
    else:
        direcao = "piorando"
    return VariacaoMetrica(nome, atual, anterior, variacao_pct, direcao)


def comparar_tendencia(atual: Metricas, anterior: Metricas) -> list[VariacaoMetrica]:
    """
    Compara metricas-chave entre dois periodos ja agregados (`analytics.metrics.agregar`).
    Para custos (CPM/CPC/custo por estagio/frequencia), menor e melhor; para
    CTR e taxas de funil, maior e melhor.
    """
    return [
        _variacao("CTR", atual.ctr, anterior.ctr),
        _variacao("CPM", atual.cpm, anterior.cpm, quanto_menor_melhor=True),
        _variacao("CPC", atual.cpc, anterior.cpc, quanto_menor_melhor=True),
        _variacao("Frequencia", atual.frequencia, anterior.frequencia, quanto_menor_melhor=True),
        _variacao("Custo por ViewContent", atual.custo_por_view_content, anterior.custo_por_view_content, quanto_menor_melhor=True),
        _variacao("Custo por AddToCart", atual.custo_por_add_to_cart, anterior.custo_por_add_to_cart, quanto_menor_melhor=True),
        _variacao("Custo por InitiateCheckout", atual.custo_por_initiate_checkout, anterior.custo_por_initiate_checkout, quanto_menor_melhor=True),
        _variacao("Taxa pagina -> carrinho", atual.taxa_pagina_para_carrinho, anterior.taxa_pagina_para_carrinho),
        _variacao("Taxa carrinho -> checkout", atual.taxa_carrinho_para_checkout, anterior.taxa_carrinho_para_checkout),
    ]


def melhorando(variacoes: list[VariacaoMetrica]) -> list[VariacaoMetrica]:
    return [v for v in variacoes if v.direcao == "melhorando"]


def piorando(variacoes: list[VariacaoMetrica]) -> list[VariacaoMetrica]:
    return [v for v in variacoes if v.direcao == "piorando"]
