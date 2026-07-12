"""
Testes de estrutura basica (Etapa 1).

Verificam apenas que a estrutura do projeto e os modelos de dominio
carregam corretamente. Os testes especificos da integracao com a Meta Ads
API (Etapa 2), todos com HTTP simulado, estao em `test_meta_ads_integration.py`.
"""

from jdn_ai_manager.config import get_evento_config, get_settings
from jdn_ai_manager.config.settings import EventoConfig
from jdn_ai_manager.core.exceptions import ConfiguracaoInvalidaError
from jdn_ai_manager.core.models import Campanha
from jdn_ai_manager.integrations.meta_ads import MetaAdsClient

import pytest


def test_settings_carregam_com_valores_padrao():
    settings = get_settings()
    assert settings.app_env in {"development", "production", "test"}


def test_evento_config_carrega_do_json():
    evento = get_evento_config()
    assert "nome" in evento.raw.get("evento", {})


def test_modelo_campanha_calcula_gasto_total_zero_sem_conjuntos():
    campanha = Campanha(id="1", nome="Campanha Teste")
    assert campanha.gasto_total == 0.0


def test_meta_ads_client_exige_env_preenchido():
    """Sem META_ACCESS_TOKEN/META_AD_ACCOUNT_ID no .env, o client deve recusar-se a ser criado."""
    settings = get_settings()
    if settings.has_meta_credentials():
        pytest.skip(".env ja preenchido nesta maquina — validacao de ausencia de credenciais nao se aplica.")
    with pytest.raises(ConfiguracaoInvalidaError):
        MetaAdsClient()


def test_evento_config_arquivo_ausente_levanta_erro_de_dominio(tmp_path):
    """Regressao: antes propagava FileNotFoundError cru, nao a ConfiguracaoInvalidaError prometida no docstring da propria excecao."""
    with pytest.raises(ConfiguracaoInvalidaError):
        EventoConfig.load(tmp_path / "nao_existe.json")


def test_evento_config_json_invalido_levanta_erro_de_dominio(tmp_path):
    """Regressao: antes propagava json.JSONDecodeError cru, nao a ConfiguracaoInvalidaError prometida no docstring da propria excecao."""
    caminho = tmp_path / "config_evento.json"
    caminho.write_text("{isso nao e json valido", encoding="utf-8")
    with pytest.raises(ConfiguracaoInvalidaError):
        EventoConfig.load(caminho)
