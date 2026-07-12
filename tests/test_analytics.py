"""
Testes do motor de analise (Etapa 4).

Todos os dados aqui sao sinteticos (InsightRecord construidos a mao) — nenhum
teste faz chamada de rede nem depende de credenciais da Meta.
"""

from __future__ import annotations

from jdn_ai_manager.analytics.audience_analyzer import AudienceAnalyzer
from jdn_ai_manager.analytics.campaign_analyzer import CampaignAnalyzer, Classificacao
from jdn_ai_manager.analytics.creative_analyzer import CreativeAnalyzer
from jdn_ai_manager.analytics.metrics import Metricas, agregar
from jdn_ai_manager.core.models import Anuncio, ConjuntoAnuncios, Criativo, Publico
from jdn_ai_manager.integrations.meta_ads.insights import InsightRecord


def _insight(**overrides) -> InsightRecord:
    base = dict(
        date_start="2026-07-01",
        date_stop="2026-07-01",
        campaign_id="c1",
        campaign_name="Campanha 1",
        adset_id="as1",
        adset_name="Conjunto 1",
        ad_id="ad1",
        ad_name="Anuncio 1",
        impressions=1000,
        clicks=50,
        spend=100.0,
        reach=800,
        actions=[],
        action_values=[],
    )
    base.update(overrides)
    return InsightRecord(**base)


class TestMetricas:
    def test_ctr_cpc_cpm(self):
        m = Metricas(impressoes=1000, cliques=50, gasto=100.0)
        assert m.ctr == 5.0
        assert m.cpc == 2.0
        assert m.cpm == 100.0

    def test_cpa_none_sem_conversao(self):
        m = Metricas(impressoes=1000, cliques=50, gasto=100.0, conversoes=0)
        assert m.cpa is None

    def test_cpa_com_conversao(self):
        m = Metricas(gasto=100.0, conversoes=4)
        assert m.cpa == 25.0

    def test_roas_none_sem_gasto(self):
        m = Metricas(gasto=0.0, receita=500.0)
        assert m.roas is None

    def test_roas_com_gasto(self):
        m = Metricas(gasto=100.0, receita=350.0)
        assert m.roas == 3.5

    def test_roas_none_sem_receita_confirmada_mesmo_com_gasto(self):
        """Regressao critica: gasto > 0 e receita = 0 (nenhum Purchase) NUNCA pode virar ROAS 0.00 — isso afirmaria um resultado que nao foi medido."""
        m = Metricas(gasto=208.48, receita=0.0, conversoes=0)
        assert m.roas is None

    def test_funil_custos_e_taxas(self):
        m = Metricas(gasto=100.0, cliques=50, view_content=40, add_to_cart=10, initiate_checkout=2)
        assert m.custo_por_view_content == 2.5
        assert m.custo_por_add_to_cart == 10.0
        assert m.custo_por_initiate_checkout == 50.0
        assert m.taxa_clique_para_pagina == 80.0
        assert m.taxa_pagina_para_carrinho == 25.0
        assert m.taxa_carrinho_para_checkout == 20.0

    def test_funil_custos_none_sem_eventos(self):
        m = Metricas(gasto=100.0, cliques=50)
        assert m.custo_por_view_content is None
        assert m.custo_por_add_to_cart is None
        assert m.custo_por_initiate_checkout is None
        assert m.taxa_pagina_para_carrinho is None
        assert m.taxa_carrinho_para_checkout is None


class TestAgregar:
    def test_soma_dois_dias(self):
        dia1 = _insight(impressions=1000, clicks=50, spend=100.0, reach=800)
        dia2 = _insight(impressions=500, clicks=20, spend=40.0, reach=400)
        m = agregar([dia1, dia2])
        assert m.impressoes == 1500
        assert m.cliques == 70
        assert m.gasto == 140.0
        assert m.alcance == 1200
        assert m.frequencia == 1500 / 1200

    def test_funil_agregado_via_actions_nunca_vira_receita(self):
        insight = _insight(
            spend=100.0,
            actions=[
                {"action_type": "view_content", "value": "50"},
                {"action_type": "add_to_cart", "value": "10"},
                {"action_type": "initiate_checkout", "value": "3"},
            ],
            action_values=[{"action_type": "initiate_checkout", "value": "500.0"}],
        )
        m = agregar([insight])
        assert m.view_content == 50
        assert m.add_to_cart == 10
        assert m.initiate_checkout == 3
        # InitiateCheckout nunca conta como conversao nem gera receita/ROAS:
        assert m.conversoes == 0
        assert m.receita == 0.0
        assert m.roas is None

    def test_conversoes_e_receita_via_actions(self):
        insight = _insight(
            spend=100.0,
            actions=[{"action_type": "purchase", "value": "4"}],
            action_values=[{"action_type": "purchase", "value": "350.0"}],
        )
        m = agregar([insight])
        assert m.conversoes == 4
        assert m.receita == 350.0
        assert m.cpa == 25.0
        assert m.roas == 3.5

    def test_variantes_redundantes_de_purchase_nao_sao_somadas_juntas(self):
        """
        Regressao: a Meta manda o MESMO evento de compra sob varios action_types
        (purchase, omni_purchase, offsite_conversion.fb_pixel_purchase,
        onsite_web_purchase, etc.) com o MESMO valor. Um filtro por substring
        contava cada variante como uma compra separada (bug real encontrado em
        producao: 2 compras reais viraram 16). So o action_type EXATO
        "purchase" deve contar.
        """
        insight = _insight(
            spend=100.0,
            actions=[
                {"action_type": "purchase", "value": "2"},
                {"action_type": "omni_purchase", "value": "2"},
                {"action_type": "offsite_conversion.fb_pixel_purchase", "value": "2"},
                {"action_type": "onsite_web_purchase", "value": "2"},
                {"action_type": "web_in_store_purchase", "value": "2"},
                {"action_type": "web_app_in_store_purchase", "value": "2"},
                {"action_type": "onsite_web_app_purchase", "value": "2"},
                {"action_type": "offsite_purchase_add_20_s_calls", "value": "2"},
            ],
            action_values=[
                {"action_type": "purchase", "value": "180.0"},
                {"action_type": "omni_purchase", "value": "180.0"},
                {"action_type": "offsite_conversion.fb_pixel_purchase", "value": "180.0"},
            ],
        )
        m = agregar([insight])
        assert m.conversoes == 2
        assert m.receita == 180.0

    def test_variantes_redundantes_de_funil_nao_sao_somadas_juntas(self):
        insight = _insight(
            spend=100.0,
            actions=[
                {"action_type": "view_content", "value": "795"},
                {"action_type": "omni_view_content", "value": "795"},
                {"action_type": "offsite_conversion.fb_pixel_view_content", "value": "795"},
                {"action_type": "add_to_cart", "value": "71"},
                {"action_type": "omni_add_to_cart", "value": "71"},
                {"action_type": "offsite_add_to_cart_add_20_s_calls", "value": "71"},
                {"action_type": "initiate_checkout", "value": "61"},
                {"action_type": "omni_initiated_checkout", "value": "61"},
            ],
        )
        m = agregar([insight])
        assert m.view_content == 795
        assert m.add_to_cart == 71
        assert m.initiate_checkout == 61

    def test_purchase_ausente_usa_omni_purchase_como_fallback(self):
        """Contas sem o action_type canonico 'purchase' ainda devem contar a compra via o proximo da lista de prioridade."""
        insight = _insight(
            spend=50.0,
            actions=[{"action_type": "omni_purchase", "value": "3"}],
            action_values=[{"action_type": "omni_purchase", "value": "90.0"}],
        )
        m = agregar([insight])
        assert m.conversoes == 3
        assert m.receita == 90.0

    def test_so_offsite_conversion_fb_pixel_purchase_usa_ultimo_fallback(self):
        insight = _insight(
            spend=50.0,
            actions=[{"action_type": "offsite_conversion.fb_pixel_purchase", "value": "1"}],
            action_values=[{"action_type": "offsite_conversion.fb_pixel_purchase", "value": "50.0"}],
        )
        m = agregar([insight])
        assert m.conversoes == 1
        assert m.receita == 50.0


class TestCampaignAnalyzer:
    def test_sem_kpis_alvo_classifica_neutra(self):
        insight = _insight(spend=100.0)
        resultado = CampaignAnalyzer([insight], kpis_alvo={}).analisar()
        assert len(resultado) == 1
        assert resultado[0].classificacao == Classificacao.NEUTRA
        assert "nenhum kpi-alvo" in resultado[0].motivos[0].lower()

    def test_sem_gasto_classifica_neutra(self):
        insight = _insight(spend=0.0)
        resultado = CampaignAnalyzer([insight], kpis_alvo={"cpa_maximo_aceitavel": 20}).analisar()
        assert resultado[0].classificacao == Classificacao.NEUTRA
        assert "sem gasto" in resultado[0].motivos[0].lower()

    def test_campanha_vencedora(self):
        insight = _insight(
            spend=100.0,
            actions=[{"action_type": "purchase", "value": "10"}],
            action_values=[{"action_type": "purchase", "value": "1000.0"}],
        )
        kpis = {"cpa_maximo_aceitavel": 20.0, "roas_minimo_aceitavel": 3.0}
        resultado = CampaignAnalyzer([insight], kpis_alvo=kpis).analisar()
        assert resultado[0].classificacao == Classificacao.VENCEDORA

    def test_campanha_perdedora(self):
        insight = _insight(
            spend=100.0,
            actions=[{"action_type": "purchase", "value": "5"}],
            action_values=[{"action_type": "purchase", "value": "10.0"}],
        )
        kpis = {"cpa_maximo_aceitavel": 5.0, "roas_minimo_aceitavel": 5.0}
        resultado = CampaignAnalyzer([insight], kpis_alvo=kpis).analisar()
        assert resultado[0].classificacao == Classificacao.PERDEDORA

    def test_campanha_com_poucas_compras_e_neutra_amostra_insuficiente(self):
        """1-2 compras nao bastam para classificar vencedora/perdedora — amostra insuficiente."""
        insight = _insight(
            spend=100.0,
            actions=[{"action_type": "purchase", "value": "1"}],
            action_values=[{"action_type": "purchase", "value": "10.0"}],
        )
        kpis = {"cpa_maximo_aceitavel": 5.0, "roas_minimo_aceitavel": 5.0}
        resultado = CampaignAnalyzer([insight], kpis_alvo=kpis).analisar()
        assert resultado[0].classificacao == Classificacao.NEUTRA
        assert "amostra insuficiente" in resultado[0].motivos[0].lower()

    def test_ranking_por_roas_ordena_decrescente(self):
        boa = _insight(
            campaign_id="c1", campaign_name="Boa", spend=100.0,
            actions=[{"action_type": "purchase", "value": "10"}],
            action_values=[{"action_type": "purchase", "value": "1000.0"}],
        )
        ruim = _insight(
            campaign_id="c2", campaign_name="Ruim", spend=100.0,
            actions=[{"action_type": "purchase", "value": "1"}],
            action_values=[{"action_type": "purchase", "value": "50.0"}],
        )
        analyzer = CampaignAnalyzer([boa, ruim], kpis_alvo={})
        ranking = analyzer.ranking_por_roas()
        assert [d.campanha_id for d in ranking] == ["c1", "c2"]


class TestAudienceAnalyzer:
    def test_melhores_publicos_enriquece_com_targeting(self):
        publico = Publico(id="as1-targeting", nome="Segmentacao do conjunto as1", faixa_etaria_min=18, faixa_etaria_max=35)
        conjunto = ConjuntoAnuncios(id="as1", nome="Conjunto 1", campanha_id="c1", publico=publico)
        insight = _insight(spend=100.0)
        resultado = AudienceAnalyzer([insight], conjuntos=[conjunto]).melhores_publicos()
        assert len(resultado) == 1
        assert resultado[0].publico.faixa_etaria_min == 18


class TestCreativeAnalyzer:
    def test_melhores_criativos_enriquece_com_criativo(self):
        criativo = Criativo(id="cr1", nome="Video A", tipo="video")
        anuncio = Anuncio(id="ad1", nome="Anuncio 1", conjunto_id="as1", criativo=criativo)
        insight = _insight(spend=100.0)
        resultado = CreativeAnalyzer([insight], anuncios=[anuncio]).melhores_criativos()
        assert resultado[0].criativo.nome == "Video A"

    def test_criativos_com_fadiga(self):
        insight = _insight(impressions=3000, reach=1000)  # frequencia = 3.0
        resultado = CreativeAnalyzer([insight]).criativos_com_fadiga(frequencia_maxima=2.0)
        assert len(resultado) == 1
