"""Geracao de relatorios consolidados, incluindo os paineis executivos (Etapa 7 e 7.5)."""

from jdn_ai_manager.reports.executive_dashboard import gerar_dashboard_html, salvar_dashboard_html
from jdn_ai_manager.reports.executive_panel import gerar_painel_html, salvar_painel_html
from jdn_ai_manager.reports.report_generator import ReportGenerator

__all__ = ["ReportGenerator", "gerar_painel_html", "salvar_painel_html", "gerar_dashboard_html", "salvar_dashboard_html"]
