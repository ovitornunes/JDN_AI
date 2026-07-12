"""
Analise de lotes de ingresso (Etapa 6).

Cruza os lotes definidos em `config_evento.json` (`meta_vendas.lotes`) com
as vendas reais (via `SalesTracker.por_lote()`) para mostrar quanto de cada
lote ja foi vendido e quantos dias faltam para ele fechar — informacao
relevante para a previsao, ja que a proximidade do fim de um lote
tipicamente acelera vendas (efeito de urgencia/preco escalonado).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from jdn_ai_manager.sales.sales_tracker import SalesTracker


@dataclass
class StatusLote:
    nome: str
    preco: float
    quantidade_disponivel: int
    vendidos: int
    percentual_esgotado: float
    esta_ativo: bool
    dias_restantes_do_lote: int | None


def _parse_data(valor: str | None) -> date | None:
    if not valor or valor == "AAAA-MM-DD":
        return None
    try:
        return date.fromisoformat(valor)
    except ValueError:
        return None


def analisar_lotes(lotes_config: list[dict], sales_tracker: SalesTracker, data_referencia: date) -> list[StatusLote]:
    """
    Retorna o status de cada lote configurado. A correspondencia entre venda e
    lote e feita pelo campo `Venda.lote`, que precisa bater com o `nome` do
    lote em `config_evento.json` (case-sensitive) para ser contabilizado aqui.
    """
    vendidos_por_lote = {g.chave: g.quantidade_ingressos for g in sales_tracker.por_lote()}

    resultado = []
    for lote in lotes_config:
        nome = lote.get("nome", "")
        quantidade_disponivel = lote.get("quantidade_disponivel", 0)
        vendidos = vendidos_por_lote.get(nome, 0)
        percentual = (vendidos / quantidade_disponivel * 100) if quantidade_disponivel else 0.0

        data_inicio = _parse_data(lote.get("data_inicio"))
        data_fim = _parse_data(lote.get("data_fim"))
        esta_ativo = bool(data_inicio and data_fim and data_inicio <= data_referencia <= data_fim)
        dias_restantes = (data_fim - data_referencia).days if (esta_ativo and data_fim) else None

        resultado.append(
            StatusLote(
                nome=nome,
                preco=lote.get("preco", 0.0),
                quantidade_disponivel=quantidade_disponivel,
                vendidos=vendidos,
                percentual_esgotado=percentual,
                esta_ativo=esta_ativo,
                dias_restantes_do_lote=dias_restantes,
            )
        )
    return resultado
