"""
Diretor de Marketing IA (Etapa 7): motor de decisoes diarias, Centro de
Decisoes (Plano de Acao), vereditos por entidade (Head de Growth) e
relatorio diario do funil (modo sem Purchase).
"""

from jdn_ai_manager.recommendations.director import DiretorMarketingIA
from jdn_ai_manager.recommendations.models import Confianca, Decisao, Prioridade, RelatorioDiario
from jdn_ai_manager.recommendations.plano_acao import PlanoDeAcao, gerar_alertas, montar_plano_de_acao, renderizar_plano_texto
from jdn_ai_manager.recommendations.relatorio_funil import RelatorioFunil, montar_relatorio_funil, renderizar_relatorio_funil_texto
from jdn_ai_manager.recommendations.vereditos import (
    Decisao7,
    NOMES_TIPO_ENTIDADE,
    Veredito,
    gerar_todos_vereditos,
    listar_vereditos_acionaveis,
    resumir_vereditos,
)

__all__ = [
    "DiretorMarketingIA",
    "Confianca",
    "Decisao",
    "Prioridade",
    "RelatorioDiario",
    "PlanoDeAcao",
    "gerar_alertas",
    "montar_plano_de_acao",
    "renderizar_plano_texto",
    "RelatorioFunil",
    "montar_relatorio_funil",
    "renderizar_relatorio_funil_texto",
    "Decisao7",
    "Veredito",
    "gerar_todos_vereditos",
    "resumir_vereditos",
    "listar_vereditos_acionaveis",
    "NOMES_TIPO_ENTIDADE",
]
