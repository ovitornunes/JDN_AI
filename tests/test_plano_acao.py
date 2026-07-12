"""
Testes do Centro de Decisoes / Plano de Acao (extensao da Etapa 7).

Dados sinteticos, sem rede. Cobre: calculo de chance de meta e status geral,
roteamento de campanhas/criativos/publicos, alertas (pixel/purchase/
frequencia/CPM/CPA/CTR), previsao em multiplos horizontes, e o renderizador
de texto (formato exato pedido, incluindo os emojis).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from jdn_ai_manager.analytics.campaign_analyzer import Classificacao, DesempenhoCampanha
from jdn_ai_manager.analytics.audience_analyzer import DesempenhoPublico
from jdn_ai_manager.analytics.creative_analyzer import DesempenhoCriativo
from jdn_ai_manager.analytics.engine import RelatorioAnalise
from jdn_ai_manager.analytics.metrics import Metricas
from jdn_ai_manager.config.settings import EventoConfig
from jdn_ai_manager.core.models import Criativo, Publico, Venda
from jdn_ai_manager.integrations.meta_ads.pixels import PixelInfo
from jdn_ai_manager.prediction.goal_predictor import CenariosPrevisao, PrevisaoCenario
from jdn_ai_manager.recommendations.director import DiretorMarketingIA
from jdn_ai_manager.recommendations.plano_acao import (
    _calcular_chance_meta,
    _calcular_status_geral,
    gerar_alertas,
    montar_plano_de_acao,
    renderizar_plano_texto,
)
from jdn_ai_manager.sales.sales_tracker import SalesTracker

EVENTO = EventoConfig({
    "evento": {"nome": "Juntou Deu Nisso", "data_evento": "2026-08-01"},
    "meta_vendas": {"meta_ingressos": 100, "data_limite_meta": "2026-07-30", "preco_medio_ingresso": 50.0},
    "kpis_alvo": {"cpa_maximo_aceitavel": 20.0, "roas_minimo_aceitavel": 3.0, "frequencia_maxima_aceitavel": 3.0},
})


def _cenario(nome, ritmo, projecao, atinge) -> PrevisaoCenario:
    return PrevisaoCenario(nome=nome, ritmo_diario=ritmo, projecao_ingressos_na_data_limite=projecao, atingira_meta=atinge, dias_para_atingir_meta=None, data_projetada_meta=None)


def _cenarios(pessimista, realista, otimista, meta=100) -> CenariosPrevisao:
    return CenariosPrevisao(
        ingressos_vendidos=50, meta_ingressos=meta, dias_restantes=10,
        data_referencia=date(2026, 7, 11), data_limite=date(2026, 7, 21),
        pessimista=_cenario("pessimista", 2.0, 70, pessimista),
        realista=_cenario("realista", 4.0, 90, realista),
        otimista=_cenario("otimista", 6.0, 110, otimista),
    )


def _relatorio_vazio() -> RelatorioAnalise:
    return RelatorioAnalise(periodo="last_30d", resumo_geral=Metricas())


class TestChanceMeta:
    def test_pessimista_atinge_90(self):
        assert _calcular_chance_meta(_cenarios(True, True, True)) == 90

    def test_apenas_realista_atinge_65(self):
        assert _calcular_chance_meta(_cenarios(False, True, True)) == 65

    def test_apenas_otimista_atinge_30(self):
        assert _calcular_chance_meta(_cenarios(False, False, True)) == 30

    def test_nenhum_atinge_mas_otimista_perto_15(self):
        c = _cenarios(False, False, False, meta=100)
        c.otimista.projecao_ingressos_na_data_limite = 85  # 85% da meta
        assert _calcular_chance_meta(c) == 15

    def test_nenhum_atinge_e_longe_5(self):
        c = _cenarios(False, False, False, meta=100)
        c.otimista.projecao_ingressos_na_data_limite = 20
        assert _calcular_chance_meta(c) == 5

    def test_sem_cenarios_retorna_none(self):
        assert _calcular_chance_meta(None) is None

    def test_nunca_retorna_0_ou_100(self):
        for pessimista in (True, False):
            for realista in (True, False):
                for otimista in (True, False):
                    pct = _calcular_chance_meta(_cenarios(pessimista, realista, otimista))
                    assert 0 < pct < 100


class TestStatusGeral:
    def test_sem_cenarios_status_atencao(self):
        diretor = DiretorMarketingIA(None, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        assert _calcular_status_geral(None, None, relatorio_diario) == "Atencao"

    def test_alta_chance_sem_riscos_excelente(self):
        # Config completa (kpis + orcamento) para isolar o cenario "sem nenhum risco pendente".
        evento_completo = EventoConfig({
            **EVENTO.raw,
            "orcamento": {"orcamento_diario_medio": 100.0},
        })
        analise = _relatorio_vazio()
        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), evento_completo, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        assert _calcular_status_geral(90, analise, relatorio_diario) == "Excelente"

    def test_baixa_chance_critico(self):
        analise = _relatorio_vazio()
        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        assert _calcular_status_geral(5, analise, relatorio_diario) == "Critico"


class TestMontarPlanoDeAcao:
    def test_roteamento_campanhas_aumentar_diminuir_desligar(self):
        analise = _relatorio_vazio()
        vencedora1 = DesempenhoCampanha("c1", "Vencedora Top", Metricas(gasto=100, conversoes=10, receita=1000), Classificacao.VENCEDORA, ["ok"])
        vencedora2 = DesempenhoCampanha("c2", "Vencedora 2", Metricas(gasto=50, conversoes=3, receita=200), Classificacao.VENCEDORA, ["ok"])
        critica = DesempenhoCampanha("c3", "Perdedora Critica", Metricas(gasto=50, conversoes=0), Classificacao.PERDEDORA, ["ruim"])
        moderada = DesempenhoCampanha("c4", "Perdedora Moderada", Metricas(gasto=50, conversoes=2, receita=10), Classificacao.PERDEDORA, ["ruim"])
        analise.campanhas = [vencedora1, vencedora2, critica, moderada]
        analise.campanhas_vencedoras = [vencedora1, vencedora2]
        analise.campanhas_perdedoras = [critica, moderada]

        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        plano = montar_plano_de_acao(relatorio_diario, analise, None, SalesTracker([]), EVENTO, date(2026, 7, 11))

        assert any("Vencedora 2" in c for c in plano.campanhas_aumentar)
        assert not any("Vencedora Top" in c for c in plano.campanhas_aumentar)  # melhor fica de fora (vai para escalar)
        assert "Perdedora Critica" in plano.campanhas_desligar
        assert "Perdedora Moderada" in plano.campanhas_diminuir

    def test_previsoes_sem_vendas_retorna_none_nos_horizontes(self):
        diretor = DiretorMarketingIA(None, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        plano = montar_plano_de_acao(relatorio_diario, None, None, SalesTracker([]), EVENTO, date(2026, 7, 11))

        assert plano.previsao_hoje == 0
        assert plano.previsao_7dias is None
        assert plano.previsao_data_evento is None

    def test_previsoes_com_vendas_calcula_horizontes(self):
        vendas = [Venda(id=str(i), data_hora=f"2026-07-{i:02d}T10:00:00", quantidade_ingressos=2, valor_total=100.0) for i in range(1, 11)]
        tracker = SalesTracker(vendas)
        diretor = DiretorMarketingIA(None, None, tracker, EVENTO, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        plano = montar_plano_de_acao(relatorio_diario, None, None, tracker, EVENTO, date(2026, 7, 11))

        assert plano.previsao_hoje == 20
        assert plano.previsao_7dias is not None and plano.previsao_7dias >= plano.previsao_hoje
        assert plano.previsao_data_evento is not None

    def test_sobreposicao_publicos_detectada(self):
        analise = _relatorio_vazio()
        p1 = Publico(id="p1", nome="Pub 1", faixa_etaria_min=18, faixa_etaria_max=35, interesses=["shows", "musica"])
        p2 = Publico(id="p2", nome="Pub 2", faixa_etaria_min=18, faixa_etaria_max=35, interesses=["musica", "festas"])
        analise.melhores_publicos = [
            DesempenhoPublico("as1", "Conjunto A", Metricas(gasto=100, conversoes=5, receita=500), p1),
            DesempenhoPublico("as2", "Conjunto B", Metricas(gasto=80, conversoes=3, receita=300), p2),
        ]
        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        plano = montar_plano_de_acao(relatorio_diario, analise, None, SalesTracker([]), EVENTO, date(2026, 7, 11))

        assert len(plano.publicos_sobreposicao) == 1
        assert "Conjunto A" in plano.publicos_sobreposicao[0]

    def test_publico_com_roas_negativo_nao_aparece_para_escalar(self):
        """ROAS < 1.0 (prejuizo) nunca deve ser sugerido para escalar, mesmo com conversoes > 0."""
        analise = _relatorio_vazio()
        analise.melhores_publicos = [
            DesempenhoPublico("as1", "Conjunto Prejuizo", Metricas(gasto=468.98, conversoes=8, receita=360.01)),  # roas ~0.77
            DesempenhoPublico("as2", "Conjunto Lucro", Metricas(gasto=100.0, conversoes=5, receita=500.0)),  # roas 5.0
        ]
        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        plano = montar_plano_de_acao(relatorio_diario, analise, None, SalesTracker([]), EVENTO, date(2026, 7, 11))

        assert not any("Conjunto Prejuizo" in p for p in plano.publicos_escalar)
        assert any("Conjunto Lucro" in p for p in plano.publicos_escalar)

    def test_publico_com_amostra_insuficiente_nao_aparece_para_escalar(self):
        """
        Regressao: `_publicos_escalar` exigia so `conversoes > 0` (1 venda bastava),
        diferente do resto do sistema (`MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL = 3`)
        — podia recomendar "escalar" um publico que o Head de Growth (vereditos.py)
        classificaria como amostra insuficiente, uma contradicao entre secoes do
        mesmo relatorio.
        """
        analise = _relatorio_vazio()
        analise.melhores_publicos = [
            DesempenhoPublico("as1", "Conjunto Amostra Pequena", Metricas(gasto=50.0, conversoes=1, receita=500.0)),  # roas 10.0, so 1 venda
            DesempenhoPublico("as2", "Conjunto Confiavel", Metricas(gasto=100.0, conversoes=5, receita=500.0)),  # roas 5.0, amostra suficiente
        ]
        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        plano = montar_plano_de_acao(relatorio_diario, analise, None, SalesTracker([]), EVENTO, date(2026, 7, 11))

        assert not any("Conjunto Amostra Pequena" in p for p in plano.publicos_escalar)
        assert any("Conjunto Confiavel" in p for p in plano.publicos_escalar)

    def test_criativos_saturados_geram_recomendacao_de_criar_novos(self):
        analise = _relatorio_vazio()
        criativo = Criativo(id="cr1", nome="Video Cansado", tipo="video")
        analise.criativos_com_fadiga = [DesempenhoCriativo("ad1", "Anuncio 1", Metricas(gasto=100, impressoes=3000, alcance=1000, frequencia=3.5), criativo)]
        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        plano = montar_plano_de_acao(relatorio_diario, analise, None, SalesTracker([]), EVENTO, date(2026, 7, 11))

        assert "Video Cansado" in plano.criativos_saturados
        assert plano.criativos_criar_novos


class TestAlertas:
    def _agora(self):
        return datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)

    def test_pixel_sem_disparo_recente_gera_alerta(self):
        pixels = [PixelInfo(id="px1", nome="Pixel X", ultimo_disparo_em=datetime(2026, 7, 5, tzinfo=timezone.utc))]
        alertas = gerar_alertas(None, {}, pixels, self._agora())
        assert "dia" in alertas["pixel"]

    def test_pixel_com_disparo_recente_ok(self):
        pixels = [PixelInfo(id="px1", nome="Pixel X", ultimo_disparo_em=datetime(2026, 7, 11, 10, 0, tzinfo=timezone.utc))]
        alertas = gerar_alertas(None, {}, pixels, self._agora())
        assert alertas["pixel"].startswith("OK")

    def test_purchase_zero_com_gasto_gera_alerta(self):
        analise = _relatorio_vazio()
        analise.resumo_geral = Metricas(gasto=100.0, conversoes=0)
        alertas = gerar_alertas(analise, {}, None, self._agora())
        assert "0 conversoes" in alertas["purchase"]

    def test_cpa_alto_sem_kpi_configurado_avisa_ausencia(self):
        analise = _relatorio_vazio()
        analise.campanhas = [DesempenhoCampanha("c1", "C1", Metricas(gasto=100, conversoes=1), Classificacao.NEUTRA)]
        alertas = gerar_alertas(analise, {}, None, self._agora())
        assert "nao configurado" in alertas["cpa_alto"]

    def test_cpa_alto_com_kpi_detecta_campanha_acima(self):
        analise = _relatorio_vazio()
        analise.campanhas = [DesempenhoCampanha("c1", "C1", Metricas(gasto=100, conversoes=1), Classificacao.NEUTRA)]  # cpa=100
        alertas = gerar_alertas(analise, {"cpa_maximo_aceitavel": 20.0}, None, self._agora())
        assert "1 campanha" in alertas["cpa_alto"]


class TestRenderizarPlanoTexto:
    def test_contem_cabecalho_e_secoes(self):
        diretor = DiretorMarketingIA(None, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        plano = montar_plano_de_acao(relatorio_diario, None, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        texto = renderizar_plano_texto(plano)

        assert "GESTOR IA - PLANO DE ACAO" in texto
        assert "Status Geral do Evento" in texto
        assert "Chance de bater a meta" in texto
        assert "PRIORIDADE 1" in texto
        assert "Campanhas que devem" in texto
        assert "Criativos" in texto
        assert "Publicos" in texto
        assert "Alertas" in texto
        assert "Previsao" in texto
        assert "Resumo Executivo" in texto

    def test_contem_emojis_das_campanhas(self):
        diretor = DiretorMarketingIA(None, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        relatorio_diario = diretor.gerar_relatorio_diario()
        plano = montar_plano_de_acao(relatorio_diario, None, None, SalesTracker([]), EVENTO, date(2026, 7, 11))
        texto = renderizar_plano_texto(plano)

        codepoints = {hex(ord(c)) for c in texto}
        assert "0x2b06" in codepoints  # up arrow
        assert "0x2b07" in codepoints  # down arrow
        assert "0x274c" in codepoints  # cross mark
        assert "0x1f195" in codepoints  # NEW
