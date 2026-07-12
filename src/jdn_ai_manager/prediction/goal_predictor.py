"""
Previsao de atingimento da meta de ingressos (Etapa 6).

Substitui a projecao linear simples da Etapa 1 por tres cenarios (pessimista,
realista, otimista), calculados a partir do ritmo REAL de vendas (via
`SalesTracker`, alimentado pelo import de CSV da Etapa 5):

- ritmo historico: media diaria desde a primeira venda registrada.
- ritmo recente: media diaria de uma janela recente (padrao: ultimos 7 dias).

Os cenarios sao atribuidos por ORDENACAO desses dois ritmos (o menor vira
pessimista, o maior vira otimista, a media vira realista) — assim o rotulo
continua correto tanto se as vendas estao acelerando quanto desacelerando,
em vez de assumir uma direcao fixa.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

from jdn_ai_manager.sales.sales_tracker import SalesTracker


@dataclass
class PrevisaoCenario:
    nome: str
    ritmo_diario: float
    projecao_ingressos_na_data_limite: float
    atingira_meta: bool
    dias_para_atingir_meta: int | None
    data_projetada_meta: date | None


@dataclass
class CenariosPrevisao:
    ingressos_vendidos: int
    meta_ingressos: int
    dias_restantes: int
    data_referencia: date
    data_limite: date
    pessimista: PrevisaoCenario
    realista: PrevisaoCenario
    otimista: PrevisaoCenario


class GoalPredictor:
    """Projeta cenarios de atingimento da meta de ingressos a partir do ritmo real de vendas."""

    def __init__(self, sales_tracker: SalesTracker, meta_ingressos: int, janela_recente_dias: int = 7):
        self._tracker = sales_tracker
        self._meta = meta_ingressos
        self._janela_recente_dias = max(janela_recente_dias, 1)

    def _ritmo_historico(self, data_referencia: date) -> float:
        """Media diaria desde a primeira venda registrada ate `data_referencia`."""
        dias = self._tracker.por_dia()
        if not dias:
            return 0.0
        primeira_data = date.fromisoformat(dias[0].chave)
        dias_passados = max((data_referencia - primeira_data).days + 1, 1)
        return self._tracker.total_ingressos_vendidos() / dias_passados

    def _ritmo_recente(self, data_referencia: date) -> float:
        """Media diaria dos ultimos `janela_recente_dias` dias (ate `data_referencia`)."""
        limite_inicio = (data_referencia - timedelta(days=self._janela_recente_dias - 1)).isoformat()
        limite_fim = data_referencia.isoformat()
        vendidos_na_janela = sum(
            g.quantidade_ingressos for g in self._tracker.por_dia() if limite_inicio <= g.chave <= limite_fim
        )
        return vendidos_na_janela / self._janela_recente_dias

    def _montar_cenario(self, nome: str, ritmo: float, vendidos: int, dias_restantes: int, data_referencia: date) -> PrevisaoCenario:
        projecao = vendidos + ritmo * dias_restantes
        faltam = self._meta - vendidos

        dias_para_meta: int | None = None
        data_projetada: date | None = None
        if faltam <= 0:
            dias_para_meta = 0
            data_projetada = data_referencia
        elif ritmo > 0:
            dias_para_meta = math.ceil(faltam / ritmo)
            data_projetada = data_referencia + timedelta(days=dias_para_meta)

        return PrevisaoCenario(
            nome=nome,
            ritmo_diario=ritmo,
            projecao_ingressos_na_data_limite=projecao,
            atingira_meta=projecao >= self._meta,
            dias_para_atingir_meta=dias_para_meta,
            data_projetada_meta=data_projetada,
        )

    def prever_cenarios(self, data_limite: date, data_referencia: date) -> CenariosPrevisao:
        """Projeta os tres cenarios (pessimista/realista/otimista) ate `data_limite`."""
        vendidos = self._tracker.total_ingressos_vendidos()
        dias_restantes = max((data_limite - data_referencia).days, 0)

        ritmo_hist = self._ritmo_historico(data_referencia)
        ritmo_rec = self._ritmo_recente(data_referencia)

        ritmo_pessimista = min(ritmo_hist, ritmo_rec)
        ritmo_otimista = max(ritmo_hist, ritmo_rec)
        ritmo_realista = (ritmo_hist + ritmo_rec) / 2

        return CenariosPrevisao(
            ingressos_vendidos=vendidos,
            meta_ingressos=self._meta,
            dias_restantes=dias_restantes,
            data_referencia=data_referencia,
            data_limite=data_limite,
            pessimista=self._montar_cenario("pessimista", ritmo_pessimista, vendidos, dias_restantes, data_referencia),
            realista=self._montar_cenario("realista", ritmo_realista, vendidos, dias_restantes, data_referencia),
            otimista=self._montar_cenario("otimista", ritmo_otimista, vendidos, dias_restantes, data_referencia),
        )
