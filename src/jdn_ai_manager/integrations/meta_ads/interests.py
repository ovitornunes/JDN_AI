"""
Busca de interesses de segmentacao (targeting) — SOMENTE LEITURA.

Usa o endpoint de busca de interesses da Meta (`GET /search?type=adinterest`)
para CONFIRMAR se um interesse realmente existe na plataforma antes de
sugeri-lo — a "Central de Ideias de Publicos" nunca afirma que um interesse
existe sem essa confirmacao via API real. Retorna tambem o tamanho estimado
de audiencia, quando disponivel, para ajudar a priorizar. Endpoint de
LEITURA (busca), sem nenhuma escrita — nao cria nem altera nada.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from jdn_ai_manager.integrations.meta_ads.http_client import MetaGraphHTTPClient


class InteresseEncontrado(BaseModel):
    """Um interesse de segmentacao confirmado como existente na Meta, via busca real."""

    id: str
    nome: str
    tamanho_audiencia_min: int | None = None
    tamanho_audiencia_max: int | None = None
    caminho: list[str] = Field(default_factory=list)


class InterestsService:
    """Busca interesses de segmentacao reais na Meta (somente leitura — nunca cria/associa nada a uma campanha)."""

    def __init__(self, http_client: MetaGraphHTTPClient):
        self._http_client = http_client

    def buscar(self, termo: str, limit: int = 5) -> list[InteresseEncontrado]:
        """Retorna ate `limit` interesses reais que combinam com `termo`. Lista vazia significa que a Meta nao encontrou nada com esse nome — nao e um erro, e um resultado valido."""
        raw = self._http_client.get("search", {"type": "adinterest", "q": termo, "limit": limit})
        resultado = []
        for item in raw.get("data", []):
            resultado.append(InteresseEncontrado(
                id=item.get("id", ""),
                nome=item.get("name", ""),
                tamanho_audiencia_min=item.get("audience_size_lower_bound"),
                tamanho_audiencia_max=item.get("audience_size_upper_bound"),
                caminho=item.get("path") or [],
            ))
        return resultado
