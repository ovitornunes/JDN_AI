"""Analise de campanhas, publicos e criativos — Etapa 4, mais tendencia de periodo."""

from jdn_ai_manager.analytics.audience_analyzer import AudienceAnalyzer, DesempenhoPublico
from jdn_ai_manager.analytics.breakdown import GrupoBreakdown, agrupar_por_campo, melhores_por_campo, piores_por_campo
from jdn_ai_manager.analytics.campaign_analyzer import CampaignAnalyzer, Classificacao, DesempenhoCampanha
from jdn_ai_manager.analytics.creative_analyzer import CreativeAnalyzer, DesempenhoCriativo
from jdn_ai_manager.analytics.engine import MotorAnalise, RelatorioAnalise
from jdn_ai_manager.analytics.metrics import Metricas, agregar
from jdn_ai_manager.analytics.tendencia import VariacaoMetrica, comparar_tendencia, melhorando, piorando
from jdn_ai_manager.analytics.vendas_meta import VendasAutomaticas, montar_vendas_automaticas

__all__ = [
    "VendasAutomaticas",
    "montar_vendas_automaticas",
    "AudienceAnalyzer",
    "DesempenhoPublico",
    "GrupoBreakdown",
    "agrupar_por_campo",
    "melhores_por_campo",
    "piores_por_campo",
    "CampaignAnalyzer",
    "Classificacao",
    "DesempenhoCampanha",
    "CreativeAnalyzer",
    "DesempenhoCriativo",
    "MotorAnalise",
    "RelatorioAnalise",
    "Metricas",
    "agregar",
    "VariacaoMetrica",
    "comparar_tendencia",
    "melhorando",
    "piorando",
]
