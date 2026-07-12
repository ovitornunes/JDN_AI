"""
Testes de vendas automaticas via Meta Purchase (Etapa 7.8).

Dados sinteticos, sem rede. Cobre: disponibilidade quando ha Purchase no
periodo, indisponibilidade com a mensagem exata pedida (com e sem ultimo
Purchase conhecido), e que o sistema nunca reaproveita um numero antigo
como se estivesse atualizado.
"""

from __future__ import annotations

from datetime import datetime

from jdn_ai_manager.analytics.metrics import Metricas
from jdn_ai_manager.analytics.vendas_meta import montar_vendas_automaticas

AGORA = datetime(2026, 7, 12, 10, 0, 0)


class TestMontarVendasAutomaticas:
    def test_sem_historico_indisponivel(self):
        v = montar_vendas_automaticas([], [], AGORA)
        assert v.disponivel is False
        assert "Meta Ads nao conectada" in v.mensagem_indisponivel
        assert v.ultima_atualizacao == AGORA

    def test_com_purchase_no_periodo_disponivel(self):
        historico = [
            ("Hoje", Metricas(gasto=100, conversoes=2, receita=180.0)),
            ("Ontem", Metricas(gasto=80, conversoes=0)),
            ("7 dias", Metricas(gasto=500, conversoes=5, receita=450.0)),
            ("30 dias", Metricas(gasto=700, conversoes=8, receita=720.0)),
        ]
        v = montar_vendas_automaticas(historico, [], AGORA)
        assert v.disponivel is True
        assert v.vendas_hoje == 2
        assert v.vendas_ontem == 0
        assert v.vendas_7_dias == 5
        assert v.vendas_periodo_disponivel == 8
        assert v.receita_periodo_disponivel == 720.0
        assert v.roas is not None
        assert v.mensagem_indisponivel is None

    def test_sem_purchase_algum_mensagem_generica(self):
        historico = [("Hoje", Metricas(gasto=100, conversoes=0)), ("30 dias", Metricas(gasto=700, conversoes=0))]
        v = montar_vendas_automaticas(historico, [], AGORA)
        assert v.disponivel is False
        assert "nenhum Purchase confirmado" in v.mensagem_indisponivel

    def test_sem_purchase_recente_mas_com_historico_mostra_data_do_ultimo(self):
        historico = [("Hoje", Metricas(gasto=100, conversoes=0)), ("30 dias", Metricas(gasto=700, conversoes=0))]
        metricas_diarias = [
            ("2026-07-01", Metricas(gasto=50, conversoes=3)),
            ("2026-07-05", Metricas(gasto=50, conversoes=1)),
            ("2026-07-10", Metricas(gasto=50, conversoes=0)),
        ]
        v = montar_vendas_automaticas(historico, metricas_diarias, AGORA)
        assert v.disponivel is False
        assert "05/07/2026" in v.mensagem_indisponivel

    def test_nunca_mantem_valor_antigo_quando_indisponivel(self):
        """Quando indisponivel, todos os campos numericos ficam None — nunca herdam um numero de uma chamada anterior."""
        v = montar_vendas_automaticas([], [], AGORA)
        assert v.vendas_hoje is None
        assert v.vendas_periodo_disponivel is None
        assert v.roas is None
        assert v.cpa is None

    def test_cpa_e_roas_vem_do_periodo_disponivel(self):
        historico = [("30 dias", Metricas(gasto=200.0, conversoes=4, receita=400.0))]
        v = montar_vendas_automaticas(historico, [], AGORA)
        assert v.cpa == 50.0
        assert v.roas == 2.0
