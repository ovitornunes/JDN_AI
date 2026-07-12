"""Testes do aprendizado continuo entre testes (Etapa 8.3). Sem rede — so leitura/escrita local em disco."""

from __future__ import annotations

from jdn_ai_manager.recommendations.aprendizado import (
    Aprendizado,
    carregar_aprendizados,
    registrar_aprendizado,
    resumo_aprendizados_recentes,
)


class TestRegistrarECarregarAprendizados:
    def test_sem_arquivo_retorna_lista_vazia(self, tmp_path):
        assert carregar_aprendizados(tmp_path / "nao_existe.json") == []

    def test_registrar_e_carregar_preserva_dados(self, tmp_path):
        destino = tmp_path / "aprendizados.json"
        a = Aprendizado(data="2026-07-12", titulo="Teste lookalike 1%", o_que_funcionou="CPA caiu 30%", o_que_nao_funcionou="CTR sem mudanca", melhor_publico="Lookalike 1%")
        registrar_aprendizado(a, destino)

        carregados = carregar_aprendizados(destino)
        assert len(carregados) == 1
        assert carregados[0].melhor_publico == "Lookalike 1%"

    def test_registrar_acrescenta_sem_apagar_anteriores(self, tmp_path):
        destino = tmp_path / "aprendizados.json"
        registrar_aprendizado(Aprendizado(data="2026-07-10", titulo="A", o_que_funcionou="x", o_que_nao_funcionou="y"), destino)
        registrar_aprendizado(Aprendizado(data="2026-07-12", titulo="B", o_que_funcionou="x2", o_que_nao_funcionou="y2"), destino)

        carregados = carregar_aprendizados(destino)
        assert len(carregados) == 2
        assert carregados[0].titulo == "A"
        assert carregados[1].titulo == "B"


class TestResumoAprendizadosRecentes:
    def test_formata_linhas_mais_recentes_primeiro(self):
        aprendizados = [
            Aprendizado(data="2026-07-10", titulo="A", o_que_funcionou="funcionou A", o_que_nao_funcionou="n"),
            Aprendizado(data="2026-07-12", titulo="B", o_que_funcionou="funcionou B", o_que_nao_funcionou="n", melhor_criativo="Video X"),
        ]
        linhas = resumo_aprendizados_recentes(aprendizados)
        assert linhas[0].startswith("B:")
        assert "Video X" in linhas[0]
        assert linhas[1].startswith("A:")

    def test_lista_vazia_retorna_lista_vazia(self):
        assert resumo_aprendizados_recentes([]) == []
