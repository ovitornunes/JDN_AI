"""
Persistencia local das vendas consolidadas.

Guarda o conjunto de vendas ja importadas em `data/processed/vendas/`, como
JSON, para que multiplas importacoes (ex.: exports incrementais da
plataforma de ticketing) possam ser mescladas ao longo do tempo sem perder
o que ja foi carregado antes. Deduplicacao por `Venda.id`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pydantic

from jdn_ai_manager.config.settings import get_settings
from jdn_ai_manager.core.models import Venda
from jdn_ai_manager.sales.exceptions import VendaImportError
from jdn_ai_manager.utils.logger import get_logger

logger = get_logger()

NOME_ARQUIVO_CONSOLIDADO = "vendas_consolidado.json"


class VendasStore:
    """Persiste e recupera o conjunto consolidado de vendas."""

    def __init__(self, base_dir: Path | None = None):
        if base_dir is None:
            settings = get_settings()
            # Ancorado em PROJECT_ROOT (settings.data_processed_path), nao no cwd do
            # processo — ver Settings._resolver_caminho. Antes, rodar o app a partir de
            # outro diretorio de trabalho fazia esse "banco de dados" de vendas ser
            # lido/escrito num local diferente a cada vez, silenciosamente.
            base_dir = settings.data_processed_path / "vendas"
        self._base_dir = base_dir
        self._base_dir.mkdir(parents=True, exist_ok=True)

    @property
    def _caminho(self) -> Path:
        return self._base_dir / NOME_ARQUIVO_CONSOLIDADO

    def carregar(self) -> list[Venda]:
        """Carrega as vendas ja consolidadas, ou uma lista vazia se ainda nao houver nenhuma."""
        if not self._caminho.exists():
            return []
        try:
            with open(self._caminho, "r", encoding="utf-8") as f:
                dados = json.load(f)
            return [Venda(**d) for d in dados]
        except (json.JSONDecodeError, pydantic.ValidationError) as exc:
            raise VendaImportError(f"Consolidado de vendas '{self._caminho}' esta corrompido ou em formato invalido: {exc}") from exc

    def salvar(self, vendas: list[Venda]) -> Path:
        """Sobrescreve o consolidado com a lista de vendas informada (escrita atomica)."""
        conteudo = json.dumps([v.model_dump(mode="json") for v in vendas], ensure_ascii=False, indent=2, default=str)
        # Escreve em arquivo temporario e substitui via os.replace (atomico no mesmo
        # volume) para que uma interrupcao no meio da escrita (crash/kill/queda de
        # energia) nunca deixe o unico arquivo de vendas do sistema truncado/corrompido.
        caminho_temporario = self._caminho.with_suffix(".tmp")
        caminho_temporario.write_text(conteudo, encoding="utf-8")
        os.replace(caminho_temporario, self._caminho)
        logger.debug(f"{len(vendas)} vendas salvas em {self._caminho}")
        return self._caminho

    def mesclar(self, novas_vendas: list[Venda]) -> list[Venda]:
        """
        Combina `novas_vendas` com as ja persistidas, deduplicando por `Venda.id`
        (a nova versao substitui a antiga em caso de mesmo id), salva e retorna
        o conjunto final.
        """
        existentes = {v.id: v for v in self.carregar()}
        for venda in novas_vendas:
            existentes[venda.id] = venda
        resultado = list(existentes.values())
        self.salvar(resultado)
        return resultado
