"""
Testes da integracao Meta Ads (Etapa 2).

Nenhum destes testes faz uma chamada real a Meta Graph API — todas as
respostas HTTP sao simuladas com a biblioteca `responses`. O objetivo e
validar paginacao, tratamento de erros e mapeamento de dados sem depender
de credenciais reais, de rede, ou de qualquer .env preenchido.
"""

from __future__ import annotations

import pytest
import responses

from jdn_ai_manager.config.settings import Settings
from jdn_ai_manager.core.exceptions import ConfiguracaoInvalidaError
from jdn_ai_manager.core.models import StatusEntidade
from jdn_ai_manager.integrations.meta_ads.client import MetaAdsClient
from jdn_ai_manager.integrations.meta_ads.exceptions import MetaAuthError, MetaRateLimitError
from jdn_ai_manager.integrations.meta_ads.history import LocalHistoryStore
from jdn_ai_manager.integrations.meta_ads.http_client import MetaGraphHTTPClient
from jdn_ai_manager.integrations.meta_ads.interests import InterestsService
from jdn_ai_manager.integrations.meta_ads.mappers import criativo_from_raw, mapear_status, parse_datetime_meta, publico_from_targeting
from jdn_ai_manager.integrations.meta_ads.pagination import Paginator

GRAPH_BASE = "https://graph.facebook.com/v19.0"


def _http_client() -> MetaGraphHTTPClient:
    return MetaGraphHTTPClient(
        access_token="token-de-teste", api_version="v19.0", max_retries=2, backoff_base_seconds=0
    )


class TestValidacaoConfiguracao:
    def test_client_recusa_criar_sem_credenciais(self):
        settings = Settings(_env_file=None, META_ACCESS_TOKEN="", META_AD_ACCOUNT_ID="")
        with pytest.raises(ConfiguracaoInvalidaError):
            MetaAdsClient._validar_configuracao(settings)

    def test_client_aceita_com_credenciais_preenchidas(self):
        settings = Settings(_env_file=None, META_ACCESS_TOKEN="abc", META_AD_ACCOUNT_ID="act_123")
        MetaAdsClient._validar_configuracao(settings)  # nao deve levantar excecao


class TestInterestsService:
    @responses.activate
    def test_buscar_retorna_interesses_confirmados_com_tamanho_de_audiencia(self):
        responses.add(
            responses.GET,
            f"{GRAPH_BASE}/search",
            json={"data": [
                {"id": "6003447997477", "name": "Pagode", "audience_size_lower_bound": 22786445, "audience_size_upper_bound": 26796860, "path": ["Interesses", "Outros interesses", "Pagode"]},
            ]},
            status=200,
        )
        resultado = InterestsService(_http_client()).buscar("Pagode")
        assert len(resultado) == 1
        assert resultado[0].id == "6003447997477"
        assert resultado[0].nome == "Pagode"
        assert resultado[0].tamanho_audiencia_min == 22786445

    @responses.activate
    def test_buscar_sem_resultado_retorna_lista_vazia_nao_erro(self):
        responses.add(responses.GET, f"{GRAPH_BASE}/search", json={"data": []}, status=200)
        resultado = InterestsService(_http_client()).buscar("TermoQueNaoExisteDeVerdade123")
        assert resultado == []


class TestPaginacao:
    @responses.activate
    def test_paginator_segue_next_ate_esgotar(self):
        responses.add(
            responses.GET,
            f"{GRAPH_BASE}/act_123/campaigns",
            json={
                "data": [{"id": "1"}, {"id": "2"}],
                "paging": {"next": f"{GRAPH_BASE}/act_123/campaigns?after=cursor2"},
            },
            status=200,
        )
        responses.add(
            responses.GET,
            f"{GRAPH_BASE}/act_123/campaigns",
            json={"data": [{"id": "3"}], "paging": {}},
            status=200,
        )

        paginator = Paginator(_http_client())
        itens = paginator.listar_todos("act_123/campaigns", {"fields": "id"})

        assert [i["id"] for i in itens] == ["1", "2", "3"]


class TestTratamentoDeErros:
    @responses.activate
    def test_token_invalido_levanta_meta_auth_error(self):
        responses.add(
            responses.GET,
            f"{GRAPH_BASE}/act_123",
            json={"error": {"message": "Invalid OAuth access token", "code": 190}},
            status=401,
        )
        with pytest.raises(MetaAuthError):
            _http_client().get("act_123", {"fields": "id"})

    @responses.activate
    def test_rate_limit_tenta_novamente_e_depois_sucede(self):
        responses.add(
            responses.GET,
            f"{GRAPH_BASE}/act_123",
            json={"error": {"message": "User request limit reached", "code": 17}},
            status=400,
        )
        responses.add(
            responses.GET,
            f"{GRAPH_BASE}/act_123",
            json={"id": "123", "name": "Conta Teste"},
            status=200,
        )
        resultado = _http_client().get("act_123", {"fields": "id,name"})
        assert resultado["name"] == "Conta Teste"

    @responses.activate
    def test_rate_limit_persistente_levanta_apos_esgotar_tentativas(self):
        for _ in range(2):
            responses.add(
                responses.GET,
                f"{GRAPH_BASE}/act_123",
                json={"error": {"message": "User request limit reached", "code": 17}},
                status=400,
            )
        with pytest.raises(MetaRateLimitError):
            _http_client().get("act_123", {"fields": "id"})


class TestMappers:
    def test_mapear_status_conhecido(self):
        assert mapear_status("ACTIVE") == StatusEntidade.ATIVO
        assert mapear_status("PAUSED") == StatusEntidade.PAUSADO
        assert mapear_status("ARCHIVED") == StatusEntidade.ENCERRADO

    def test_mapear_status_desconhecido(self):
        assert mapear_status("ALGO_NOVO") == StatusEntidade.DESCONHECIDO
        assert mapear_status(None) == StatusEntidade.DESCONHECIDO

    def test_parse_datetime_meta(self):
        dt = parse_datetime_meta("2026-01-01T10:00:00-0300")
        assert dt is not None
        assert (dt.year, dt.month, dt.day) == (2026, 1, 1)

    def test_publico_from_targeting_detecta_lookalike_pelo_nome(self):
        targeting = {"custom_audiences": [{"id": "1", "name": "Semelhante (BR, 1%) - RMKT JDN"}], "age_min": 18, "age_max": 65}
        publico = publico_from_targeting("as1", targeting)
        assert publico.tipo == "Lookalike"
        assert publico.nome == "Semelhante (BR, 1%) - RMKT JDN"
        assert publico.publicos_personalizados == ["Semelhante (BR, 1%) - RMKT JDN"]

    def test_publico_from_targeting_detecta_remarketing_custom(self):
        targeting = {"custom_audiences": [{"id": "1", "name": "RMKT LISTA"}]}
        publico = publico_from_targeting("as1", targeting)
        assert publico.tipo == "Remarketing / Publico personalizado"
        assert publico.nome == "RMKT LISTA"

    def test_publico_from_targeting_detecta_interesses(self):
        targeting = {"flexible_spec": [{"interests": [{"id": "1", "name": "Samba"}, {"id": "2", "name": "Pagode"}]}]}
        publico = publico_from_targeting("as1", targeting)
        assert publico.tipo == "Interesses"
        assert "Samba" in publico.nome and "Pagode" in publico.nome

    def test_publico_from_targeting_detecta_amplo_advantage(self):
        targeting = {"targeting_automation": {"advantage_audience": 1}, "age_min": 18}
        publico = publico_from_targeting("as1", targeting)
        assert publico.tipo == "Amplo / Advantage+"
        assert publico.nome == "Segmentacao do conjunto as1"

    def test_publico_from_targeting_captura_exclusoes(self):
        targeting = {"excluded_custom_audiences": [{"id": "1", "name": "RMKT JDN"}], "flexible_spec": [{"interests": [{"id": "1", "name": "Samba"}]}]}
        publico = publico_from_targeting("as1", targeting)
        assert publico.exclusoes == ["RMKT JDN"]

    def test_criativo_from_raw_usa_thumbnail_quando_sem_image_url(self):
        raw = {"id": "cr1", "name": "Video Top", "object_type": "VIDEO", "thumbnail_url": "https://example.com/thumb.jpg"}
        criativo = criativo_from_raw(raw)
        assert criativo.url_preview == "https://example.com/thumb.jpg"

    def test_criativo_from_raw_prefere_image_url_sobre_thumbnail(self):
        raw = {"id": "cr1", "name": "Post", "object_type": "PHOTO", "image_url": "https://example.com/full.jpg", "thumbnail_url": "https://example.com/thumb.jpg"}
        criativo = criativo_from_raw(raw)
        assert criativo.url_preview == "https://example.com/full.jpg"


class TestHistoricoLocal:
    def test_salvar_e_carregar_ultimo(self, tmp_path):
        store = LocalHistoryStore(base_dir=tmp_path)
        store.salvar("campanhas", [{"id": "1"}], timestamp="20260101_000000")
        store.salvar("campanhas", [{"id": "2"}], timestamp="20260101_010000")

        assert store.carregar_ultimo("campanhas") == [{"id": "2"}]
        assert len(store.listar_snapshots("campanhas")) == 2
