"""
Configuracoes do sistema.

Este modulo centraliza a leitura de duas fontes de configuracao distintas:

1. Variaveis de ambiente (arquivo `.env`) -> credenciais e parametros de execucao,
   modeladas em `Settings`.
2. `config_evento.json` -> dados de negocio do evento (metas, orcamento, publico),
   modelados em `EventoConfig`.

Nesta etapa nenhuma credencial e validada nem utilizada para chamadas externas.
A leitura e apenas estrutural.
"""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from jdn_ai_manager.core.exceptions import ConfiguracaoInvalidaError

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_EVENTO_PATH = PROJECT_ROOT / "config_evento.json"


class Settings(BaseSettings):
    """Variaveis de ambiente do sistema, carregadas a partir do arquivo `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Meta Ads (campos reservados para etapas futuras — nao utilizados ainda)
    meta_access_token: str = Field(default="", alias="META_ACCESS_TOKEN")
    meta_app_id: str = Field(default="", alias="META_APP_ID")
    meta_app_secret: str = Field(default="", alias="META_APP_SECRET")
    meta_ad_account_id: str = Field(default="", alias="META_AD_ACCOUNT_ID")
    meta_business_id: str = Field(default="", alias="META_BUSINESS_ID")
    meta_api_version: str = Field(default="v19.0", alias="META_API_VERSION")

    # Execucao
    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    timezone: str = Field(default="America/Sao_Paulo", alias="TIMEZONE")

    # Caminhos de dados
    data_raw_dir: str = Field(default="data/raw", alias="DATA_RAW_DIR")
    data_processed_dir: str = Field(default="data/processed", alias="DATA_PROCESSED_DIR")
    data_cache_dir: str = Field(default="data/cache", alias="DATA_CACHE_DIR")

    # Plataforma de ingressos (futuro)
    ticketing_provider: str = Field(default="", alias="TICKETING_PROVIDER")
    ticketing_api_key: str = Field(default="", alias="TICKETING_API_KEY")
    ticketing_event_id: str = Field(default="", alias="TICKETING_EVENT_ID")

    def has_meta_credentials(self) -> bool:
        """Indica se credenciais da Meta foram preenchidas (sem valida-las ou usa-las)."""
        return bool(self.meta_access_token and self.meta_ad_account_id)

    def _resolver_caminho(self, valor: str) -> Path:
        """
        Resolve um dos caminhos de dados (data_raw_dir/data_processed_dir/data_cache_dir)
        contra PROJECT_ROOT quando ele for relativo.

        Sem isso, esses caminhos ficavam relativos ao diretorio de trabalho (cwd) do
        processo em execucao — diferente de CONFIG_EVENTO_PATH, que sempre usa
        PROJECT_ROOT. Rodar o app a partir de outro cwd (tarefa agendada, atalho
        .bat, IDE) fazia o "banco de dados" local de vendas/historico ser lido/escrito
        num lugar diferente a cada vez, silenciosamente. Caminhos ja absolutos
        (configurados via env var) sao respeitados como estao.
        """
        caminho = Path(valor)
        return caminho if caminho.is_absolute() else PROJECT_ROOT / caminho

    @property
    def data_raw_path(self) -> Path:
        return self._resolver_caminho(self.data_raw_dir)

    @property
    def data_processed_path(self) -> Path:
        return self._resolver_caminho(self.data_processed_dir)

    @property
    def data_cache_path(self) -> Path:
        return self._resolver_caminho(self.data_cache_dir)


class EventoConfig:
    """
    Representa os dados de negocio do evento, carregados de `config_evento.json`.

    Mantido como um wrapper simples (nao um modelo Pydantic estrito) porque o
    arquivo evolui livremente durante a fase de planejamento do evento.
    """

    def __init__(self, data: dict):
        self._data = data

    @property
    def raw(self) -> dict:
        return self._data

    @property
    def nome_evento(self) -> str:
        return self._data.get("evento", {}).get("nome", "")

    @property
    def data_evento(self) -> date | None:
        return self._parse_data(self._data.get("evento", {}).get("data_evento"))

    @property
    def meta_ingressos(self) -> int:
        return self._data.get("meta_vendas", {}).get("meta_ingressos", 0)

    @property
    def ingressos_vendidos(self) -> int:
        return self._data.get("meta_vendas", {}).get("ingressos_vendidos_ate_agora", 0)

    @staticmethod
    def _parse_data(valor: str | None) -> date | None:
        """Converte uma data 'AAAA-MM-DD' de config_evento.json em `date`; None se ausente/placeholder."""
        if not valor or valor == "AAAA-MM-DD":
            return None
        try:
            return date.fromisoformat(valor)
        except ValueError:
            return None

    @property
    def data_limite_meta(self) -> date | None:
        return self._parse_data(self._data.get("meta_vendas", {}).get("data_limite_meta"))

    @property
    def data_inicio_vendas(self) -> date | None:
        return self._parse_data(self._data.get("meta_vendas", {}).get("data_inicio_vendas"))

    @property
    def lotes(self) -> list[dict]:
        """Lista de lotes de ingresso (nome, preco, quantidade_disponivel, data_inicio, data_fim)."""
        return self._data.get("meta_vendas", {}).get("lotes", [])

    @property
    def kpis_alvo(self) -> dict:
        """
        Limites de desempenho aceitaveis definidos pelo usuario (cpa_maximo_aceitavel,
        roas_minimo_aceitavel, ctr_minimo_aceitavel, frequencia_maxima_aceitavel).
        Valores zerados/ausentes sao tratados pelos analisadores como "KPI nao definido".
        """
        return self._data.get("kpis_alvo", {})

    @property
    def vendas_manuais(self) -> dict:
        """Secao bruta `vendas_manuais` de config_evento.json (ver propriedades especificas abaixo)."""
        return self._data.get("vendas_manuais", {})

    @property
    def vendas_acumuladas(self) -> int:
        """Total de ingressos vendidos ate agora, preenchido manualmente (sem CSV/API de ticketing)."""
        return self.vendas_manuais.get("vendas_acumuladas", 0)

    @property
    def vendas_hoje(self) -> int:
        return self.vendas_manuais.get("vendas_hoje", 0)

    @property
    def faturamento_acumulado(self) -> float:
        return self.vendas_manuais.get("faturamento_acumulado", 0.0)

    @property
    def ticket_medio(self) -> float:
        """Preco medio configurado manualmente. Usado como fallback quando faturamento/vendas nao permitem calcular um ticket medio real."""
        return self.vendas_manuais.get("ticket_medio", 0.0)

    @property
    def teto_trafego(self) -> float:
        """Limite maximo de investimento em trafego que o usuario esta disposto a gastar (R$), se configurado."""
        return self.vendas_manuais.get("teto_trafego", 0.0)

    @property
    def investimento_acumulado(self) -> float:
        """
        Investimento total ja realizado em ads, informado manualmente. Distinto do
        `resumo_geral.gasto` calculado pela Meta para um periodo especifico — este
        campo e o acumulado total, para comparar com faturamento_acumulado.
        """
        return self.vendas_manuais.get("investimento_acumulado", 0.0)

    @property
    def tem_vendas_manuais(self) -> bool:
        """True se o usuario preencheu pelo menos vendas_acumuladas ou faturamento_acumulado."""
        return bool(self.vendas_acumuladas or self.faturamento_acumulado)

    @property
    def orcamento_total_ads(self) -> float:
        """Orcamento total planejado para investir em ads no evento (secao `orcamento` de config_evento.json)."""
        return self._data.get("orcamento", {}).get("orcamento_total_ads", 0.0)

    @property
    def orcamento_diario_medio(self) -> float:
        return self._data.get("orcamento", {}).get("orcamento_diario_medio", 0.0)

    @classmethod
    def load(cls, path: Path = CONFIG_EVENTO_PATH) -> "EventoConfig":
        """Le e valida `config_evento.json`. Levanta `ConfiguracaoInvalidaError` (nao a excecao nativa crua) se o arquivo estiver ausente ou o JSON for invalido — conforme documentado na propria excecao."""
        try:
            with open(path, "r", encoding="utf-8") as f:
                dados = json.load(f)
        except FileNotFoundError as exc:
            raise ConfiguracaoInvalidaError(f"Arquivo de configuracao do evento nao encontrado: {path}") from exc
        except json.JSONDecodeError as exc:
            raise ConfiguracaoInvalidaError(f"Arquivo de configuracao do evento '{path}' tem JSON invalido: {exc}") from exc
        return cls(dados)


@lru_cache
def get_settings() -> Settings:
    """Retorna a instancia (cacheada) de Settings, lida a partir do `.env`."""
    return Settings()


@lru_cache
def get_evento_config() -> EventoConfig:
    """Retorna a instancia (cacheada) de EventoConfig, lida a partir de `config_evento.json`."""
    return EventoConfig.load()
