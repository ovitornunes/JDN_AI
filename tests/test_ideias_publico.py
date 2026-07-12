"""
Testes da Central de Ideias de Publicos e Interesses (Etapa 8.2).

Sem rede real — o cliente Meta e um dublê (stub) simples. Cobre: interesse
confirmado vs nao encontrado (nunca afirma existencia sem confirmar),
persistencia em disco (salvar/carregar), e que uma falha de API em um termo
nao derruba a pesquisa inteira.
"""

from __future__ import annotations

from jdn_ai_manager.integrations.meta_ads.exceptions import MetaAdsError
from jdn_ai_manager.integrations.meta_ads.interests import InteresseEncontrado
from jdn_ai_manager.recommendations.ideias_publico import (
    CATALOGO_TIPOS_PUBLICO,
    carregar_catalogo,
    montar_catalogo_ideias,
    pesquisar_interesses_evento,
    salvar_catalogo,
)


class _ClienteStub:
    """Dublê de MetaAdsClient — devolve resultados fixos ou levanta erro, sem rede."""

    def __init__(self, respostas: dict[str, list[InteresseEncontrado]], termos_com_erro: set[str] | None = None):
        self._respostas = respostas
        self._termos_com_erro = termos_com_erro or set()

    def buscar_interesses(self, termo: str, limit: int = 5) -> list[InteresseEncontrado]:
        if termo in self._termos_com_erro:
            raise MetaAdsError("falha simulada")
        return self._respostas.get(termo, [])


class TestPesquisarInteressesEvento:
    def test_termo_confirmado_marca_encontrado_com_dados_reais(self):
        cliente = _ClienteStub({"Pagode": [InteresseEncontrado(id="1", nome="Pagode", tamanho_audiencia_min=100, tamanho_audiencia_max=200, caminho=["Interesses"])]})
        resultado = pesquisar_interesses_evento(cliente, termos_extra={"Teste": ["Pagode"]})
        sugestao = resultado["Teste"][0]
        assert sugestao.encontrado is True
        assert sugestao.id == "1"
        assert "Confirmado" in sugestao.nota

    def test_termo_nao_encontrado_nunca_afirma_existencia(self):
        cliente = _ClienteStub({})
        resultado = pesquisar_interesses_evento(cliente, termos_extra={"Teste": ["TermoInventado"]})
        sugestao = resultado["Teste"][0]
        assert sugestao.encontrado is False
        assert sugestao.id is None
        assert "Nao encontrado" in sugestao.nota
        assert "confirmar no gerenciador de anuncios" in sugestao.nota.lower()

    def test_falha_de_api_em_um_termo_nao_derruba_a_pesquisa_inteira(self):
        cliente = _ClienteStub({"Samba": [InteresseEncontrado(id="2", nome="Samba")]}, termos_com_erro={"Pagode"})
        resultado = pesquisar_interesses_evento(cliente, termos_extra={"Teste": ["Pagode", "Samba"]})
        assert resultado["Teste"][0].encontrado is False  # Pagode falhou -> tratado como nao encontrado
        assert resultado["Teste"][1].encontrado is True  # Samba funcionou normalmente

    def test_catalogo_padrao_de_musica_e_pesquisado(self):
        cliente = _ClienteStub({})
        resultado = pesquisar_interesses_evento(cliente)
        assert "Musica" in resultado
        assert len(resultado["Musica"]) == 10


class TestMontarESalvarCatalogo:
    def test_montar_catalogo_inclui_tipos_de_publico(self):
        cliente = _ClienteStub({})
        catalogo = montar_catalogo_ideias(cliente)
        assert catalogo.tipos_publico == CATALOGO_TIPOS_PUBLICO
        assert len(catalogo.tipos_publico) >= 15

    def test_salvar_e_carregar_preserva_dados(self, tmp_path):
        cliente = _ClienteStub({"Pagode": [InteresseEncontrado(id="1", nome="Pagode", tamanho_audiencia_min=100, tamanho_audiencia_max=200)]})
        catalogo = montar_catalogo_ideias(cliente, termos_extra={"Teste": ["Pagode"]})
        destino = tmp_path / "ideias.json"
        salvar_catalogo(catalogo, destino)

        recarregado = carregar_catalogo(destino)
        assert recarregado is not None
        assert recarregado.interesses_por_categoria["Teste"][0].nome_confirmado == "Pagode"
        assert len(recarregado.tipos_publico) == len(CATALOGO_TIPOS_PUBLICO)

    def test_carregar_sem_arquivo_retorna_none(self, tmp_path):
        assert carregar_catalogo(tmp_path / "nao_existe.json") is None
