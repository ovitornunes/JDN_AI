"""
Aprendizado continuo entre testes — Etapa 8.3.

Guarda, em `data/aprendizados.json`, o que foi aprendido cada vez que um
teste de publico/criativo/interesse e encerrado (o que funcionou, o que
nao funcionou, qual publico/interesse/criativo teve melhor desempenho).
Usado para dar contexto historico as proximas sugestoes — nunca para
alterar campanhas.

Registrar um aprendizado e uma decisao HUMANA (o usuario ou o gestor de
trafego decide quando um teste "terminou" e chama
`python main.py aprendizado registrar`) — este modulo nao tenta adivinhar
sozinho quando um teste acabou, porque nao ha um criterio confiavel unico
(depende de orcamento, tempo, e contexto do evento) para isso.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from jdn_ai_manager.config.settings import PROJECT_ROOT

# Ancorado em PROJECT_ROOT (nao relativo ao cwd do processo) — ver
# Settings._resolver_caminho para o mesmo problema ja corrigido em VendasStore.
CAMINHO_PADRAO = PROJECT_ROOT / "data" / "aprendizados.json"


@dataclass
class Aprendizado:
    data: str  # ISO date/datetime de quando foi registrado
    titulo: str
    o_que_funcionou: str
    o_que_nao_funcionou: str
    melhor_publico: str | None = None
    melhor_interesse: str | None = None
    melhor_criativo: str | None = None


def carregar_aprendizados(caminho: Path | None = None) -> list[Aprendizado]:
    caminho = caminho or CAMINHO_PADRAO
    if not caminho.exists():
        return []
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return [Aprendizado(**d) for d in dados]


def registrar_aprendizado(aprendizado: Aprendizado, caminho: Path | None = None) -> Path:
    """Acrescenta um aprendizado ao historico (nunca sobrescreve os anteriores)."""
    destino = caminho or CAMINHO_PADRAO
    destino.parent.mkdir(parents=True, exist_ok=True)
    existentes = carregar_aprendizados(destino)
    existentes.append(aprendizado)
    conteudo = json.dumps([asdict(a) for a in existentes], ensure_ascii=False, indent=2)
    # Escrita atomica (temp + replace) para nunca deixar o historico truncado/
    # corrompido se o processo for interrompido no meio da escrita.
    caminho_temporario = destino.with_suffix(".tmp")
    caminho_temporario.write_text(conteudo, encoding="utf-8")
    os.replace(caminho_temporario, destino)
    return destino


def resumo_aprendizados_recentes(aprendizados: list[Aprendizado], limite: int = 5) -> list[str]:
    """Frases prontas para exibir no dashboard, dos aprendizados mais recentes."""
    linhas = []
    for a in aprendizados[-limite:][::-1]:
        partes = [f"{a.titulo}: {a.o_que_funcionou}"]
        if a.melhor_publico:
            partes.append(f"melhor publico: {a.melhor_publico}")
        if a.melhor_interesse:
            partes.append(f"melhor interesse: {a.melhor_interesse}")
        if a.melhor_criativo:
            partes.append(f"melhor criativo: {a.melhor_criativo}")
        linhas.append(" — ".join(partes))
    return linhas
