"""
Cliente de integracao com a Meta Marketing API — FACADE SOMENTE LEITURA.

*** REGRAS DESTE MODULO (E DE TODA A INTEGRACAO META_ADS) ***
1. Nunca alterar campanhas, conjuntos, anuncios, criativos ou publicos.
2. Nunca pausar, ativar ou arquivar nada na Meta.
3. Nunca publicar ou editar anuncios.
4. Apenas consultar (GET) dados existentes.

Essas regras sao garantidas estruturalmente: `MetaGraphHTTPClient` (o cliente
HTTP usado por toda a integracao) so implementa metodos GET. Nao existe, em
nenhum arquivo deste pacote, um metodo de escrita para chamar.

Este arquivo une os servicos especializados (campanhas, conjuntos, anuncios,
insights) em uma unica interface de alto nivel, com nomes em portugues,
consistente com o resto do sistema.
"""

from __future__ import annotations

from datetime import datetime

from jdn_ai_manager.config.settings import Settings, get_settings
from jdn_ai_manager.core.exceptions import ConfiguracaoInvalidaError
from jdn_ai_manager.core.models import Anuncio, Campanha, ConjuntoAnuncios
from jdn_ai_manager.integrations.meta_ads.ads import AdsService
from jdn_ai_manager.integrations.meta_ads.adsets import AdSetsService
from jdn_ai_manager.integrations.meta_ads.campaigns import CampaignsService
from jdn_ai_manager.integrations.meta_ads.history import LocalHistoryStore
from jdn_ai_manager.integrations.meta_ads.http_client import MetaGraphHTTPClient
from jdn_ai_manager.integrations.meta_ads.insights import InsightRecord, InsightsService, NivelInsight
from jdn_ai_manager.integrations.meta_ads.pagination import Paginator
from jdn_ai_manager.integrations.meta_ads.interests import InteresseEncontrado, InterestsService
from jdn_ai_manager.integrations.meta_ads.pixels import PixelInfo, PixelsService
from jdn_ai_manager.utils.logger import get_logger

logger = get_logger()


def _timestamp_para_historico() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


class MetaAdsClient:
    """
    Interface de alto nivel, somente leitura, para a conta de Meta Ads configurada.

    As credenciais NUNCA sao lidas de argumentos passados em texto livre pelo
    codigo-chamador nem hardcoded — sempre vem de `Settings` (ou seja, do
    arquivo `.env`). Se `META_ACCESS_TOKEN` ou `META_AD_ACCOUNT_ID` nao
    estiverem preenchidos, o cliente falha ao ser construido, com uma
    mensagem explicando o que falta preencher no `.env`.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        historico: LocalHistoryStore | None = None,
        salvar_historico_por_padrao: bool = True,
    ):
        self._settings = settings or get_settings()
        self._validar_configuracao(self._settings)

        self._http_client = MetaGraphHTTPClient(
            access_token=self._settings.meta_access_token,
            api_version=self._settings.meta_api_version,
        )
        self._ad_account_id = self._normalizar_account_id(self._settings.meta_ad_account_id)
        self._paginator = Paginator(self._http_client)

        self._campanhas_service = CampaignsService(self._http_client, self._ad_account_id, self._paginator)
        self._adsets_service = AdSetsService(self._http_client, self._ad_account_id, self._paginator)
        self._ads_service = AdsService(self._http_client, self._ad_account_id, self._paginator)
        self._insights_service = InsightsService(self._http_client, self._ad_account_id, self._paginator)
        self._pixels_service = PixelsService(self._http_client, self._ad_account_id, self._paginator)
        self._interests_service = InterestsService(self._http_client)

        self._historico = historico or LocalHistoryStore()
        self._salvar_historico_por_padrao = salvar_historico_por_padrao

    @staticmethod
    def _validar_configuracao(settings: Settings) -> None:
        faltando = []
        if not settings.meta_access_token:
            faltando.append("META_ACCESS_TOKEN")
        if not settings.meta_ad_account_id:
            faltando.append("META_AD_ACCOUNT_ID")

        if faltando:
            raise ConfiguracaoInvalidaError(
                "Nao e possivel usar a integracao com a Meta Ads API: preencha "
                f"{', '.join(faltando)} no arquivo .env (copie .env.example para .env "
                "se ainda nao tiver feito isso)."
            )

    @staticmethod
    def _normalizar_account_id(account_id: str) -> str:
        """Aceita tanto 'act_123456' quanto '123456' e retorna sempre sem o prefixo 'act_'."""
        return account_id[4:] if account_id.startswith("act_") else account_id

    # ------------------------------------------------------------------
    # 1. Testar conexao
    # ------------------------------------------------------------------
    def testar_conexao(self) -> dict:
        """
        Verifica se o token e a conta configurados sao validos, consultando
        os dados basicos da conta de anuncios. Nao faz nenhuma alteracao.
        """
        logger.info("Testando conexao com a Meta Ads API (somente leitura).")
        dados_conta = self._http_client.get(
            f"act_{self._ad_account_id}",
            {"fields": "id,name,account_status,currency,timezone_name"},
        )
        logger.info(f"Conexao com a Meta Ads API OK. Conta: {dados_conta.get('name')} ({dados_conta.get('id')}).")
        return dados_conta

    # ------------------------------------------------------------------
    # 2. Listar pixels
    # ------------------------------------------------------------------
    def listar_pixels(self, salvar_historico: bool | None = None) -> list[PixelInfo]:
        """Lista os pixels/datasets associados a conta — usado para o alerta de saude do Pixel."""
        pixels = self._pixels_service.listar()
        self._salvar_se_habilitado("pixels", [p.model_dump(mode="json") for p in pixels], salvar_historico)
        return pixels

    # ------------------------------------------------------------------
    # 3. Buscar interesses
    # ------------------------------------------------------------------
    def buscar_interesses(self, termo: str, limit: int = 5) -> list[InteresseEncontrado]:
        """Confirma via busca real na Meta se um interesse de segmentacao existe (Central de Ideias de Publicos nunca sugere um interesse sem essa confirmacao)."""
        return self._interests_service.buscar(termo, limit=limit)

    # ------------------------------------------------------------------
    # 4. Buscar campanhas
    # ------------------------------------------------------------------
    def listar_campanhas(self, status_filtro: list[str] | None = None, salvar_historico: bool | None = None) -> list[Campanha]:
        campanhas = self._campanhas_service.listar(status_filtro=status_filtro)
        self._salvar_se_habilitado("campanhas", [c.model_dump(mode="json") for c in campanhas], salvar_historico)
        return campanhas

    # ------------------------------------------------------------------
    # 5. Buscar conjuntos
    # ------------------------------------------------------------------
    def listar_conjuntos(
        self,
        campanha_id: str | None = None,
        status_filtro: list[str] | None = None,
        salvar_historico: bool | None = None,
    ) -> list[ConjuntoAnuncios]:
        conjuntos = self._adsets_service.listar(campanha_id=campanha_id, status_filtro=status_filtro)
        identificador = campanha_id or "conta_toda"
        self._salvar_se_habilitado(
            "conjuntos", [c.model_dump(mode="json") for c in conjuntos], salvar_historico, identificador
        )
        return conjuntos

    # ------------------------------------------------------------------
    # 6. Buscar anuncios
    # ------------------------------------------------------------------
    def listar_anuncios(
        self,
        conjunto_id: str | None = None,
        status_filtro: list[str] | None = None,
        salvar_historico: bool | None = None,
    ) -> list[Anuncio]:
        anuncios = self._ads_service.listar(conjunto_id=conjunto_id, status_filtro=status_filtro)
        identificador = conjunto_id or "conta_toda"
        self._salvar_se_habilitado(
            "anuncios", [a.model_dump(mode="json") for a in anuncios], salvar_historico, identificador
        )
        return anuncios

    # ------------------------------------------------------------------
    # 7. Buscar insights
    # ------------------------------------------------------------------
    def buscar_insights(
        self,
        nivel: NivelInsight,
        object_id: str | None = None,
        date_preset: str | None = "last_30d",
        time_range: dict[str, str] | None = None,
        time_increment: int | str | None = None,
        breakdowns: list[str] | None = None,
        salvar_historico: bool | None = None,
    ) -> list[InsightRecord]:
        insights = self._insights_service.buscar(
            nivel=nivel,
            object_id=object_id,
            date_preset=date_preset,
            time_range=time_range,
            time_increment=time_increment,
            breakdowns=breakdowns,
        )
        identificador = object_id or nivel
        self._salvar_se_habilitado(
            f"insights_{nivel}", [i.model_dump(mode="json") for i in insights], salvar_historico, identificador
        )
        return insights

    # ------------------------------------------------------------------
    # 8. Buscar metricas por periodo
    # ------------------------------------------------------------------
    def buscar_metricas_por_periodo(
        self,
        nivel: NivelInsight,
        desde: str,
        ate: str,
        object_id: str | None = None,
        quebrar_por_dia: bool = True,
        salvar_historico: bool | None = None,
    ) -> list[InsightRecord]:
        insights = self._insights_service.buscar_por_periodo(
            nivel=nivel, desde=desde, ate=ate, object_id=object_id, quebrar_por_dia=quebrar_por_dia
        )
        identificador = f"{object_id or nivel}_{desde}_a_{ate}"
        self._salvar_se_habilitado(
            f"metricas_{nivel}", [i.model_dump(mode="json") for i in insights], salvar_historico, identificador
        )
        return insights

    # ------------------------------------------------------------------
    # 9. Historico local (consulta)
    # ------------------------------------------------------------------
    @property
    def historico(self) -> LocalHistoryStore:
        return self._historico

    def _salvar_se_habilitado(
        self, entidade: str, payload: list[dict], salvar_historico: bool | None, identificador: str | None = None
    ) -> None:
        deve_salvar = self._salvar_historico_por_padrao if salvar_historico is None else salvar_historico
        if deve_salvar:
            self._historico.salvar(entidade, payload, _timestamp_para_historico(), identificador)
