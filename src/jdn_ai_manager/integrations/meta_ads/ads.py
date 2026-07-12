"""
Servico de leitura de anuncios (SOMENTE LEITURA).

Busca anuncios (de toda a conta ou de um conjunto especifico), incluindo o
criativo associado via field expansion, e os converte para o modelo de
dominio `Anuncio`. Nenhum metodo de escrita existe ou deve ser adicionado
aqui.

As metricas de desempenho (impressoes, cliques, gasto, conversoes) NAO vem
deste endpoint — elas sao obtidas separadamente via `insights.py` (a
combinacao entre anuncios e insights e feita pelos consumidores, ex.:
`analytics/engine.py`, casando por `ad_id`).
"""

from __future__ import annotations

from jdn_ai_manager.core.models import Anuncio
from jdn_ai_manager.integrations.meta_ads.http_client import MetaGraphHTTPClient
from jdn_ai_manager.integrations.meta_ads.mappers import criativo_from_raw, mapear_status, parse_datetime_meta
from jdn_ai_manager.integrations.meta_ads.pagination import Paginator

CAMPOS_ANUNCIO = (
    "id,name,adset_id,status,effective_status,created_time,"
    "creative{id,name,object_type,title,body,image_url,thumbnail_url}"
)


class AdsService:
    """Busca anuncios da conta ou de um conjunto de anuncios especifico."""

    def __init__(self, http_client: MetaGraphHTTPClient, ad_account_id: str, paginator: Paginator | None = None):
        self._http_client = http_client
        self._ad_account_id = ad_account_id
        self._paginator = paginator or Paginator(http_client)

    def listar(
        self,
        conjunto_id: str | None = None,
        status_filtro: list[str] | None = None,
        limit: int = 100,
    ) -> list[Anuncio]:
        """
        Lista anuncios. Se `conjunto_id` for informado, busca apenas os anuncios
        daquele conjunto; caso contrario, busca todos os anuncios da conta.
        """
        params: dict = {"fields": CAMPOS_ANUNCIO, "limit": limit}
        if status_filtro:
            params["effective_status"] = status_filtro

        path = f"{conjunto_id}/ads" if conjunto_id else f"act_{self._ad_account_id}/ads"
        itens_brutos = self._paginator.listar_todos(path, params)
        return [_anuncio_from_api(item) for item in itens_brutos]

    def buscar_por_id(self, anuncio_id: str) -> Anuncio:
        """Busca um unico anuncio pelo ID."""
        item = self._http_client.get(anuncio_id, {"fields": CAMPOS_ANUNCIO})
        return _anuncio_from_api(item)


def _anuncio_from_api(item: dict) -> Anuncio:
    return Anuncio(
        id=item["id"],
        nome=item.get("name", ""),
        conjunto_id=item.get("adset_id", ""),
        status=mapear_status(item.get("effective_status") or item.get("status")),
        criativo=criativo_from_raw(item.get("creative")),
        criado_em=parse_datetime_meta(item.get("created_time")),
    )
