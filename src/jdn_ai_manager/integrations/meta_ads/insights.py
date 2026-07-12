"""
Servico de leitura de insights / metricas (SOMENTE LEITURA).

Cobre os requisitos "Buscar Insights" e "Buscar metricas por periodo":
- `buscar()` e o metodo generico, com controle total sobre nivel, periodo e campos.
- `buscar_por_periodo()` e um atalho para o caso comum de "metricas entre duas datas".

Todas as consultas partem do endpoint de insights da propria conta de anuncios
(`act_{id}/insights`) com o parametro `level`, o que permite trazer metricas de
todas as campanhas/conjuntos/anuncios em uma unica chamada paginada — em vez de
uma chamada por objeto. Quando um `object_id` especifico e informado, a busca e
restrita a ele via `filtering`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from jdn_ai_manager.integrations.meta_ads.http_client import MetaGraphHTTPClient
from jdn_ai_manager.integrations.meta_ads.pagination import Paginator

NivelInsight = Literal["account", "campaign", "adset", "ad"]

CAMPOS_PADRAO_INSIGHTS = [
    "date_start",
    "date_stop",
    "campaign_id",
    "campaign_name",
    "adset_id",
    "adset_name",
    "ad_id",
    "ad_name",
    "impressions",
    "clicks",
    "spend",
    "ctr",
    "cpc",
    "cpm",
    "reach",
    "frequency",
    "actions",
    "action_values",
]

# Tipos de acao da Meta que representamos como "conversao de venda" no sistema,
# EM ORDEM DE PRIORIDADE (ver `_valor_prioritario` — usa o primeiro que
# aparecer, NUNCA soma mais de um). "purchase" e o action_type canonico
# (deduplicado) que a Meta calcula e e usado sempre que presente; os outros
# dois so entram como fallback para contas/configuracoes onde "purchase" nao
# aparece (ex.: setups so-CAPI em versoes antigas da API) — na pratica, quando
# ha uma compra real, a Meta manda VARIAS entradas redundantes (ver
# `_valor_prioritario`), entao somar mais de uma inflaria a contagem.
#
# ATENCAO: usar "offsite_conversion" (sem o sufixo completo) seria um erro
# grave aqui — esse prefixo sozinho cobre TODOS os eventos de pixel
# (add_to_cart, initiate_checkout, view_content, lead, etc.), nao so compras.
TIPOS_ACAO_VENDA = ("purchase", "omni_purchase", "offsite_conversion.fb_pixel_purchase")

# Sinais de funil (NAO sao venda). O sistema pode operar sem o evento Purchase
# disparando — nesse caso, estes tres estagios sao os unicos sinais de
# progresso disponiveis. Nunca somados como "conversoes" nem usados para
# calcular receita/ROAS — apenas contados e usados para taxas de funil.
TIPOS_ACAO_VIEW_CONTENT = ("view_content",)
TIPOS_ACAO_ADD_TO_CART = ("add_to_cart",)
TIPOS_ACAO_INITIATE_CHECKOUT = ("initiate_checkout", "initiated_checkout")

_CAMPO_FILTRO_POR_NIVEL = {
    "campaign": "campaign.id",
    "adset": "adset.id",
    "ad": "ad.id",
}


class InsightRecord(BaseModel):
    """Um registro de metricas retornado pela Meta, para um periodo e nivel especificos."""

    date_start: str | None = None
    date_stop: str | None = None
    campaign_id: str | None = None
    campaign_name: str | None = None
    adset_id: str | None = None
    adset_name: str | None = None
    ad_id: str | None = None
    ad_name: str | None = None
    impressions: int = 0
    clicks: int = 0
    spend: float = 0.0
    ctr: float = 0.0
    cpc: float = 0.0
    cpm: float = 0.0
    reach: int = 0
    frequency: float = 0.0
    actions: list[dict] = Field(default_factory=list)
    action_values: list[dict] = Field(default_factory=list)

    # Preenchidos apenas quando a busca usa `breakdowns` (ver InsightsService.buscar).
    # Campos opcionais para nao perder a dimensao do breakdown ao validar a resposta
    # da Meta (por padrao o pydantic ignora silenciosamente chaves nao declaradas).
    age: str | None = None
    gender: str | None = None
    publisher_platform: str | None = None
    platform_position: str | None = None
    region: str | None = None
    country: str | None = None

    @staticmethod
    def _valor_prioritario(itens: list[dict], tipos_em_ordem: tuple[str, ...]) -> float:
        """
        *** CRITICO: PRIORIDADE (primeiro tipo encontrado), NUNCA soma mais de
        um `action_type`, e NUNCA por substring. ***

        A Meta retorna, para o MESMO evento real, varias entradas redundantes
        sob action_types diferentes (ex.: um unico Purchase real aparece
        simultaneamente como "purchase", "omni_purchase",
        "offsite_conversion.fb_pixel_purchase", "onsite_web_purchase",
        "web_in_store_purchase" etc. — todas com o MESMO valor). Somar
        qualquer combinacao de mais de um desses infla a contagem real (bug
        ja encontrado em producao nesta conta: 2 compras reais viraram 16
        somando por substring; a mesma inflacao aconteceria somando por
        prioridade "purchase" + "omni_purchase" ao mesmo tempo). Por isso
        este metodo pega o valor do PRIMEIRO `action_type` da lista de
        prioridade que aparecer, e para — nunca soma o resto.
        """
        disponiveis: dict[str, float] = {}
        for item in itens:
            tipo = item.get("action_type", "")
            if tipo not in disponiveis:
                disponiveis[tipo] = float(item.get("value", 0))
        for tipo in tipos_em_ordem:
            if tipo in disponiveis:
                return disponiveis[tipo]
        return 0.0

    def _somar_acoes(self, tipos_acao: tuple[str, ...]) -> int:
        return int(self._valor_prioritario(self.actions, tipos_acao))

    def total_conversoes(self, tipos_acao: tuple[str, ...] = TIPOS_ACAO_VENDA) -> int:
        """Conta compras usando o primeiro `action_type` disponivel na ordem de prioridade de `tipos_acao` (ex.: compras) — nunca soma variantes redundantes."""
        return self._somar_acoes(tipos_acao)

    def total_receita(self, tipos_acao: tuple[str, ...] = TIPOS_ACAO_VENDA) -> float:
        """Receita da primeira variante de `action_type` disponivel em `tipos_acao` (ex.: receita de compras). Nunca soma variantes redundantes — ver `_valor_prioritario`."""
        return self._valor_prioritario(self.action_values, tipos_acao)

    def total_view_content(self) -> int:
        """Sinal de funil (topo): visualizacoes de conteudo da pagina. NAO e venda."""
        return self._somar_acoes(TIPOS_ACAO_VIEW_CONTENT)

    def total_add_to_cart(self) -> int:
        """Sinal de funil (meio): adicoes ao carrinho. NAO e venda."""
        return self._somar_acoes(TIPOS_ACAO_ADD_TO_CART)

    def total_initiate_checkout(self) -> int:
        """Sinal de funil (fundo): inicios de checkout. NUNCA tratar como venda concluida."""
        return self._somar_acoes(TIPOS_ACAO_INITIATE_CHECKOUT)


class InsightsService:
    """Busca metricas de desempenho (insights) da conta de anuncios."""

    def __init__(self, http_client: MetaGraphHTTPClient, ad_account_id: str, paginator: Paginator | None = None):
        self._http_client = http_client
        self._ad_account_id = ad_account_id
        self._paginator = paginator or Paginator(http_client)

    def buscar(
        self,
        nivel: NivelInsight,
        object_id: str | None = None,
        date_preset: str | None = "last_30d",
        time_range: dict[str, str] | None = None,
        time_increment: int | str | None = None,
        campos: list[str] | None = None,
        breakdowns: list[str] | None = None,
        limit: int = 200,
    ) -> list[InsightRecord]:
        """
        Busca insights no `nivel` informado ("account", "campaign", "adset" ou "ad").

        - `date_preset`: atalho da propria Meta (ex.: "last_7d", "last_30d", "this_month").
          Ignorado se `time_range` for informado.
        - `time_range`: período customizado, ex.: {"since": "2026-01-01", "until": "2026-01-31"}.
        - `time_increment`: 1 para quebrar os resultados por dia; "all_days" (padrao da API)
          para um unico total do periodo inteiro.
        - `object_id`: restringe a busca a uma campanha/conjunto/anuncio especifico.
        - `breakdowns`: dimensoes adicionais da propria Meta, ex.: ["age", "gender"],
          ["publisher_platform", "platform_position"], ["region"] ou ["country"]. Cada
          combinacao de valores vira uma linha extra no resultado (mais granular).
        """
        params: dict = {
            "level": nivel,
            "fields": campos or CAMPOS_PADRAO_INSIGHTS,
            "limit": limit,
        }
        if time_range:
            params["time_range"] = time_range
        elif date_preset:
            params["date_preset"] = date_preset
        if time_increment is not None:
            params["time_increment"] = time_increment
        if breakdowns:
            params["breakdowns"] = breakdowns

        if object_id and nivel in _CAMPO_FILTRO_POR_NIVEL:
            params["filtering"] = [
                {"field": _CAMPO_FILTRO_POR_NIVEL[nivel], "operator": "IN", "value": [object_id]}
            ]

        itens_brutos = self._paginator.listar_todos(f"act_{self._ad_account_id}/insights", params)
        return [InsightRecord(**item) for item in itens_brutos]

    def buscar_por_periodo(
        self,
        nivel: NivelInsight,
        desde: str,
        ate: str,
        object_id: str | None = None,
        quebrar_por_dia: bool = True,
        campos: list[str] | None = None,
    ) -> list[InsightRecord]:
        """Atalho para buscar metricas entre duas datas (formato "AAAA-MM-DD")."""
        return self.buscar(
            nivel=nivel,
            object_id=object_id,
            date_preset=None,
            time_range={"since": desde, "until": ate},
            time_increment=1 if quebrar_por_dia else None,
            campos=campos,
        )
