"""
Historico local de dados buscados na Meta Ads API.

Cada consulta feita pelo `MetaAdsClient` pode ser opcionalmente persistida em
disco como um snapshot JSON, dentro de `data/raw/meta_ads/<entidade>/`. Isso
permite:
- Auditar exatamente o que foi lido da Meta em cada momento (modo somente
  leitura, mas com rastreabilidade).
- Reprocessar dados historicos localmente sem precisar consultar a API de novo.
- Comparar snapshots ao longo do tempo (ex.: evolucao diaria de metricas).

Este modulo so escreve arquivos locais — nunca envia nada de volta a Meta.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jdn_ai_manager.config.settings import get_settings
from jdn_ai_manager.utils.logger import get_logger

logger = get_logger()


class LocalHistoryStore:
    """Persiste e recupera snapshots JSON de dados lidos da Meta Ads API."""

    def __init__(self, base_dir: Path | None = None):
        if base_dir is None:
            settings = get_settings()
            # Ancorado em PROJECT_ROOT (settings.data_raw_path), nao no cwd do processo
            # — ver Settings._resolver_caminho.
            base_dir = settings.data_raw_path / "meta_ads"
        self._base_dir = base_dir

    def _diretorio_entidade(self, entidade: str) -> Path:
        diretorio = self._base_dir / entidade
        diretorio.mkdir(parents=True, exist_ok=True)
        return diretorio

    def salvar(self, entidade: str, payload: Any, timestamp: str, identificador: str | None = None) -> Path:
        """
        Salva um snapshot JSON para `entidade` (ex.: "campanhas", "insights_campaign").

        `timestamp` deve ser fornecido pelo chamador (formato "AAAAMMDD_HHMMSS"),
        para manter este modulo livre de dependencia direta do relogio do sistema
        e assim ser facil de testar de forma determinística.
        """
        sufixo = f"__{identificador}" if identificador else ""
        caminho = self._diretorio_entidade(entidade) / f"{timestamp}{sufixo}.json"

        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2, default=str)

        logger.debug(f"Historico local salvo em {caminho}")
        return caminho

    def listar_snapshots(self, entidade: str) -> list[Path]:
        """Lista todos os snapshots salvos para uma entidade, do mais antigo ao mais recente."""
        diretorio = self._diretorio_entidade(entidade)
        return sorted(diretorio.glob("*.json"))

    def carregar_ultimo(self, entidade: str) -> Any | None:
        """Carrega o snapshot mais recente salvo para `entidade`, ou None se nao houver nenhum."""
        snapshots = self.listar_snapshots(entidade)
        if not snapshots:
            return None
        with open(snapshots[-1], "r", encoding="utf-8") as f:
            return json.load(f)
