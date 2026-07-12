"""
Configuracao de logging estruturado do sistema (via loguru).

Todos os modulos do sistema devem usar `get_logger()` em vez de `print()`,
para que os logs sejam gravados de forma consistente em `logs/` e no console.
"""

from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger

_CONFIGURED = False


def get_logger():
    """Retorna o logger global do sistema, configurado na primeira chamada."""
    global _CONFIGURED
    if not _CONFIGURED:
        logs_dir = Path(__file__).resolve().parents[3] / "logs"
        logs_dir.mkdir(exist_ok=True)

        logger.remove()
        logger.add(sys.stderr, level="INFO")
        logger.add(logs_dir / "jdn_ai_manager.log", rotation="1 week", retention="4 weeks", level="DEBUG")
        _CONFIGURED = True

    return logger
