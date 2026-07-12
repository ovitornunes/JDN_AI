"""
Testes do rastreamento de vendas (Etapa 5).

Todos os dados aqui sao sinteticos (CSV escrito em arquivo temporario) —
nenhum teste depende de rede ou de uma plataforma de ticketing real.
"""

from __future__ import annotations

from datetime import date

import pytest

from jdn_ai_manager.core.models import Venda
from jdn_ai_manager.sales.exceptions import VendaImportError
from jdn_ai_manager.sales.importers.csv_importer import importar_csv
from jdn_ai_manager.sales.sales_tracker import SalesTracker
from jdn_ai_manager.sales.storage import VendasStore

CSV_VALIDO = """id,data,quantidade,valor,lote,origem
1,10/06/2026,2,150.00,1 Lote,instagram
2,11/06/2026,1,1234.56,2 Lote,facebook
3,11/06/2026,3,225.00,,site
"""

# Separador ";" (comum em exports BR) para poder usar virgula como separador decimal
# sem ambiguidade com o separador de colunas.
CSV_FORMATO_BR = """id;data;quantidade;valor;lote;origem
1;10/06/2026;2;1.234,56;1 Lote;instagram
"""


class TestImportarCsv:
    def test_importa_e_mapeia_colunas_com_aliases(self, tmp_path):
        caminho = tmp_path / "vendas.csv"
        caminho.write_text(CSV_VALIDO, encoding="utf-8")

        vendas = importar_csv(caminho)

        assert len(vendas) == 3
        assert vendas[0].id == "1"
        assert vendas[0].quantidade_ingressos == 2
        assert vendas[0].valor_total == 150.0
        assert vendas[0].lote == "1 Lote"
        assert vendas[0].data_hora.date() == date(2026, 6, 10)

    def test_formato_brasileiro_de_valor(self, tmp_path):
        caminho = tmp_path / "vendas_br.csv"
        caminho.write_text(CSV_FORMATO_BR, encoding="utf-8")

        vendas = importar_csv(caminho, separador=";")

        assert vendas[0].valor_total == 1234.56

    def test_lote_ausente_vira_none(self, tmp_path):
        caminho = tmp_path / "vendas.csv"
        caminho.write_text(CSV_VALIDO, encoding="utf-8")

        vendas = importar_csv(caminho)

        assert vendas[2].lote is None

    def test_arquivo_inexistente_levanta_erro(self, tmp_path):
        with pytest.raises(VendaImportError):
            importar_csv(tmp_path / "nao_existe.csv")

    def test_coluna_obrigatoria_ausente_levanta_erro(self, tmp_path):
        caminho = tmp_path / "vendas_incompletas.csv"
        caminho.write_text("id,data\n1,10/06/2026\n", encoding="utf-8")

        with pytest.raises(VendaImportError):
            importar_csv(caminho)

    def test_quantidade_no_formato_br_completo_nao_quebra_nem_e_truncada(self, tmp_path):
        """Regressao: `int(float(qtd.replace(",", ".")))` so trocava a virgula — "1.234,00" (BR, milhar+decimal) virava "1.234.00", que `float()` rejeita (ValueError, importacao falhava inteira em vez de ler 1234)."""
        caminho = tmp_path / "vendas_qtd_br.csv"
        caminho.write_text("id,data,quantidade,valor\n1,10/06/2026,\"1.234,00\",150.00\n", encoding="utf-8")

        vendas = importar_csv(caminho)

        assert vendas[0].quantidade_ingressos == 1234

    def test_valor_formato_us_com_separador_de_milhar_nao_e_corrompido(self, tmp_path):
        """Regressao: "1,234.56" (US, milhar+decimal) virava 1.23456 em vez de 1234.56 quando o parser assumia sempre BR."""
        caminho = tmp_path / "vendas_valor_us.csv"
        caminho.write_text('id,data,quantidade,valor\n1,10/06/2026,2,"1,234.56"\n', encoding="utf-8")

        vendas = importar_csv(caminho)

        assert vendas[0].valor_total == pytest.approx(1234.56)

    def test_id_fallback_nao_colide_entre_arquivos_diferentes(self, tmp_path):
        """Regressao: sem coluna id, o fallback usava o indice do DataFrame ("0","1",...) — duas importacoes de arquivos DIFERENTES colidiam no mesmo id e uma sobrescrevia a outra na mesclagem."""
        csv1 = tmp_path / "vendas1.csv"
        csv1.write_text("data,quantidade,valor\n10/06/2026,2,150.00\n", encoding="utf-8")
        csv2 = tmp_path / "vendas2.csv"
        csv2.write_text("data,quantidade,valor\n11/06/2026,5,500.00\n", encoding="utf-8")

        vendas1 = importar_csv(csv1)
        vendas2 = importar_csv(csv2)
        assert vendas1[0].id != vendas2[0].id

        store = VendasStore(base_dir=tmp_path / "store")
        store.mesclar(vendas1)
        consolidado = store.mesclar(vendas2)
        assert len(consolidado) == 2

    def test_id_fallback_e_deterministico_na_reimportacao_do_mesmo_arquivo(self, tmp_path):
        """Reimportar o MESMO arquivo deve gerar os mesmos ids (dedupe correto via VendasStore.mesclar)."""
        caminho = tmp_path / "vendas.csv"
        caminho.write_text("data,quantidade,valor\n10/06/2026,2,150.00\n11/06/2026,1,50.00\n", encoding="utf-8")

        primeira = importar_csv(caminho)
        segunda = importar_csv(caminho)

        assert [v.id for v in primeira] == [v.id for v in segunda]


class TestSalesTracker:
    def _vendas(self) -> list[Venda]:
        return [
            Venda(id="1", data_hora="2026-06-10T10:00:00", quantidade_ingressos=2, valor_total=150.0, lote="1 Lote", origem="instagram"),
            Venda(id="2", data_hora="2026-06-11T10:00:00", quantidade_ingressos=1, valor_total=1234.56, lote="2 Lote", origem="facebook"),
            Venda(id="3", data_hora="2026-06-11T15:00:00", quantidade_ingressos=3, valor_total=225.0, lote=None, origem="site"),
        ]

    def test_totais(self):
        tracker = SalesTracker(self._vendas())
        assert tracker.total_ingressos_vendidos() == 6
        assert tracker.total_arrecadado() == pytest.approx(1609.56)

    def test_por_lote_agrupa_sem_lote(self):
        tracker = SalesTracker(self._vendas())
        grupos = {g.chave: g for g in tracker.por_lote()}
        assert grupos["1 Lote"].quantidade_ingressos == 2
        assert grupos["sem_lote"].quantidade_ingressos == 3

    def test_por_dia_agrupa_e_ordena(self):
        tracker = SalesTracker(self._vendas())
        grupos = tracker.por_dia()
        assert [g.chave for g in grupos] == ["2026-06-10", "2026-06-11"]
        assert grupos[1].quantidade_ingressos == 4  # vendas 2 e 3, ambas em 11/06

    def test_por_origem(self):
        tracker = SalesTracker(self._vendas())
        grupos = {g.chave: g for g in tracker.por_origem()}
        assert grupos["instagram"].quantidade_ingressos == 2
        assert grupos["facebook"].valor_total == pytest.approx(1234.56)

    def test_progresso_meta(self):
        tracker = SalesTracker(self._vendas())
        progresso = tracker.progresso_meta(meta_ingressos=10)
        assert progresso.vendidos == 6
        assert progresso.faltam == 4
        assert progresso.percentual == pytest.approx(60.0)

    def test_progresso_meta_ja_atingida_nao_fica_negativo(self):
        tracker = SalesTracker(self._vendas())
        progresso = tracker.progresso_meta(meta_ingressos=3)
        assert progresso.faltam == 0


class TestVendasStore:
    def test_salvar_e_carregar(self, tmp_path):
        store = VendasStore(base_dir=tmp_path)
        vendas = [Venda(id="1", data_hora="2026-06-10T10:00:00", quantidade_ingressos=2, valor_total=150.0)]

        store.salvar(vendas)
        carregado = store.carregar()

        assert len(carregado) == 1
        assert carregado[0].id == "1"

    def test_carregar_sem_arquivo_retorna_vazio(self, tmp_path):
        store = VendasStore(base_dir=tmp_path)
        assert store.carregar() == []

    def test_mesclar_deduplica_por_id(self, tmp_path):
        store = VendasStore(base_dir=tmp_path)
        store.salvar([Venda(id="1", data_hora="2026-06-10T10:00:00", quantidade_ingressos=2, valor_total=150.0)])

        resultado = store.mesclar([
            Venda(id="1", data_hora="2026-06-10T10:00:00", quantidade_ingressos=99, valor_total=999.0),  # atualiza
            Venda(id="2", data_hora="2026-06-11T10:00:00", quantidade_ingressos=1, valor_total=50.0),  # novo
        ])

        assert len(resultado) == 2
        por_id = {v.id: v for v in resultado}
        assert por_id["1"].quantidade_ingressos == 99
        assert por_id["2"].quantidade_ingressos == 1
