"""
Rastreamento e consolidacao de vendas de ingressos.

Trabalha sobre uma lista de `Venda` ja carregada (via `importers.importar_csv`
+ `VendasStore`, ou inserida diretamente), independente da origem dos dados.
Fornece as agregacoes que a missao do sistema exige: por lote, por dia, por
canal de origem, e progresso em relacao a meta de ingressos do evento.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from jdn_ai_manager.core.models import Venda


@dataclass
class ProgressoMeta:
    meta_ingressos: int
    vendidos: int
    faltam: int
    percentual: float


@dataclass
class GrupoVendas:
    chave: str
    quantidade_ingressos: int = 0
    valor_total: float = 0.0


class SalesTracker:
    """Agrega e resume vendas de ingressos ao longo do tempo."""

    def __init__(self, vendas: list[Venda] | None = None):
        self.vendas: list[Venda] = list(vendas or [])

    def registrar_venda(self, venda: Venda) -> None:
        self.vendas.append(venda)

    def total_ingressos_vendidos(self) -> int:
        return sum(v.quantidade_ingressos for v in self.vendas)

    def total_arrecadado(self) -> float:
        return sum(v.valor_total for v in self.vendas)

    def _agrupar(self, chave_fn) -> list[GrupoVendas]:
        grupos: dict[str, GrupoVendas] = {}
        for venda in self.vendas:
            chave = chave_fn(venda)
            grupo = grupos.setdefault(chave, GrupoVendas(chave=chave))
            grupo.quantidade_ingressos += venda.quantidade_ingressos
            grupo.valor_total += venda.valor_total
        return list(grupos.values())

    def por_lote(self) -> list[GrupoVendas]:
        """Consolida vendas por lote (vendas sem lote informado ficam em 'sem_lote')."""
        return sorted(self._agrupar(lambda v: v.lote or "sem_lote"), key=lambda g: g.chave)

    def por_dia(self) -> list[GrupoVendas]:
        """Consolida vendas por dia (data de `data_hora`), em ordem cronologica."""
        return sorted(self._agrupar(lambda v: v.data_hora.date().isoformat()), key=lambda g: g.chave)

    def por_origem(self) -> list[GrupoVendas]:
        """Consolida vendas por canal de origem (vendas sem origem informada ficam em 'sem_origem')."""
        return sorted(self._agrupar(lambda v: v.origem or "sem_origem"), key=lambda g: g.chave)

    def progresso_meta(self, meta_ingressos: int) -> ProgressoMeta:
        """Calcula quanto falta para atingir a meta de ingressos do evento."""
        vendidos = self.total_ingressos_vendidos()
        faltam = max(meta_ingressos - vendidos, 0)
        percentual = (vendidos / meta_ingressos * 100) if meta_ingressos else 0.0
        return ProgressoMeta(meta_ingressos=meta_ingressos, vendidos=vendidos, faltam=faltam, percentual=percentual)

    def preco_medio_ingresso(self, preco_configurado: float = 0.0) -> float:
        """
        Preco medio por ingresso: calculado das vendas reais (arrecadado/vendidos)
        quando ha vendas registradas; caso contrario, usa `preco_configurado`
        (tipicamente `meta_vendas.preco_medio_ingresso` de config_evento.json).
        """
        vendidos = self.total_ingressos_vendidos()
        return (self.total_arrecadado() / vendidos) if vendidos else preco_configurado
