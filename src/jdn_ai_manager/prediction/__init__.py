"""Previsao de atingimento da meta de ingressos — Etapa 6, mais o modo de vendas manuais."""

from jdn_ai_manager.prediction.correlacao import correlacao_pearson, correlacionar_gasto_vendas
from jdn_ai_manager.prediction.goal_predictor import CenariosPrevisao, GoalPredictor, PrevisaoCenario
from jdn_ai_manager.prediction.lotes import StatusLote, analisar_lotes
from jdn_ai_manager.prediction.modo_manual import (
    ComparacaoInvestimento,
    OrcamentoRestante,
    RitmoNecessario,
    calcular_orcamento_restante,
    calcular_ritmo_necessario,
    comparar_investimento,
)

__all__ = [
    "correlacao_pearson",
    "correlacionar_gasto_vendas",
    "CenariosPrevisao",
    "GoalPredictor",
    "PrevisaoCenario",
    "StatusLote",
    "analisar_lotes",
    "ComparacaoInvestimento",
    "OrcamentoRestante",
    "RitmoNecessario",
    "calcular_ritmo_necessario",
    "comparar_investimento",
    "calcular_orcamento_restante",
]
