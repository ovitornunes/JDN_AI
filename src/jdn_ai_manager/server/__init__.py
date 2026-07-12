"""Servidor HTTP local do Dashboard Executivo (Etapa 7.6)."""

from jdn_ai_manager.server.dashboard_server import (
    EstadoServidor,
    GerenciadorAtualizacao,
    ResultadoGeracao,
    criar_handler,
    montar_servidor,
    redigir,
)

__all__ = ["EstadoServidor", "GerenciadorAtualizacao", "ResultadoGeracao", "criar_handler", "montar_servidor", "redigir"]
