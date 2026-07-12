"""Testes do agrupamento generico por breakdown. Dados sinteticos, sem rede."""

from __future__ import annotations

from jdn_ai_manager.analytics.breakdown import agrupar_por_campo, melhores_por_campo, piores_por_campo
from jdn_ai_manager.integrations.meta_ads.insights import InsightRecord


def _insight(age, spend, clicks, impressions) -> InsightRecord:
    return InsightRecord(age=age, spend=spend, clicks=clicks, impressions=impressions)


class TestAgruparPorCampo:
    def test_agrupa_por_idade(self):
        insights = [_insight("18-24", 10.0, 5, 100), _insight("18-24", 5.0, 2, 50), _insight("25-34", 20.0, 10, 200)]
        grupos = agrupar_por_campo(insights, "age")
        por_chave = {g.chave: g for g in grupos}
        assert por_chave["18-24"].metricas.gasto == 15.0
        assert por_chave["25-34"].metricas.gasto == 20.0

    def test_campo_ausente_vira_desconhecido(self):
        insights = [InsightRecord(spend=10.0)]
        grupos = agrupar_por_campo(insights, "region")
        assert grupos[0].chave == "desconhecido"

    def test_melhores_e_piores_por_ctr(self):
        insights = [
            _insight("18-24", 10.0, 10, 100),  # ctr 10%
            _insight("25-34", 10.0, 1, 100),  # ctr 1%
        ]
        melhores = melhores_por_campo(insights, "age", limite=1)
        piores = piores_por_campo(insights, "age", limite=1)
        assert melhores[0].chave == "18-24"
        assert piores[0].chave == "25-34"

    def test_sem_gasto_nao_entra_no_ranking(self):
        insights = [_insight("18-24", 0.0, 0, 0)]
        assert melhores_por_campo(insights, "age") == []
