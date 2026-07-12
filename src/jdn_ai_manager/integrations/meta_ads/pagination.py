"""
Tratamento de paginacao da Meta Graph API.

A Graph API retorna resultados em paginas, com um campo `paging.next`
contendo a URL completa da proxima pagina (ou ausente, quando nao ha mais
dados). Este modulo isola essa logica em um unico lugar, para que os
servicos de campanhas/conjuntos/anuncios/insights nao precisem repeti-la.
"""

from __future__ import annotations

from typing import Any, Iterator

from jdn_ai_manager.integrations.meta_ads.http_client import MetaGraphHTTPClient
from jdn_ai_manager.utils.logger import get_logger

logger = get_logger()

# Limite de seguranca para evitar loops indefinidos caso a API retorne
# paginas de forma inesperada (ex.: `next` apontando em circulo).
LIMITE_PADRAO_DE_PAGINAS = 200


class Paginator:
    """Segue os links `paging.next` da Graph API e entrega cada item individualmente."""

    def __init__(self, http_client: MetaGraphHTTPClient, limite_paginas: int = LIMITE_PADRAO_DE_PAGINAS):
        self._http_client = http_client
        self._limite_paginas = limite_paginas

    def iterar(self, path: str, params: dict[str, Any] | None = None) -> Iterator[dict]:
        """Itera sobre todos os itens de `data`, buscando novas paginas conforme necessario."""
        pagina_atual = self._http_client.get(path, params)
        paginas_percorridas = 1

        while True:
            itens = pagina_atual.get("data", [])
            for item in itens:
                yield item

            proxima_url = pagina_atual.get("paging", {}).get("next")
            if not proxima_url:
                return

            if paginas_percorridas >= self._limite_paginas:
                logger.warning(
                    f"Limite de {self._limite_paginas} paginas atingido em '{path}'. "
                    "Interrompendo paginacao por seguranca."
                )
                return

            pagina_atual = self._http_client.get_absolute(proxima_url)
            paginas_percorridas += 1

    def listar_todos(self, path: str, params: dict[str, Any] | None = None) -> list[dict]:
        """Variante de `iterar` que retorna uma lista materializada em vez de um gerador."""
        return list(self.iterar(path, params))
