"""
Agrupamento generico de insights por uma dimensao de breakdown da Meta
(idade, sexo, posicionamento, regiao) — uma unica funcao reutilizavel em vez
de um analisador dedicado por dimensao.

Requer que os insights tenham sido buscados com o parametro `breakdowns`
correspondente (ver `MetaAdsClient.buscar_insights(..., breakdowns=[...])`).
"""

from __future__ import annotations

from dataclasses import dataclass

from jdn_ai_manager.analytics.metrics import Metricas, agregar
from jdn_ai_manager.integrations.meta_ads.insights import InsightRecord


@dataclass
class GrupoBreakdown:
    chave: str
    metricas: Metricas


def agrupar_por_campo(insights: list[InsightRecord], campo: str) -> list[GrupoBreakdown]:
    """
    Agrupa insights por um campo de breakdown (ex.: 'age', 'gender',
    'publisher_platform', 'platform_position', 'region', 'country').
    Registros sem esse campo preenchido (breakdown nao usado na busca)
    caem em 'desconhecido'.
    """
    grupos: dict[str, list[InsightRecord]] = {}
    for i in insights:
        valor = getattr(i, campo, None) or "desconhecido"
        grupos.setdefault(valor, []).append(i)
    return [GrupoBreakdown(chave=chave, metricas=agregar(registros)) for chave, registros in grupos.items()]


def melhores_por_campo(insights: list[InsightRecord], campo: str, limite: int = 3) -> list[GrupoBreakdown]:
    """Ranking dos melhores grupos por CTR (metrica sempre disponivel, mesmo sem Purchase)."""
    grupos = [g for g in agrupar_por_campo(insights, campo) if g.metricas.gasto > 0]
    return sorted(grupos, key=lambda g: g.metricas.ctr, reverse=True)[:limite]


def piores_por_campo(insights: list[InsightRecord], campo: str, limite: int = 3) -> list[GrupoBreakdown]:
    """Ranking dos piores grupos por CTR, entre os que tiveram gasto."""
    grupos = [g for g in agrupar_por_campo(insights, campo) if g.metricas.gasto > 0]
    return sorted(grupos, key=lambda g: g.metricas.ctr)[:limite]
