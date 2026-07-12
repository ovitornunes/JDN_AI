"""
Modelos de dominio do sistema.

Estas classes representam as entidades de negocio com as quais o JDN AI Manager
trabalha (campanhas, conjuntos de anuncios, anuncios, publicos, criativos e vendas).
Elas sao intencionalmente independentes de qualquer fonte de dados: tanto uma
importacao futura da Meta Ads API quanto uma planilha manual poderao preencher
estes mesmos modelos.

Nenhuma chamada de rede ou logica de integracao acontece neste arquivo.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class StatusEntidade(str, Enum):
    ATIVO = "ATIVO"
    PAUSADO = "PAUSADO"
    ENCERRADO = "ENCERRADO"
    DESCONHECIDO = "DESCONHECIDO"


class Publico(BaseModel):
    """Publico-alvo associado a um conjunto de anuncios."""

    id: str
    nome: str
    tipo: str = ""  # ex.: "Lookalike", "Remarketing / Publico personalizado", "Interesses", "Amplo / Advantage+"
    faixa_etaria_min: Optional[int] = None
    faixa_etaria_max: Optional[int] = None
    localizacoes: list[str] = Field(default_factory=list)
    interesses: list[str] = Field(default_factory=list)
    publicos_personalizados: list[str] = Field(default_factory=list)
    exclusoes: list[str] = Field(default_factory=list)
    tamanho_estimado: Optional[int] = None


class Criativo(BaseModel):
    """Criativo (peca de anuncio: imagem, video, texto) usado em um anuncio."""

    id: str
    nome: str
    tipo: str = ""  # ex.: "imagem", "video", "carrossel"
    titulo: Optional[str] = None
    corpo_texto: Optional[str] = None
    url_preview: Optional[str] = None


class Anuncio(BaseModel):
    """Um anuncio individual, pertencente a um conjunto de anuncios."""

    id: str
    nome: str
    conjunto_id: str
    status: StatusEntidade = StatusEntidade.DESCONHECIDO
    criativo: Optional[Criativo] = None
    criado_em: Optional[datetime] = None

    impressoes: int = 0
    cliques: int = 0
    gasto: float = 0.0
    conversoes: int = 0

    @property
    def ctr(self) -> float:
        return (self.cliques / self.impressoes) if self.impressoes else 0.0

    @property
    def cpa(self) -> Optional[float]:
        return (self.gasto / self.conversoes) if self.conversoes else None


class ConjuntoAnuncios(BaseModel):
    """Um conjunto de anuncios (ad set), pertencente a uma campanha."""

    id: str
    nome: str
    campanha_id: str
    status: StatusEntidade = StatusEntidade.DESCONHECIDO
    publico: Optional[Publico] = None
    orcamento_diario: Optional[float] = None
    anuncios: list[Anuncio] = Field(default_factory=list)

    @property
    def gasto_total(self) -> float:
        return sum(a.gasto for a in self.anuncios)


class Campanha(BaseModel):
    """Uma campanha de Meta Ads, contendo um ou mais conjuntos de anuncios."""

    id: str
    nome: str
    objetivo: str = ""
    status: StatusEntidade = StatusEntidade.DESCONHECIDO
    data_inicio: Optional[datetime] = None
    data_fim: Optional[datetime] = None
    conjuntos: list[ConjuntoAnuncios] = Field(default_factory=list)

    @property
    def gasto_total(self) -> float:
        return sum(c.gasto_total for c in self.conjuntos)


class Venda(BaseModel):
    """Um registro de venda de ingresso, usado para cruzar performance de ads com vendas reais."""

    id: str
    data_hora: datetime
    quantidade_ingressos: int
    valor_total: float
    lote: Optional[str] = None
    origem: Optional[str] = None  # ex.: campanha/anuncio de origem, quando disponivel
