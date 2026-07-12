"""Excecoes especificas da integracao com a Meta Marketing API."""

from __future__ import annotations

from jdn_ai_manager.core.exceptions import JDNError


class MetaAdsError(JDNError):
    """Excecao base para qualquer erro relacionado a integracao com a Meta Ads API."""


class MetaAuthError(MetaAdsError):
    """Token ausente, invalido, expirado ou sem as permissoes necessarias (ex.: codigo 190)."""


class MetaPermissionError(MetaAdsError):
    """O token e valido, mas nao tem permissao para acessar o recurso solicitado."""


class MetaRateLimitError(MetaAdsError):
    """A conta ou o app atingiu o limite de chamadas da Graph API (ex.: codigos 4, 17, 32, 613)."""


class MetaRequestError(MetaAdsError):
    """Requisicao invalida (parametros incorretos, objeto inexistente, etc.)."""


class MetaAPIError(MetaAdsError):
    """
    Erro generico retornado pela Graph API que nao se encaixa nas categorias acima.

    Mantem o payload de erro original (`raw_error`) para diagnostico.
    """

    def __init__(self, message: str, raw_error: dict | None = None, http_status: int | None = None):
        super().__init__(message)
        self.raw_error = raw_error or {}
        self.http_status = http_status
