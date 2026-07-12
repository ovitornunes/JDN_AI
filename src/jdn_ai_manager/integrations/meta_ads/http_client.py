"""
Cliente HTTP de baixo nivel para a Meta Graph API (Marketing API).

*** MODO SOMENTE LEITURA ***
Esta classe expoe deliberadamente apenas metodos GET (`get` e `get_absolute`).
Nao existe, e nunca deve existir aqui, nenhum metodo `post`, `put`, `patch` ou
`delete` — o sistema nao tem capacidade de alterar campanhas, conjuntos,
anuncios, criativos ou publicos na Meta. Qualquer necessidade de escrita
exigiria um novo modulo explicito, criado apenas mediante autorizacao
especifica do usuario.

Responsabilidades deste modulo:
- Montar requisicoes autenticadas para a Graph API.
- Tratar erros retornados pela API, convertendo-os nas excecoes definidas em
  `exceptions.py`.
- Aplicar novas tentativas (retry) com backoff para erros transitorios
  (rate limit / erros 5xx).
- Emitir logs sobre uso de rate limit quando a API informa esse dado.

A paginacao em si fica em `pagination.py`, que usa `get`/`get_absolute` deste
cliente.
"""

from __future__ import annotations

import json
import time
from typing import Any

import requests

from jdn_ai_manager.integrations.meta_ads.exceptions import (
    MetaAdsError,
    MetaAPIError,
    MetaAuthError,
    MetaPermissionError,
    MetaRateLimitError,
    MetaRequestError,
)
from jdn_ai_manager.utils.logger import get_logger

logger = get_logger()

GRAPH_API_BASE_URL = "https://graph.facebook.com"

# Codigos de erro da Graph API que indicam problema de autenticacao/token.
_AUTH_ERROR_CODES = {190}
# Codigos de erro da Graph API que indicam rate limiting.
_RATE_LIMIT_ERROR_CODES = {4, 17, 32, 613}
# Codigos de erro da Graph API que indicam falta de permissao.
_PERMISSION_ERROR_CODES = {10, 200, 299}


def _mapear_erro_graph_api(payload: dict, http_status: int) -> MetaAPIError:
    """Converte o corpo de erro da Graph API na excecao mais especifica possivel."""
    erro = payload.get("error", {}) if isinstance(payload, dict) else {}
    codigo = erro.get("code")
    mensagem = erro.get("message", "Erro desconhecido retornado pela Meta Graph API.")
    fbtrace_id = erro.get("fbtrace_id")

    mensagem_completa = f"[Meta Graph API] {mensagem} (codigo={codigo}, fbtrace_id={fbtrace_id})"

    if codigo in _AUTH_ERROR_CODES or http_status == 401:
        return MetaAuthError(mensagem_completa)
    if codigo in _PERMISSION_ERROR_CODES or http_status == 403:
        return MetaPermissionError(mensagem_completa)
    if codigo in _RATE_LIMIT_ERROR_CODES or http_status == 429:
        return MetaRateLimitError(mensagem_completa)
    if http_status is not None and 400 <= http_status < 500:
        return MetaRequestError(mensagem_completa)
    return MetaAPIError(mensagem_completa, raw_error=erro, http_status=http_status)


class MetaGraphHTTPClient:
    """
    Cliente HTTP somente-leitura para a Meta Graph API.

    Nao possui nenhum metodo de escrita. Apenas `get()` (requisicao relativa
    a base da API) e `get_absolute()` (usado para seguir links de paginacao,
    que ja vem como URL completa da propria API).
    """

    def __init__(
        self,
        access_token: str,
        api_version: str = "v19.0",
        timeout: int = 30,
        max_retries: int = 3,
        backoff_base_seconds: float = 1.5,
    ):
        if not access_token:
            raise MetaAuthError(
                "Nenhum META_ACCESS_TOKEN configurado. Preencha o arquivo .env antes de "
                "usar a integracao com a Meta Ads API."
            )

        self._access_token = access_token
        self._api_version = api_version
        self._timeout = timeout
        self._max_retries = max_retries
        self._backoff_base_seconds = backoff_base_seconds
        self._session = requests.Session()

    def _url_base(self) -> str:
        return f"{GRAPH_API_BASE_URL}/{self._api_version}"

    def _redigir_token(self, texto: str) -> str:
        """
        Remove o access_token de qualquer texto antes de ele ir para logs ou
        excecoes. Necessario porque excecoes de rede do `requests` (ex.:
        falha de DNS/conexao) frequentemente incluem a URL completa da
        requisicao — que contem o token como query parameter — na sua
        representacao em texto.
        """
        if not self._access_token:
            return texto
        return texto.replace(self._access_token, "***REDACTED***")

    def _preparar_params(self, params: dict[str, Any] | None) -> dict[str, Any]:
        """Serializa parametros complexos (dict/list) como JSON, exigido pela Graph API."""
        params = dict(params or {})
        params["access_token"] = self._access_token
        for chave, valor in list(params.items()):
            if isinstance(valor, (dict, list)):
                params[chave] = json.dumps(valor)
        return params

    def _executar_com_retry(self, fazer_requisicao) -> dict:
        """Executa `fazer_requisicao` com novas tentativas para erros transitorios."""
        ultima_excecao: Exception | None = None

        for tentativa in range(1, self._max_retries + 1):
            try:
                resposta = fazer_requisicao()
            except requests.RequestException as exc:
                ultima_excecao = exc
                logger.warning(
                    f"Falha de rede ao chamar a Meta Graph API (tentativa {tentativa}): "
                    f"{self._redigir_token(str(exc))}"
                )
                time.sleep(self._backoff_base_seconds * tentativa)
                continue

            self._registrar_uso_rate_limit(resposta)

            if resposta.status_code == 200:
                return resposta.json()

            try:
                payload_erro = resposta.json()
            except ValueError:
                payload_erro = {}

            erro = _mapear_erro_graph_api(payload_erro, resposta.status_code)

            transitorio = isinstance(erro, MetaRateLimitError) or resposta.status_code >= 500
            if transitorio and tentativa < self._max_retries:
                espera = self._backoff_base_seconds * (2 ** (tentativa - 1))
                logger.warning(
                    f"Erro transitorio da Meta Graph API (tentativa {tentativa}/{self._max_retries}): "
                    f"{erro}. Aguardando {espera:.1f}s antes de tentar novamente."
                )
                time.sleep(espera)
                ultima_excecao = erro
                continue

            raise erro

        assert ultima_excecao is not None
        if isinstance(ultima_excecao, MetaAdsError):
            raise ultima_excecao
        raise MetaAPIError(
            f"Falha apos {self._max_retries} tentativas: {self._redigir_token(str(ultima_excecao))}"
        )

    def _registrar_uso_rate_limit(self, resposta: requests.Response) -> None:
        """Registra um log de aviso se a API sinalizar uso alto de rate limit (best-effort)."""
        cabecalho = resposta.headers.get("X-Business-Use-Case-Usage") or resposta.headers.get("X-App-Usage")
        if not cabecalho:
            return
        try:
            uso = json.loads(cabecalho)
        except ValueError:
            return

        def _percentuais(valor) -> list[int]:
            if isinstance(valor, dict):
                return [v for k, v in valor.items() if isinstance(v, int)]
            if isinstance(valor, list):
                resultado = []
                for item in valor:
                    if isinstance(item, dict):
                        resultado.extend(v for v in item.values() if isinstance(v, int))
                return resultado
            return []

        percentuais = _percentuais(uso)
        if percentuais and max(percentuais) >= 75:
            logger.warning(f"Uso de rate limit da Meta Graph API proximo do limite: {uso}")

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict:
        """Executa uma requisicao GET relativa a base da API (ex.: path='act_123/campaigns')."""
        url = f"{self._url_base()}/{path.lstrip('/')}"
        params_finais = self._preparar_params(params)
        return self._executar_com_retry(lambda: self._session.get(url, params=params_finais, timeout=self._timeout))

    def get_absolute(self, url: str) -> dict:
        """
        Executa uma requisicao GET para uma URL absoluta ja pronta, tipicamente o
        campo `paging.next` retornado pela propria Graph API (ja inclui o token).
        """
        return self._executar_com_retry(lambda: self._session.get(url, timeout=self._timeout))
