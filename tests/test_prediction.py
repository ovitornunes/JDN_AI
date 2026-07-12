"""
Testes do motor de previsao (Etapa 6).

Todos os dados sao sinteticos — nenhum teste depende de rede.
"""

from __future__ import annotations

from datetime import date

import pytest

from jdn_ai_manager.core.models import Venda
from jdn_ai_manager.integrations.meta_ads.insights import InsightRecord
from jdn_ai_manager.prediction.correlacao import correlacao_pearson, correlacionar_gasto_vendas
from jdn_ai_manager.prediction.goal_predictor import GoalPredictor
from jdn_ai_manager.prediction.lotes import analisar_lotes
from jdn_ai_manager.sales.sales_tracker import SalesTracker


def _venda(dia: str, qtd: int, lote: str | None = None) -> Venda:
    return Venda(id=f"{dia}-{qtd}-{lote}", data_hora=f"{dia}T12:00:00", quantidade_ingressos=qtd, valor_total=qtd * 50.0, lote=lote)


class TestGoalPredictorCenarios:
    def test_vendas_constantes_todos_ritmos_iguais(self):
        # 1 ingresso/dia por 10 dias -> ritmo historico e recente identicos
        vendas = [_venda(f"2026-06-{d:02d}", 1) for d in range(1, 11)]
        tracker = SalesTracker(vendas)
        predictor = GoalPredictor(tracker, meta_ingressos=100, janela_recente_dias=7)

        cenarios = predictor.prever_cenarios(data_limite=date(2026, 7, 10), data_referencia=date(2026, 6, 10))

        assert cenarios.pessimista.ritmo_diario == pytest.approx(cenarios.otimista.ritmo_diario)
        assert cenarios.ingressos_vendidos == 10

    def test_vendas_acelerando_otimista_maior_que_pessimista(self):
        # ritmo baixo no inicio, alto nos ultimos 7 dias -> recente > historico
        vendas = [_venda(f"2026-06-{d:02d}", 1) for d in range(1, 21)]  # 20 dias, 1/dia
        vendas += [_venda(f"2026-06-2{d}", 10) for d in range(1, 10)]  # dias 21-29, 10/dia
        tracker = SalesTracker(vendas)
        predictor = GoalPredictor(tracker, meta_ingressos=1000, janela_recente_dias=7)

        cenarios = predictor.prever_cenarios(data_limite=date(2026, 7, 30), data_referencia=date(2026, 6, 29))

        assert cenarios.otimista.ritmo_diario > cenarios.pessimista.ritmo_diario
        assert cenarios.otimista.projecao_ingressos_na_data_limite > cenarios.pessimista.projecao_ingressos_na_data_limite

    def test_meta_ja_atingida_dias_para_meta_zero(self):
        vendas = [_venda("2026-06-01", 100)]
        tracker = SalesTracker(vendas)
        predictor = GoalPredictor(tracker, meta_ingressos=50)

        cenarios = predictor.prever_cenarios(data_limite=date(2026, 7, 1), data_referencia=date(2026, 6, 2))

        assert cenarios.realista.dias_para_atingir_meta == 0
        assert cenarios.realista.atingira_meta is True

    def test_sem_vendas_projecao_zero(self):
        tracker = SalesTracker([])
        predictor = GoalPredictor(tracker, meta_ingressos=100)

        cenarios = predictor.prever_cenarios(data_limite=date(2026, 7, 1), data_referencia=date(2026, 6, 1))

        assert cenarios.pessimista.ritmo_diario == 0.0
        assert cenarios.pessimista.dias_para_atingir_meta is None
        assert cenarios.pessimista.atingira_meta is False


class TestAnalisarLotes:
    def test_calcula_percentual_e_ativo(self):
        vendas = [_venda("2026-06-01", 30, lote="1 Lote"), _venda("2026-06-02", 20, lote="2 Lote")]
        tracker = SalesTracker(vendas)
        lotes_config = [
            {"nome": "1 Lote", "preco": 50.0, "quantidade_disponivel": 100, "data_inicio": "2026-05-01", "data_fim": "2026-06-15"},
            {"nome": "2 Lote", "preco": 70.0, "quantidade_disponivel": 100, "data_inicio": "2026-06-16", "data_fim": "2026-07-01"},
        ]

        resultado = analisar_lotes(lotes_config, tracker, data_referencia=date(2026, 6, 5))

        lote1 = next(l for l in resultado if l.nome == "1 Lote")
        lote2 = next(l for l in resultado if l.nome == "2 Lote")
        assert lote1.vendidos == 30
        assert lote1.percentual_esgotado == 30.0
        assert lote1.esta_ativo is True
        assert lote1.dias_restantes_do_lote == 10
        assert lote2.esta_ativo is False  # data_referencia antes do data_inicio do lote 2

    def test_lote_sem_datas_configuradas_fica_inativo(self):
        tracker = SalesTracker([])
        lotes_config = [{"nome": "1 Lote", "preco": 50.0, "quantidade_disponivel": 100, "data_inicio": "AAAA-MM-DD", "data_fim": "AAAA-MM-DD"}]

        resultado = analisar_lotes(lotes_config, tracker, data_referencia=date(2026, 6, 5))

        assert resultado[0].esta_ativo is False
        assert resultado[0].dias_restantes_do_lote is None


class TestCorrelacao:
    def test_correlacao_perfeita_positiva(self):
        assert correlacao_pearson([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)

    def test_correlacao_perfeita_negativa(self):
        assert correlacao_pearson([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)

    def test_correlacao_poucos_pontos_retorna_none(self):
        assert correlacao_pearson([1, 2], [1, 2]) is None

    def test_correlacao_variancia_zero_retorna_none(self):
        assert correlacao_pearson([1, 1, 1], [1, 2, 3]) is None

    def test_correlacionar_gasto_vendas_junta_por_data(self):
        insights = [
            InsightRecord(date_start="2026-06-01", spend=100.0),
            InsightRecord(date_start="2026-06-02", spend=200.0),
            InsightRecord(date_start="2026-06-03", spend=300.0),
        ]
        vendas = [_venda("2026-06-01", 1), _venda("2026-06-02", 2), _venda("2026-06-03", 3)]
        tracker = SalesTracker(vendas)

        resultado = correlacionar_gasto_vendas(insights, tracker)

        assert resultado["dias_com_dados_em_comum"] == 3
        assert resultado["correlacao"] == pytest.approx(1.0)

    def test_correlacionar_gasto_vendas_dados_insuficientes(self):
        insights = [InsightRecord(date_start="2026-06-01", spend=100.0)]
        tracker = SalesTracker([_venda("2026-06-01", 1)])

        resultado = correlacionar_gasto_vendas(insights, tracker)

        assert resultado["correlacao"] is None
        assert resultado["dias_com_dados_em_comum"] == 1
