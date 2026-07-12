"""
Testes do Diretor de Marketing IA (Etapa 7).

Todos os dados sao sinteticos — nenhum teste depende de rede. O foco e
garantir duas coisas centrais:
1. Toda `Decisao` sempre tem as sete secoes preenchidas (nunca so numeros).
2. As regras de roteamento (aumentar/diminuir/desligar/escalar, riscos,
   cenarios de meta) classificam corretamente para diferentes situacoes.
"""

from __future__ import annotations

from datetime import date

import pytest

from jdn_ai_manager.analytics.campaign_analyzer import Classificacao, DesempenhoCampanha
from jdn_ai_manager.analytics.audience_analyzer import DesempenhoPublico
from jdn_ai_manager.analytics.creative_analyzer import DesempenhoCriativo
from jdn_ai_manager.analytics.engine import RelatorioAnalise
from jdn_ai_manager.analytics.metrics import Metricas
from jdn_ai_manager.config.settings import EventoConfig
from jdn_ai_manager.core.models import Criativo, Publico
from jdn_ai_manager.prediction.goal_predictor import CenariosPrevisao, PrevisaoCenario
from jdn_ai_manager.recommendations.director import DiretorMarketingIA
from jdn_ai_manager.recommendations.models import Confianca, Prioridade
from jdn_ai_manager.sales.sales_tracker import SalesTracker

EVENTO_VAZIO = EventoConfig({})
EVENTO_COM_KPIS = EventoConfig({
    "kpis_alvo": {"cpa_maximo_aceitavel": 20.0, "roas_minimo_aceitavel": 3.0, "frequencia_maxima_aceitavel": 3.0},
    "orcamento": {"orcamento_diario_medio": 100.0},
    "meta_vendas": {"preco_medio_ingresso": 50.0},
})


def _campanha(nome: str, classificacao: Classificacao, gasto=100.0, conversoes=0, receita=0.0, motivos=None) -> DesempenhoCampanha:
    return DesempenhoCampanha(
        campanha_id=nome, nome=nome,
        metricas=Metricas(impressoes=1000, cliques=50, gasto=gasto, conversoes=conversoes, receita=receita),
        classificacao=classificacao,
        motivos=motivos or ["motivo generico"],
    )


def _cenario(nome: str, ritmo: float, projecao: float, atinge: bool) -> PrevisaoCenario:
    return PrevisaoCenario(
        nome=nome, ritmo_diario=ritmo, projecao_ingressos_na_data_limite=projecao,
        atingira_meta=atinge, dias_para_atingir_meta=None, data_projetada_meta=None,
    )


def _relatorio_vazio() -> RelatorioAnalise:
    return RelatorioAnalise(periodo="last_30d", resumo_geral=Metricas())


class TestSemDados:
    def test_todas_decisoes_tem_sete_secoes_preenchidas_sem_nenhum_dado(self):
        diretor = DiretorMarketingIA(
            relatorio_analise=None, cenarios_previsao=None,
            sales_tracker=SalesTracker([]), evento_config=EVENTO_VAZIO, data_referencia=date(2026, 7, 11),
        )
        relatorio = diretor.gerar_relatorio_diario()

        assert len(relatorio.decisoes) == 13
        for d in relatorio.decisoes:
            assert d.diagnostico.strip()
            assert d.evidencias and all(e.strip() for e in d.evidencias)
            assert d.hipoteses and all(h.strip() for h in d.hipoteses)
            assert d.plano_de_acao and all(p.strip() for p in d.plano_de_acao)
            assert isinstance(d.prioridade, Prioridade)
            assert d.impacto_esperado.strip()
            assert isinstance(d.confianca, Confianca)
        assert relatorio.resumo_executivo


class TestRoteamentoDeCampanhas:
    def test_vencedora_unica_vira_candidata_a_escalar(self):
        analise = _relatorio_vazio()
        vencedora = _campanha("Campanha A", Classificacao.VENCEDORA, gasto=100.0, conversoes=10, receita=1000.0)
        analise.campanhas = [vencedora]
        analise.campanhas_vencedoras = [vencedora]

        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO_COM_KPIS, date(2026, 7, 11))
        relatorio = diretor.gerar_relatorio_diario()

        aumentar = next(d for d in relatorio.decisoes if d.tema == "Campanhas para aumentar orcamento")
        escalar = next(d for d in relatorio.decisoes if d.tema == "Campanhas para escalar")

        assert "ESCALAR" in aumentar.diagnostico
        assert "Campanha A" in escalar.diagnostico

    def test_perdedora_critica_vai_para_desligar_nao_diminuir(self):
        analise = _relatorio_vazio()
        critica = _campanha("Campanha Ruim", Classificacao.PERDEDORA, gasto=50.0, conversoes=0)
        analise.campanhas = [critica]
        analise.campanhas_perdedoras = [critica]

        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO_COM_KPIS, date(2026, 7, 11))
        relatorio = diretor.gerar_relatorio_diario()

        desligar = next(d for d in relatorio.decisoes if d.tema == "Campanhas candidatas a pausa")
        diminuir = next(d for d in relatorio.decisoes if d.tema == "Campanhas para reduzir orcamento")

        assert "Campanha Ruim" in " ".join(desligar.evidencias)
        assert "Campanha Ruim" not in " ".join(diminuir.evidencias)

    def test_perdedora_moderada_vai_para_diminuir_nao_desligar(self):
        analise = _relatorio_vazio()
        # CPA acima do maximo (20) mas nao 2x — severidade moderada; tem conversao (nao "critica" por zero conversoes)
        moderada = _campanha("Campanha Fraca", Classificacao.PERDEDORA, gasto=50.0, conversoes=2, receita=10.0)
        analise.campanhas = [moderada]
        analise.campanhas_perdedoras = [moderada]

        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO_COM_KPIS, date(2026, 7, 11))
        relatorio = diretor.gerar_relatorio_diario()

        desligar = next(d for d in relatorio.decisoes if d.tema == "Campanhas candidatas a pausa")
        diminuir = next(d for d in relatorio.decisoes if d.tema == "Campanhas para reduzir orcamento")

        assert "Campanha Fraca" in " ".join(diminuir.evidencias)
        assert "Campanha Fraca" not in " ".join(desligar.evidencias)


class TestPrevisaoDeMeta:
    def _cenarios(self, pessimista_atinge, otimista_atinge) -> CenariosPrevisao:
        return CenariosPrevisao(
            ingressos_vendidos=50, meta_ingressos=100, dias_restantes=10,
            data_referencia=date(2026, 7, 11), data_limite=date(2026, 7, 21),
            pessimista=_cenario("pessimista", 2.0, 70, pessimista_atinge),
            realista=_cenario("realista", 4.0, 90, False),
            otimista=_cenario("otimista", 6.0, 110, otimista_atinge),
        )

    def test_pessimista_atinge_meta_prioridade_baixa(self):
        diretor = DiretorMarketingIA(None, self._cenarios(True, True), SalesTracker([]), EVENTO_VAZIO, date(2026, 7, 11))
        decisao = next(d for d in diretor.gerar_relatorio_diario().decisoes if d.tema == "Atingimento da meta")
        assert decisao.prioridade == Prioridade.BAIXA

    def test_nenhum_cenario_atinge_meta_prioridade_alta(self):
        diretor = DiretorMarketingIA(None, self._cenarios(False, False), SalesTracker([]), EVENTO_VAZIO, date(2026, 7, 11))
        decisao = next(d for d in diretor.gerar_relatorio_diario().decisoes if d.tema == "Atingimento da meta")
        assert decisao.prioridade == Prioridade.ALTA

    def test_apenas_otimista_atinge_prioridade_alta(self):
        diretor = DiretorMarketingIA(None, self._cenarios(False, True), SalesTracker([]), EVENTO_VAZIO, date(2026, 7, 11))
        decisao = next(d for d in diretor.gerar_relatorio_diario().decisoes if d.tema == "Atingimento da meta")
        assert decisao.prioridade == Prioridade.ALTA


class TestRiscos:
    def test_gasto_sem_conversao_gera_risco(self):
        analise = _relatorio_vazio()
        analise.resumo_geral = Metricas(gasto=200.0, conversoes=0)

        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO_COM_KPIS, date(2026, 7, 11))
        risco = next(d for d in diretor.gerar_relatorio_diario().decisoes if d.tema == "Riscos identificados")

        assert any("conversao" in e.lower() for e in risco.evidencias)
        assert risco.prioridade == Prioridade.ALTA

    def test_sem_kpis_configurados_gera_risco(self):
        diretor = DiretorMarketingIA(_relatorio_vazio(), None, SalesTracker([]), EVENTO_VAZIO, date(2026, 7, 11))
        risco = next(d for d in diretor.gerar_relatorio_diario().decisoes if d.tema == "Riscos identificados")
        assert any("kpis_alvo" in e for e in risco.evidencias)

    def test_sem_riscos_retorna_decisao_baixa_prioridade(self):
        analise = _relatorio_vazio()
        analise.resumo_geral = Metricas(gasto=100.0, conversoes=5, receita=500.0)
        diretor = DiretorMarketingIA(
            analise, None, SalesTracker([]), EVENTO_COM_KPIS, date(2026, 7, 11),
        )
        risco = next(d for d in diretor.gerar_relatorio_diario().decisoes if d.tema == "Riscos identificados")
        assert risco.prioridade == Prioridade.BAIXA


class TestPublicoECriativo:
    def test_publico_criar_usa_melhor_publico_com_detalhes(self):
        analise = _relatorio_vazio()
        publico = Publico(id="p1", nome="Publico 1", faixa_etaria_min=18, faixa_etaria_max=35, interesses=["shows"])
        analise.melhores_publicos = [
            DesempenhoPublico(adset_id="as1", nome_conjunto="Conjunto A", metricas=Metricas(gasto=100.0, conversoes=5, receita=500.0), publico=publico)
        ]

        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO_COM_KPIS, date(2026, 7, 11))
        decisao = next(d for d in diretor.gerar_relatorio_diario().decisoes if d.tema == "Novo publico sugerido")

        assert "Conjunto A" in decisao.diagnostico
        assert any("interesses" in e for e in decisao.evidencias)

    def test_criativo_repetir_usa_melhores_criativos(self):
        analise = _relatorio_vazio()
        criativo = Criativo(id="c1", nome="Video Top", tipo="video")
        analise.melhores_criativos = [
            DesempenhoCriativo(ad_id="ad1", nome_anuncio="Anuncio 1", metricas=Metricas(gasto=100.0, conversoes=10, receita=1000.0), criativo=criativo)
        ]

        diretor = DiretorMarketingIA(analise, None, SalesTracker([]), EVENTO_COM_KPIS, date(2026, 7, 11))
        decisao = next(d for d in diretor.gerar_relatorio_diario().decisoes if d.tema == "Criativos para repetir/escalar")

        assert any("Video Top" in e for e in decisao.evidencias)
