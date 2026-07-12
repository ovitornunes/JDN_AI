"""
Servico de leitura de campanhas (SOMENTE LEITURA).

Busca campanhas da conta de anuncios configurada e as converte para o
modelo de dominio `Campanha`. Nenhum metodo de escrita (criar/editar/pausar
campanha) existe ou deve ser adicionado aqui.
"""

from __future__ import annotations

from jdn_ai_manager.core.models import Campanha
from jdn_ai_manager.integrations.meta_ads.http_client import MetaGraphHTTPClient
from jdn_ai_manager.integrations.meta_ads.mappers import mapear_status, parse_datetime_meta
from jdn_ai_manager.integrations.meta_ads.pagination import Paginator

CAMPOS_CAMPANHA = "id,name,objective,status,effective_status,start_time,stop_time"


class CampaignsService:
    """Busca campanhas da conta de anuncios configurada."""

    def __init__(self, http_client: MetaGraphHTTPClient, ad_account_id: str, paginator: Paginator | None = None):
        self._http_client = http_client
        self._ad_account_id = ad_account_id
        self._paginator = paginator or Paginator(http_client)

    def listar(self, status_filtro: list[str] | None = None, limit: int = 100) -> list[Campanha]:
        """
        Lista todas as campanhas da conta (paginando automaticamente).

        `status_filtro`: lista opcional de status da Meta (ex.: ["ACTIVE", "PAUSED"])
        para restringir a busca diretamente na API.
        """
        params: dict = {"fields": CAMPOS_CAMPANHA, "limit": limit}
        if status_filtro:
            params["effective_status"] = status_filtro

        itens_brutos = self._paginator.listar_todos(f"act_{self._ad_account_id}/campaigns", params)
        return [_campanha_from_api(item) for item in itens_brutos]

    def buscar_por_id(self, campanha_id: str) -> Campanha:
        """Busca uma unica campanha pelo ID."""
        item = self._http_client.get(campanha_id, {"fields": CAMPOS_CAMPANHA})
        return _campanha_from_api(item)


def _campanha_from_api(item: dict) -> Campanha:
    return Campanha(
        id=item["id"],
        nome=item.get("name", ""),
        objetivo=item.get("objective", ""),
        status=mapear_status(item.get("effective_status") or item.get("status")),
        data_inicio=parse_datetime_meta(item.get("start_time")),
        data_fim=parse_datetime_meta(item.get("stop_time")),
    )
