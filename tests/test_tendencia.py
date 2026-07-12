"""
Testes de comparacao de tendencia (melhorando/piorando entre periodos).

Dados sinteticos, sem rede. `comparar_tendencia` e uma funcao pura sobre
`Metricas` ja agregadas — a busca de dois periodos via Meta (metodo
`MotorAnalise.analisar_tendencia`) nao e testada aqui (precisa de rede).
"""

from __future__ import annotations

from jdn_ai_manager.analytics.metrics import Metricas
from jdn_ai_manager.analytics.tendencia import comparar_tendencia, melhorando, piorando


class TestCompararTendencia:
    def test_ctr_subindo_e_melhorando(self):
        atual = Metricas(impressoes=1000, cliques=50)  # ctr 5%
        anterior = Metricas(impressoes=1000, cliques=20)  # ctr 2%
        variacoes = comparar_tendencia(atual, anterior)
        ctr = next(v for v in variacoes if v.nome == "CTR")
        assert ctr.direcao == "melhorando"

    def test_cpm_subindo_e_piorando(self):
        atual = Metricas(impressoes=1000, gasto=50.0)  # cpm 50
        anterior = Metricas(impressoes=1000, gasto=20.0)  # cpm 20
        variacoes = comparar_tendencia(atual, anterior)
        cpm = next(v for v in variacoes if v.nome == "CPM")
        assert cpm.direcao == "piorando"

    def test_cpm_caindo_e_melhorando(self):
        atual = Metricas(impressoes=1000, gasto=10.0)
        anterior = Metricas(impressoes=1000, gasto=50.0)
        variacoes = comparar_tendencia(atual, anterior)
        cpm = next(v for v in variacoes if v.nome == "CPM")
        assert cpm.direcao == "melhorando"

    def test_variacao_pequena_e_estavel(self):
        atual = Metricas(impressoes=1000, gasto=51.0)  # cpm 51, variacao 2% vs 50
        anterior = Metricas(impressoes=1000, gasto=50.0)
        variacoes = comparar_tendencia(atual, anterior)
        cpm = next(v for v in variacoes if v.nome == "CPM")
        assert cpm.direcao == "estavel"

    def test_sem_dado_anterior_marca_sem_dado(self):
        atual = Metricas(gasto=100.0, add_to_cart=10)
        anterior = Metricas(gasto=100.0, add_to_cart=0)  # custo_por_add_to_cart anterior = None
        variacoes = comparar_tendencia(atual, anterior)
        custo_cart = next(v for v in variacoes if v.nome == "Custo por AddToCart")
        assert custo_cart.direcao == "sem_dado"

    def test_helpers_melhorando_piorando_filtram_corretamente(self):
        atual = Metricas(impressoes=1000, cliques=50, gasto=10.0)  # ctr melhora, cpm melhora
        anterior = Metricas(impressoes=1000, cliques=10, gasto=50.0)
        variacoes = comparar_tendencia(atual, anterior)
        assert len(melhorando(variacoes)) >= 1
        assert len(piorando(variacoes)) == 0
