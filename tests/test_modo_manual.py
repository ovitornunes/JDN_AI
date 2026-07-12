"""
Testes do modo de vendas manuais (conferencia externa ao Purchase da Meta).

Dados sinteticos, sem rede. Confirma: calculo de ritmo necessario, deteccao
de "no ritmo" ou nao, e a comparacao investimento x faturamento em nivel de
CONTA (nunca atribuida a campanha alguma).
"""

from __future__ import annotations

from datetime import date

from jdn_ai_manager.config.settings import EventoConfig
from jdn_ai_manager.prediction.modo_manual import calcular_orcamento_restante, calcular_ritmo_necessario, comparar_investimento


def _evento(vendas_manuais: dict, meta_ingressos: int = 0, data_limite_meta: str = "AAAA-MM-DD", data_evento: str = "AAAA-MM-DD", orcamento: dict | None = None) -> EventoConfig:
    return EventoConfig({
        "evento": {"data_evento": data_evento},
        "meta_vendas": {"meta_ingressos": meta_ingressos, "data_limite_meta": data_limite_meta},
        "vendas_manuais": vendas_manuais,
        "orcamento": orcamento or {},
    })


class TestCalcularRitmoNecessario:
    def test_sem_meta_retorna_none(self):
        evento = _evento({"vendas_acumuladas": 100}, meta_ingressos=0)
        assert calcular_ritmo_necessario(evento, date(2026, 7, 11)) is None

    def test_sem_data_limite_retorna_none(self):
        evento = _evento({"vendas_acumuladas": 100}, meta_ingressos=500)
        assert calcular_ritmo_necessario(evento, date(2026, 7, 11)) is None

    def test_calcula_faltam_e_media_diaria(self):
        evento = _evento(
            {"vendas_acumuladas": 400, "vendas_hoje": 10},
            meta_ingressos=3500,
            data_limite_meta="2026-08-15",
        )
        r = calcular_ritmo_necessario(evento, date(2026, 7, 11))
        assert r.faltam == 3100
        assert r.dias_restantes == 35
        assert r.media_diaria_necessaria == 3100 / 35
        assert r.no_ritmo is False  # 10 < 88.57

    def test_no_ritmo_true_quando_vendas_hoje_atinge_media(self):
        evento = _evento(
            {"vendas_acumuladas": 400, "vendas_hoje": 200},
            meta_ingressos=3500,
            data_limite_meta="2026-08-15",
        )
        r = calcular_ritmo_necessario(evento, date(2026, 7, 11))
        assert r.no_ritmo is True

    def test_meta_ja_atingida_faltam_zero(self):
        evento = _evento({"vendas_acumuladas": 4000}, meta_ingressos=3500, data_limite_meta="2026-08-15")
        r = calcular_ritmo_necessario(evento, date(2026, 7, 11))
        assert r.faltam == 0

    def test_data_evento_usada_como_fallback_da_data_limite(self):
        evento = _evento({"vendas_acumuladas": 100}, meta_ingressos=500, data_evento="2026-08-01")
        r = calcular_ritmo_necessario(evento, date(2026, 7, 11))
        assert r is not None
        assert r.dias_restantes == 21

    def test_dias_restantes_zero_sem_media_diaria(self):
        evento = _evento({"vendas_acumuladas": 100}, meta_ingressos=500, data_limite_meta="2026-07-11")
        r = calcular_ritmo_necessario(evento, date(2026, 7, 11))
        assert r.dias_restantes == 0
        assert r.media_diaria_necessaria is None
        assert r.no_ritmo is None

    def test_projecao_no_ritmo_atual_usa_vendas_hoje(self):
        evento = _evento({"vendas_acumuladas": 400, "vendas_hoje": 100}, meta_ingressos=3500, data_limite_meta="2026-08-15")
        r = calcular_ritmo_necessario(evento, date(2026, 7, 11))
        assert r.projecao_no_ritmo_atual == 400 + 100 * 35
        assert r.atinge_meta_no_ritmo_atual is True

    def test_projecao_no_ritmo_atual_zero_vendas_hoje_nao_atinge(self):
        evento = _evento({"vendas_acumuladas": 400, "vendas_hoje": 0}, meta_ingressos=3500, data_limite_meta="2026-08-15")
        r = calcular_ritmo_necessario(evento, date(2026, 7, 11))
        assert r.projecao_no_ritmo_atual == 400
        assert r.atinge_meta_no_ritmo_atual is False


class TestCalcularOrcamentoRestante:
    def test_sem_orcamento_total_retorna_none(self):
        evento = _evento({})
        assert calcular_orcamento_restante(evento) is None

    def test_calcula_restante_e_percentual(self):
        evento = _evento({"investimento_acumulado": 8000.0}, orcamento={"orcamento_total_ads": 31000.0})
        r = calcular_orcamento_restante(evento)
        assert r.restante == 23000.0
        assert r.percentual_utilizado == 8000.0 / 31000.0 * 100

    def test_investimento_zero_restante_igual_ao_total(self):
        evento = _evento({}, orcamento={"orcamento_total_ads": 31000.0})
        r = calcular_orcamento_restante(evento)
        assert r.restante == 31000.0
        assert r.percentual_utilizado == 0.0


class TestCompararInvestimento:
    def test_sem_dados_retorna_none(self):
        evento = _evento({})
        assert comparar_investimento(evento) is None

    def test_calcula_roi_geral_e_custo_por_venda(self):
        evento = _evento({
            "vendas_acumuladas": 422,
            "faturamento_acumulado": 21100.0,
            "investimento_acumulado": 5000.0,
        })
        c = comparar_investimento(evento)
        assert c.roi_geral == 21100.0 / 5000.0
        assert c.custo_por_venda_geral == 5000.0 / 422

    def test_sem_investimento_roi_none(self):
        evento = _evento({"vendas_acumuladas": 100, "faturamento_acumulado": 5000.0})
        c = comparar_investimento(evento)
        assert c.roi_geral is None
        assert c.custo_por_venda_geral is None
