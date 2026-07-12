"""
Servico de leitura de conjuntos de anuncios / ad sets (SOMENTE LEITURA).

Busca conjuntos de anuncios (de toda a conta ou de uma campanha especifica)
e os converte para o modelo de dominio `ConjuntoAnuncios`. Nenhum metodo de
escrita existe ou deve ser adicionado aqui.
"""

from __future__ import annotations

from jdn_ai_manager.core.models import ConjuntoAnuncios
from jdn_ai_manager.integrations.meta_ads.http_client import MetaGraphHTTPClient
from jdn_ai_manager.integrations.meta_ads.mappers import centavos_para_valor, mapear_status, publico_from_targeting
from jdn_ai_manager.integrations.meta_ads.pagination import Paginator

CAMPOS_CONJUNTO = "id,name,campaign_id,status,effective_status,daily_budget,lifetime_budget,targeting"


class AdSetsService:
    """Busca conjuntos de anuncios da conta ou de uma campanha especifica."""

    def __init__(self, http_client: MetaGraphHTTPClient, ad_account_id: str, paginator: Paginator | None = None):
        self._http_client = http_client
        self._ad_account_id = ad_account_id
        self._paginator = paginator or Paginator(http_client)

    def listar(
        self,
        campanha_id: str | None = None,
        status_filtro: list[str] | None = None,
        limit: int = 100,
    ) -> list[ConjuntoAnuncios]:
        """
        Lista conjuntos de anuncios. Se `campanha_id` for informado, busca apenas os
        conjuntos daquela campanha; caso contrario, busca todos os conjuntos da conta.
        """
        params: dict = {"fields": CAMPOS_CONJUNTO, "limit": limit}
        if status_filtro:
            params["effective_status"] = status_filtro

        path = f"{campanha_id}/adsets" if campanha_id else f"act_{self._ad_account_id}/adsets"
        itens_brutos = self._paginator.listar_todos(path, params)
        return [_conjunto_from_api(item) for item in itens_brutos]

    def buscar_por_id(self, conjunto_id: str) -> ConjuntoAnuncios:
        """Busca um unico conjunto de anuncios pelo ID."""
        item = self._http_client.get(conjunto_id, {"fields": CAMPOS_CONJUNTO})
        return _conjunto_from_api(item)


def _conjunto_from_api(item: dict) -> ConjuntoAnuncios:
    return ConjuntoAnuncios(
        id=item["id"],
        nome=item.get("name", ""),
        campanha_id=item.get("campaign_id", ""),
        status=mapear_status(item.get("effective_status") or item.get("status")),
        publico=publico_from_targeting(item["id"], item.get("targeting")),
        orcamento_diario=centavos_para_valor(item.get("daily_budget")),
    )
