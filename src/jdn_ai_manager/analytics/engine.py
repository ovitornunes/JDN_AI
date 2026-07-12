"""
Motor de analise — Etapa 4.

Ponto de entrada unico que orquestra a busca de dados (via `MetaAdsClient`,
somente leitura) e os tres analisadores (`CampaignAnalyzer`, `AudienceAnalyzer`,
`CreativeAnalyzer`) para produzir um relatorio consolidado de desempenho,
alinhado a missao do sistema: reduzir CPA, aumentar ROAS, identificar
campanhas/publicos/criativos vencedores e perdedores.

Este modulo NAO toma nenhuma acao sobre a Meta — apenas le dados (via o
cliente somente-leitura) e calcula. Recomendacoes de acao ficam a cargo do
modulo `recommendations`, em uma etapa futura.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from jdn_ai_manager.analytics.audience_analyzer import AudienceAnalyzer, DesempenhoPublico
from jdn_ai_manager.analytics.campaign_analyzer import CampaignAnalyzer, DesempenhoCampanha
from jdn_ai_manager.analytics.creative_analyzer import CreativeAnalyzer, DesempenhoCriativo
from jdn_ai_manager.analytics.metrics import Metricas, agregar
from jdn_ai_manager.analytics.tendencia import VariacaoMetrica, comparar_tendencia
from jdn_ai_manager.config.settings import get_evento_config
from jdn_ai_manager.integrations.meta_ads.client import MetaAdsClient
from jdn_ai_manager.utils.logger import get_logger

logger = get_logger()


FREQUENCIA_MAXIMA_PADRAO = 3.0
"""Limite de frequencia usado para detectar fadiga de criativo quando
`frequencia_maxima_aceitavel` nao esta configurada em config_evento.json.
E uma regra pratica comum de mercado (nao uma constante universal)."""


@dataclass
class RelatorioAnalise:
    periodo: str
    resumo_geral: Metricas
    campanhas: list[DesempenhoCampanha] = field(default_factory=list)
    campanhas_vencedoras: list[DesempenhoCampanha] = field(default_factory=list)
    campanhas_perdedoras: list[DesempenhoCampanha] = field(default_factory=list)
    melhores_publicos: list[DesempenhoPublico] = field(default_factory=list)
    piores_publicos: list[DesempenhoPublico] = field(default_factory=list)
    melhores_criativos: list[DesempenhoCriativo] = field(default_factory=list)
    piores_criativos: list[DesempenhoCriativo] = field(default_factory=list)
    criativos_com_fadiga: list[DesempenhoCriativo] = field(default_factory=list)
    todos_publicos: list[DesempenhoPublico] = field(default_factory=list)
    """Todos os conjuntos de anuncios com insights no periodo (nao so os top/piores 5) — usado para avaliar CADA entidade, nao so os extremos."""
    todos_criativos: list[DesempenhoCriativo] = field(default_factory=list)
    """Todos os anuncios com insights no periodo (nao so os top/piores 5) — usado para avaliar CADA entidade, nao so os extremos."""


class MotorAnalise:
    """
    Orquestra a analise completa da conta de Meta Ads: busca insights em tres
    niveis (campanha, conjunto, anuncio) e estrutura (conjuntos/anuncios, para
    enriquecer com publico/criativo), roda os analisadores e consolida tudo
    em um `RelatorioAnalise`.
    """

    def __init__(self, client: MetaAdsClient, kpis_alvo: dict | None = None):
        self._client = client
        self._kpis_alvo = kpis_alvo if kpis_alvo is not None else get_evento_config().kpis_alvo

    def analisar(self, date_preset: str = "last_30d", desde: date | None = None, ate: date | None = None) -> RelatorioAnalise:
        """
        Busca dados da conta (somente leitura) e monta o relatorio consolidado do periodo.

        Por padrao usa um `date_preset` da Meta (ex.: "last_30d"). Se `desde`/`ate`
        forem informados, usa um intervalo de datas explicito
        (`buscar_metricas_por_periodo`) em vez do preset — necessario porque os
        presets "rolantes" (last_7d/last_30d/etc.) podem ter atraso de
        consolidacao para o dia corrente (conversoes de HOJE podem nao aparecer
        ainda em "last_30d", mesmo que ja existam via `date_preset="today"` ou um
        intervalo de datas explicito incluindo hoje). Ver achado real documentado
        em docs/PLANO_DESENVOLVIMENTO.md.
        """
        usar_intervalo = desde is not None and ate is not None
        periodo_label = f"{desde.isoformat()} a {ate.isoformat()}" if usar_intervalo else date_preset
        logger.info(f"Motor de analise: iniciando analise do periodo '{periodo_label}' (somente leitura).")

        if usar_intervalo:
            insights_campanha = self._client.buscar_metricas_por_periodo(nivel="campaign", desde=desde.isoformat(), ate=ate.isoformat(), quebrar_por_dia=False)
            insights_adset = self._client.buscar_metricas_por_periodo(nivel="adset", desde=desde.isoformat(), ate=ate.isoformat(), quebrar_por_dia=False)
            insights_ad = self._client.buscar_metricas_por_periodo(nivel="ad", desde=desde.isoformat(), ate=ate.isoformat(), quebrar_por_dia=False)
        else:
            insights_campanha = self._client.buscar_insights(nivel="campaign", date_preset=date_preset)
            insights_adset = self._client.buscar_insights(nivel="adset", date_preset=date_preset)
            insights_ad = self._client.buscar_insights(nivel="ad", date_preset=date_preset)

        conjuntos = self._client.listar_conjuntos()
        anuncios = self._client.listar_anuncios()

        campanhas_analyzer = CampaignAnalyzer(insights_campanha, self._kpis_alvo)
        publicos_analyzer = AudienceAnalyzer(insights_adset, conjuntos)
        criativos_analyzer = CreativeAnalyzer(insights_ad, anuncios)

        frequencia_maxima = self._kpis_alvo.get("frequencia_maxima_aceitavel") or FREQUENCIA_MAXIMA_PADRAO

        relatorio = RelatorioAnalise(
            periodo=periodo_label,
            resumo_geral=agregar(insights_campanha),
            campanhas=campanhas_analyzer.ranking_por_roas(),
            campanhas_vencedoras=campanhas_analyzer.vencedoras(),
            campanhas_perdedoras=campanhas_analyzer.perdedoras(),
            melhores_publicos=publicos_analyzer.melhores_publicos(),
            piores_publicos=publicos_analyzer.piores_publicos(),
            melhores_criativos=criativos_analyzer.melhores_criativos(),
            piores_criativos=criativos_analyzer.piores_criativos(),
            criativos_com_fadiga=criativos_analyzer.criativos_com_fadiga(frequencia_maxima),
            todos_publicos=publicos_analyzer.analisar(),
            todos_criativos=criativos_analyzer.analisar(),
        )

        logger.info(
            f"Motor de analise: {len(relatorio.campanhas)} campanhas analisadas "
            f"({len(relatorio.campanhas_vencedoras)} vencedoras, {len(relatorio.campanhas_perdedoras)} perdedoras)."
        )
        return relatorio

    def analisar_tendencia(self, dias: int = 7, data_referencia: date | None = None) -> list[VariacaoMetrica]:
        """
        Compara os ultimos `dias` dias com os `dias` dias imediatamente
        anteriores, em nivel de conta — usado para "o que esta melhorando" /
        "o que esta piorando" no relatorio diario.
        """
        referencia = data_referencia or date.today()
        fim_atual = referencia
        inicio_atual = referencia - timedelta(days=dias - 1)
        fim_anterior = inicio_atual - timedelta(days=1)
        inicio_anterior = fim_anterior - timedelta(days=dias - 1)

        insights_atual = self._client.buscar_metricas_por_periodo(
            nivel="account", desde=inicio_atual.isoformat(), ate=fim_atual.isoformat(), quebrar_por_dia=False
        )
        insights_anterior = self._client.buscar_metricas_por_periodo(
            nivel="account", desde=inicio_anterior.isoformat(), ate=fim_anterior.isoformat(), quebrar_por_dia=False
        )

        return comparar_tendencia(agregar(insights_atual), agregar(insights_anterior))
