"""Funcoes utilitarias genericas (datas, formatacao, calculos simples) usadas por varios modulos."""

from __future__ import annotations

from datetime import date, datetime


def dias_entre(data_inicio: date, data_fim: date) -> int:
    """Retorna o numero de dias entre duas datas (pode ser negativo se data_fim < data_inicio)."""
    return (data_fim - data_inicio).days


def parse_data_iso(valor: str) -> datetime:
    """Converte uma string de data no formato ISO (AAAA-MM-DD) em `datetime`."""
    return datetime.fromisoformat(valor)


def percentual(parte: float, total: float) -> float:
    """Retorna o percentual de `parte` em relacao a `total`, ou 0.0 se `total` for 0."""
    return (parte / total * 100) if total else 0.0


def formatar_moeda(valor: float) -> str:
    """Formata um valor em reais no padrao BR (ex.: 1234.5 -> 'R$ 1.234,50')."""
    texto = f"{valor:,.2f}"
    texto = texto.replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {texto}"


def formatar_percentual(valor: float, casas: int = 1) -> str:
    """Formata um percentual ja calculado (ex.: 42.567 -> '42.6%')."""
    return f"{valor:.{casas}f}%"
