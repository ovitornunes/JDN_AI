"""
Analise de desempenho por publico (Etapa 4).

Agrega insights por conjunto de anuncios (nivel="adset") e, quando a
estrutura de conjuntos (`ConjuntoAnuncios`) e fornecida, enriquece cada
resultado com os dados de segmentacao (`Publico`) correspondentes — para
identificar quais publicos performam melhor.
"""

from __future__ import annotations

from dataclasses import dataclass

from jdn_ai_manager.analytics.metrics import Metricas, agregar
from jdn_ai_manager.core.models import ConjuntoAnuncios, Publico
from jdn_ai_manager.integrations.meta_ads.insights import InsightRecord


@dataclass
class DesempenhoPublico:
    adset_id: str
    nome_conjunto: str
    metricas: Metricas
    publico: Publico | None = None
    campanha_id: str = ""
    campanha_nome: str = ""


class AudienceAnalyzer:
    """Agrega insights por conjunto de anuncios (publico) e permite ranquear os melhores."""

    def __init__(self, insights: list[InsightRecord], conjuntos: list[ConjuntoAnuncios] | None = None):
        self._insights = insights
        self._publicos_por_adset: dict[str, Publico | None] = {c.id: c.publico for c in (conjuntos or [])}

    def _agrupar_por_adset(self) -> dict[str, list[InsightRecord]]:
        grupos: dict[str, list[InsightRecord]] = {}
        for i in self._insights:
            if not i.adset_id:
                continue
            grupos.setdefault(i.adset_id, []).append(i)
        return grupos

    def analisar(self) -> list[DesempenhoPublico]:
        """Retorna o desempenho de cada conjunto de anuncios (publico) presente nos insights."""
        resultados = []
        for adset_id, registros in self._agrupar_por_adset().items():
            metricas = agregar(registros)
            nome = registros[0].adset_name or adset_id
            campanha_id = registros[0].campaign_id or ""
            campanha_nome = registros[0].campaign_name or ""
            resultados.append(DesempenhoPublico(adset_id, nome, metricas, self._publicos_por_adset.get(adset_id), campanha_id, campanha_nome))
        return resultados

    def melhores_publicos(self, limite: int = 5) -> list[DesempenhoPublico]:
        """
        Ranking dos melhores conjuntos/publicos, priorizando ROAS, depois CPA (menor),
        depois CTR — util quando nem todos os conjuntos tem receita registrada ainda.
        """

        def chave(d: DesempenhoPublico):
            return (
                -(d.metricas.roas or 0.0),
                d.metricas.cpa if d.metricas.cpa is not None else float("inf"),
                -d.metricas.ctr,
            )

        return sorted(self.analisar(), key=chave)[:limite]

    def piores_publicos(self, limite: int = 5) -> list[DesempenhoPublico]:
        """Ranking dos conjuntos/publicos com pior desempenho (maior CPA, com gasto registrado)."""
        candidatos = [d for d in self.analisar() if d.metricas.gasto > 0]
        return sorted(candidatos, key=lambda d: d.metricas.cpa or float("inf"), reverse=True)[:limite]
