"""
Regras e constantes compartilhadas entre os modulos de decisao
(`director.py`, `plano_acao.py`, `vereditos.py`).

Isoladas aqui (em vez de viverem dentro de `director.py`) para que os tres
modulos possam importa-las sem criar dependencia circular entre eles.
"""

from __future__ import annotations

from jdn_ai_manager.analytics.metrics import Metricas

GASTO_MINIMO_PARA_DESPERDICIO = 20.0
"""Abaixo disso, "0 conversoes" ainda pode ser so falta de volume, nao um sinal real de desperdicio."""

FREQUENCIA_MAXIMA_PADRAO = 3.0
"""Usada quando `frequencia_maxima_aceitavel` nao esta configurada em config_evento.json."""


def severidade_perdedora(m: Metricas, kpis_alvo: dict) -> str:
    """
    Classifica a severidade de uma campanha/conjunto/anuncio perdedor:
    'critica' -> candidata a pausar/excluir; 'moderada' -> candidata a
    apenas reduzir orcamento.
    """
    cpa_max = kpis_alvo.get("cpa_maximo_aceitavel") or None
    if m.conversoes == 0 and m.gasto >= GASTO_MINIMO_PARA_DESPERDICIO:
        return "critica"
    if cpa_max and m.cpa and m.cpa > cpa_max * 2:
        return "critica"
    return "moderada"
