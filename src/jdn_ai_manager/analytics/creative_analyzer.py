"""
Analise de desempenho por criativo (Etapa 4).

Agrega insights por anuncio (nivel="ad") e, quando a estrutura de anuncios
(`Anuncio`) e fornecida, enriquece cada resultado com o `Criativo`
correspondente — para identificar quais criativos (imagem/video/copy)
performam melhor.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from jdn_ai_manager.analytics.metrics import Metricas, agregar
from jdn_ai_manager.core.models import Anuncio, Criativo
from jdn_ai_manager.integrations.meta_ads.insights import InsightRecord


@dataclass
class DesempenhoCriativo:
    ad_id: str
    nome_anuncio: str
    metricas: Metricas
    criativo: Criativo | None = None
    campanha_id: str = ""
    campanha_nome: str = ""
    criado_em: datetime | None = None


class CreativeAnalyzer:
    """Agrega insights por anuncio (criativo) e permite ranquear os melhores."""

    def __init__(self, insights: list[InsightRecord], anuncios: list[Anuncio] | None = None):
        self._insights = insights
        self._criativos_por_ad: dict[str, Criativo | None] = {a.id: a.criativo for a in (anuncios or [])}
        self._criado_em_por_ad: dict[str, datetime | None] = {a.id: a.criado_em for a in (anuncios or [])}

    def _agrupar_por_ad(self) -> dict[str, list[InsightRecord]]:
        grupos: dict[str, list[InsightRecord]] = {}
        for i in self._insights:
            if not i.ad_id:
                continue
            grupos.setdefault(i.ad_id, []).append(i)
        return grupos

    def analisar(self) -> list[DesempenhoCriativo]:
        """Retorna o desempenho de cada anuncio (criativo) presente nos insights carregados."""
        resultados = []
        for ad_id, registros in self._agrupar_por_ad().items():
            metricas = agregar(registros)
            nome = registros[0].ad_name or ad_id
            campanha_id = registros[0].campaign_id or ""
            campanha_nome = registros[0].campaign_name or ""
            resultados.append(DesempenhoCriativo(
                ad_id, nome, metricas, self._criativos_por_ad.get(ad_id),
                campanha_id, campanha_nome, self._criado_em_por_ad.get(ad_id),
            ))
        return resultados

    def melhores_criativos(self, limite: int = 5) -> list[DesempenhoCriativo]:
        """Ranking dos melhores criativos, priorizando ROAS, depois CPA (menor), depois CTR."""

        def chave(d: DesempenhoCriativo):
            return (
                -(d.metricas.roas or 0.0),
                d.metricas.cpa if d.metricas.cpa is not None else float("inf"),
                -d.metricas.ctr,
            )

        return sorted(self.analisar(), key=chave)[:limite]

    def piores_criativos(self, limite: int = 5) -> list[DesempenhoCriativo]:
        """Ranking dos criativos com pior desempenho (maior CPA, com gasto registrado)."""
        candidatos = [d for d in self.analisar() if d.metricas.gasto > 0]
        return sorted(candidatos, key=lambda d: d.metricas.cpa or float("inf"), reverse=True)[:limite]

    def criativos_com_fadiga(self, frequencia_maxima: float) -> list[DesempenhoCriativo]:
        """Criativos com frequencia acima do limite informado — candidatos a troca (fadiga de audiencia)."""
        return [d for d in self.analisar() if d.metricas.frequencia > frequencia_maxima]
