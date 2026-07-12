"""
Servico de leitura de pixels/datasets associados a conta (SOMENTE LEITURA).

Usado principalmente para o alerta de saude do Pixel no Centro de Decisoes
(`recommendations/plano_acao.py`): quando foi o ultimo disparo registrado,
para detectar se o rastreamento parou de funcionar. Nao busca eventos
individuais (a Graph API nao expõe log de eventos brutos por privacidade —
isso so existe na UI do Events Manager).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from jdn_ai_manager.integrations.meta_ads.http_client import MetaGraphHTTPClient
from jdn_ai_manager.integrations.meta_ads.mappers import parse_datetime_meta
from jdn_ai_manager.integrations.meta_ads.pagination import Paginator

CAMPOS_PIXEL = "id,name,creation_time,last_fired_time,data_use_setting"


class PixelInfo(BaseModel):
    """Informacoes basicas de um Pixel/dataset associado a conta de anuncios."""

    id: str
    nome: str
    criado_em: datetime | None = None
    ultimo_disparo_em: datetime | None = None


class PixelsService:
    """Busca os pixels/datasets associados a conta de anuncios."""

    def __init__(self, http_client: MetaGraphHTTPClient, ad_account_id: str, paginator: Paginator | None = None):
        self._http_client = http_client
        self._ad_account_id = ad_account_id
        self._paginator = paginator or Paginator(http_client)

    def listar(self) -> list[PixelInfo]:
        itens_brutos = self._paginator.listar_todos(f"act_{self._ad_account_id}/adspixels", {"fields": CAMPOS_PIXEL})
        return [
            PixelInfo(
                id=item["id"],
                nome=item.get("name", ""),
                criado_em=parse_datetime_meta(item.get("creation_time")),
                ultimo_disparo_em=parse_datetime_meta(item.get("last_fired_time")),
            )
            for item in itens_brutos
        ]
