"""
Integracao com a Meta Marketing API — MODO SOMENTE LEITURA.

Nenhum modulo deste pacote e capaz de criar, editar, pausar ou publicar
qualquer coisa na Meta. Apenas consulta (GET) campanhas, conjuntos,
anuncios e insights, com paginacao, tratamento de erros e historico local.
"""

from jdn_ai_manager.integrations.meta_ads.client import MetaAdsClient
from jdn_ai_manager.integrations.meta_ads.exceptions import (
    MetaAdsError,
    MetaAPIError,
    MetaAuthError,
    MetaPermissionError,
    MetaRateLimitError,
    MetaRequestError,
)
from jdn_ai_manager.integrations.meta_ads.history import LocalHistoryStore
from jdn_ai_manager.integrations.meta_ads.insights import InsightRecord
from jdn_ai_manager.integrations.meta_ads.pixels import PixelInfo

__all__ = [
    "MetaAdsClient",
    "MetaAdsError",
    "MetaAPIError",
    "MetaAuthError",
    "MetaPermissionError",
    "MetaRateLimitError",
    "MetaRequestError",
    "LocalHistoryStore",
    "InsightRecord",
    "PixelInfo",
]
