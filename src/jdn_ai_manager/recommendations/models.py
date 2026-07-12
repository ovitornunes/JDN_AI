"""
Modelos do motor de decisao (Diretor de Marketing IA) — Etapa 7.

`Decisao` e a unidade central: cada topico que o Diretor avalia (orcamento,
uma campanha especifica, publicos, criativos, meta/previsao, riscos) vira
uma `Decisao` com sete secoes obrigatorias — diagnostico, evidencias,
hipoteses, plano de acao, prioridade, impacto esperado e grau de confianca.
Nenhum campo fica vazio: quando falta dado real para responder com precisao,
a propria `Decisao` explica o que falta e como resolver, em vez de omitir a
secao ou inventar numeros.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # So para tipagem estatica — em runtime isso criaria import circular,
    # ja que `vereditos.py` importa `Confianca` deste modulo.
    from jdn_ai_manager.recommendations.vereditos import Veredito


class Prioridade(str, Enum):
    ALTA = "ALTA"
    MEDIA = "MEDIA"
    BAIXA = "BAIXA"


_ORDEM_PRIORIDADE = {Prioridade.ALTA: 0, Prioridade.MEDIA: 1, Prioridade.BAIXA: 2}


class Confianca(str, Enum):
    ALTA = "ALTA"
    MEDIA = "MEDIA"
    BAIXA = "BAIXA"


@dataclass
class Decisao:
    """Uma decisao/recomendacao completa sobre um topico (nunca so numeros)."""

    tema: str
    pergunta: str
    diagnostico: str
    evidencias: list[str]
    hipoteses: list[str]
    plano_de_acao: list[str]
    prioridade: Prioridade
    impacto_esperado: str
    confianca: Confianca
    impacto_financeiro_estimado: float = 0.0
    """
    Estimativa em R$ do impacto financeiro desta decisao (gasto desperdicado,
    receita incremental esperada, etc.), quando calculavel. 0.0 quando o
    impacto nao pode ser quantificado com os dados disponiveis — nesse caso
    a decisao ainda e valida, so nao entra na ordenacao por impacto financeiro
    a frente de outras do mesmo nivel de prioridade.
    """

    def chave_ordenacao(self) -> int:
        return _ORDEM_PRIORIDADE[self.prioridade]


@dataclass
class RelatorioDiario:
    """Relatorio executivo do dia — o que o Diretor de Marketing IA recomenda hoje."""

    data_referencia: date
    resumo_executivo: list[str]
    decisoes: list[Decisao] = field(default_factory=list)
    vereditos: dict[str, list["Veredito"]] = field(default_factory=dict)
    """Vereditos individuais por entidade (campanha/conjunto/anuncio/publico/criativo), do Head de Growth."""

    def decisoes_por_prioridade(self) -> list[Decisao]:
        """
        Ordena por prioridade (ALTA > MEDIA > BAIXA) e, dentro do mesmo nivel,
        pelo maior impacto financeiro estimado primeiro — conforme pedido:
        "sempre ordene as tarefas por impacto financeiro".
        """
        return sorted(self.decisoes, key=lambda d: (d.chave_ordenacao(), -d.impacto_financeiro_estimado))
