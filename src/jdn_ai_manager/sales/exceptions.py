"""Excecoes especificas do rastreamento de vendas."""

from __future__ import annotations

from jdn_ai_manager.core.exceptions import JDNError


class VendaImportError(JDNError):
    """Levantada quando um arquivo de vendas nao pode ser importado (colunas ausentes, valores invalidos, etc.)."""
