"""
Analise de desempenho de campanhas (Etapa 4).

Agrega insights por campanha (nivel="campaign") e classifica cada uma como
VENCEDORA, PERDEDORA ou NEUTRA, comparando CPA/ROAS/CTR/frequencia com os
KPIs-alvo definidos em `config_evento.json` (secao `kpis_alvo`).

Este e um modulo de ANALISE — apenas leitura e calculo. Nenhuma acao e
tomada sobre a Meta a partir daqui (a decisao de agir cabe ao usuario, com
apoio do modulo `recommendations` em uma etapa futura).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from jdn_ai_manager.analytics.metrics import MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL, Metricas, agregar
from jdn_ai_manager.integrations.meta_ads.insights import InsightRecord


class Classificacao(str, Enum):
    VENCEDORA = "VENCEDORA"
    PERDEDORA = "PERDEDORA"
    NEUTRA = "NEUTRA"


@dataclass
class DesempenhoCampanha:
    campanha_id: str
    nome: str
    metricas: Metricas
    classificacao: Classificacao
    motivos: list[str] = field(default_factory=list)


class CampaignAnalyzer:
    """Agrega insights por campanha e classifica desempenho contra os KPIs-alvo do evento."""

    def __init__(self, insights: list[InsightRecord], kpis_alvo: dict | None = None):
        self._insights = insights
        self._kpis_alvo = kpis_alvo or {}

    def _agrupar_por_campanha(self) -> dict[str, list[InsightRecord]]:
        grupos: dict[str, list[InsightRecord]] = {}
        for i in self._insights:
            if not i.campaign_id:
                continue
            grupos.setdefault(i.campaign_id, []).append(i)
        return grupos

    def analisar(self) -> list[DesempenhoCampanha]:
        """Retorna o desempenho de cada campanha presente nos insights carregados."""
        resultados = []
        for campanha_id, registros in self._agrupar_por_campanha().items():
            metricas = agregar(registros)
            nome = registros[0].campaign_name or campanha_id
            classificacao, motivos = self._classificar(metricas)
            resultados.append(DesempenhoCampanha(campanha_id, nome, metricas, classificacao, motivos))
        return resultados

    def ranking_por_roas(self) -> list[DesempenhoCampanha]:
        """Campanhas ordenadas do maior para o menor ROAS (sem receita vai para o final)."""
        return sorted(self.analisar(), key=lambda d: d.metricas.roas or float("-inf"), reverse=True)

    def ranking_por_cpa(self) -> list[DesempenhoCampanha]:
        """Campanhas ordenadas do menor para o maior CPA (sem conversao vai para o final)."""
        return sorted(self.analisar(), key=lambda d: (d.metricas.cpa is None, d.metricas.cpa or 0.0))

    def vencedoras(self) -> list[DesempenhoCampanha]:
        return [d for d in self.analisar() if d.classificacao == Classificacao.VENCEDORA]

    def perdedoras(self) -> list[DesempenhoCampanha]:
        return [d for d in self.analisar() if d.classificacao == Classificacao.PERDEDORA]

    def gasto_total(self) -> float:
        return sum(d.metricas.gasto for d in self.analisar())

    def _classificar(self, m: Metricas) -> tuple[Classificacao, list[str]]:
        """
        Regra de classificacao (transparente e auditavel — cada motivo e explicito):

        - Sem gasto no periodo -> NEUTRA (nada para avaliar ainda).
        - Sem nenhum KPI-alvo configurado (cpa_maximo_aceitavel/roas_minimo_aceitavel
          zerados em config_evento.json) -> NEUTRA, com aviso para configurar os KPIs.
        - Caso contrario, cada KPI configurado gera um sinal positivo ou negativo;
          VENCEDORA se so houver sinais positivos, PERDEDORA se so houver negativos,
          NEUTRA se houver mistura (sinal de atencao, mas nao decisivo).
        """
        motivos: list[str] = []

        cpa_max = self._kpis_alvo.get("cpa_maximo_aceitavel") or None
        roas_min = self._kpis_alvo.get("roas_minimo_aceitavel") or None
        ctr_min = self._kpis_alvo.get("ctr_minimo_aceitavel") or None
        freq_max = self._kpis_alvo.get("frequencia_maxima_aceitavel") or None

        if m.gasto == 0:
            return Classificacao.NEUTRA, ["sem gasto registrado no periodo"]

        if not cpa_max and not roas_min:
            return Classificacao.NEUTRA, [
                "nenhum KPI-alvo (cpa_maximo_aceitavel / roas_minimo_aceitavel) "
                "definido em config_evento.json — preencha para habilitar a classificacao"
            ]

        if 0 < m.conversoes < MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL:
            return Classificacao.NEUTRA, [
                f"apenas {m.conversoes} compra(s) registrada(s) — amostra insuficiente para confiar no "
                f"CPA/ROAS calculado (minimo recomendado: {MINIMO_CONVERSOES_PARA_DECISAO_CONFIAVEL} compras). "
                "Aguardando mais dados antes de classificar como vencedora ou perdedora."
            ]

        sinais_negativos = 0
        sinais_positivos = 0

        if cpa_max:
            if m.cpa is None:
                motivos.append("sem conversoes registradas no periodo")
                sinais_negativos += 1
            elif m.cpa > cpa_max:
                sinais_negativos += 1
                motivos.append(f"CPA R$ {m.cpa:.2f} acima do maximo aceitavel (R$ {cpa_max:.2f})")
            else:
                sinais_positivos += 1
                motivos.append(f"CPA R$ {m.cpa:.2f} dentro do maximo aceitavel (R$ {cpa_max:.2f})")

        if roas_min:
            if m.roas is None or m.roas < roas_min:
                sinais_negativos += 1
                roas_txt = f"{m.roas:.2f}" if m.roas is not None else "sem receita confirmada"
                motivos.append(f"ROAS {roas_txt} abaixo do minimo aceitavel ({roas_min:.2f})")
            else:
                sinais_positivos += 1
                motivos.append(f"ROAS {m.roas:.2f} acima do minimo aceitavel ({roas_min:.2f})")

        if ctr_min and m.ctr < ctr_min:
            motivos.append(f"alerta: CTR {m.ctr:.2f}% abaixo do minimo aceitavel ({ctr_min:.2f}%)")
        if freq_max and m.frequencia > freq_max:
            motivos.append(
                f"alerta: frequencia {m.frequencia:.2f} acima do maximo aceitavel ({freq_max:.2f}) "
                "— risco de fadiga de criativo"
            )

        if sinais_negativos and not sinais_positivos:
            return Classificacao.PERDEDORA, motivos
        if sinais_positivos and not sinais_negativos:
            return Classificacao.VENCEDORA, motivos
        return Classificacao.NEUTRA, motivos
