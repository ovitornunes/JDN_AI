"""
Testes do servidor HTTP local do Dashboard Executivo (Etapa 7.6).

Cobre: redacao de token em mensagens de erro, o gerenciador de atualizacao
(nunca duas coletas simultaneas, estado nunca regride ao ultimo dado bom
apos uma falha), e uma verificacao HTTP de ponta a ponta (status/atualizar/
dados) contra um servidor real em uma porta efemera — sem chamar a Meta de
verdade em nenhum momento.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from jdn_ai_manager.server.dashboard_server import (
    EstadoServidor,
    GerenciadorAtualizacao,
    ResultadoGeracao,
    montar_servidor,
    redigir,
)


def test_exportado_pelo_pacote():
    """Regressao: main.py importa esses nomes de `jdn_ai_manager.server` (o pacote), nao so do submodulo — o __init__.py precisa reexportar tudo que main.py usa."""
    from jdn_ai_manager.server import GerenciadorAtualizacao as GA, ResultadoGeracao as RG, montar_servidor as ms

    assert GA is GerenciadorAtualizacao
    assert RG is ResultadoGeracao
    assert ms is montar_servidor


class TestRedigir:
    def test_remove_access_token_da_mensagem(self):
        texto = "Falha ao chamar https://graph.facebook.com/v19.0/act_123/insights?access_token=EAABsbCS1234567890&fields=spend"
        resultado = redigir(texto)
        assert "EAABsbCS1234567890" not in resultado
        assert "access_token=***" in resultado

    def test_texto_sem_token_fica_igual(self):
        texto = "Erro generico de rede."
        assert redigir(texto) == texto


class TestEstadoServidor:
    def test_to_dict_sem_dados_ainda(self):
        estado = EstadoServidor()
        d = estado.to_dict()
        assert d["status_coleta"] == "nunca_executada"
        assert d["ultima_coleta_meta"] is None
        assert d["status_servidor"] == "ativo"

    def test_to_dict_redige_ultimo_erro(self):
        estado = EstadoServidor(status_coleta="erro", ultimo_erro="falhou em ...?access_token=SECRETO123")
        d = estado.to_dict()
        assert "SECRETO123" not in d["ultimo_erro"]


class TestGerenciadorAtualizacao:
    def test_disparar_atualiza_estado_para_ok(self):
        chamado = []

        def gerar():
            chamado.append(1)
            return ResultadoGeracao(caminho=Path("x.html"), meta_online=True, pixel_status="OK — disparo recente.", purchase_status="OK — conversoes sendo registradas.")

        gm = GerenciadorAtualizacao(gerar, intervalo_seg=60)
        assert gm.disparar() is True
        # a atualizacao roda em thread separada — espera terminar (curto, com folga)
        for _ in range(50):
            if gm.snapshot()["status_coleta"] != "em_andamento":
                break
            time.sleep(0.02)
        estado = gm.snapshot()
        assert estado["status_coleta"] == "ok"
        assert estado["status_api"] == "online"
        assert estado["status_pixel"] == "online"
        assert estado["status_purchase"] == "online"
        assert estado["ultima_coleta_meta"] is not None
        assert estado["proxima_atualizacao_programada"] is not None
        assert len(chamado) == 1

    def test_nao_permite_duas_atualizacoes_simultaneas(self):
        liberar = threading.Event()

        def gerar_lento():
            liberar.wait(timeout=2)
            return ResultadoGeracao(caminho=Path("x.html"), meta_online=True, pixel_status="OK", purchase_status="OK")

        gm = GerenciadorAtualizacao(gerar_lento, intervalo_seg=60)
        assert gm.disparar() is True
        assert gm.disparar() is False  # segunda tentativa enquanto a primeira ainda roda
        liberar.set()

    def test_falha_marca_status_erro_e_redige_mensagem(self):
        def gerar_com_falha():
            raise RuntimeError("timeout ao chamar a Meta com access_token=TOKENSECRETO")

        gm = GerenciadorAtualizacao(gerar_com_falha, intervalo_seg=60)
        gm.disparar()
        for _ in range(50):
            if gm.snapshot()["status_coleta"] != "em_andamento":
                break
            time.sleep(0.02)
        estado = gm.snapshot()
        assert estado["status_coleta"] == "erro"
        assert "TOKENSECRETO" not in estado["ultimo_erro"]

    def test_falha_nao_apaga_estado_de_sucesso_anterior(self):
        """Uma falha muda status_coleta para 'erro', mas os timestamps da ultima coleta BOA continuam la (nunca regride para None)."""
        resultados = [
            ResultadoGeracao(caminho=Path("x.html"), meta_online=True, pixel_status="OK", purchase_status="OK"),
            RuntimeError("falha passageira"),
        ]

        def gerar():
            r = resultados.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

        gm = GerenciadorAtualizacao(gerar, intervalo_seg=60)
        gm.disparar()
        for _ in range(50):
            if gm.snapshot()["status_coleta"] != "em_andamento":
                break
            time.sleep(0.02)
        timestamp_bom = gm.snapshot()["ultima_coleta_meta"]
        assert timestamp_bom is not None

        gm.disparar()
        for _ in range(50):
            if gm.snapshot()["status_coleta"] != "em_andamento":
                break
            time.sleep(0.02)
        estado_final = gm.snapshot()
        assert estado_final["status_coleta"] == "erro"
        assert estado_final["ultima_coleta_meta"] == timestamp_bom  # nao foi apagado pela falha


class TestServidorHttp:
    def test_status_atualizar_e_dados_end_to_end(self, tmp_path):
        (tmp_path / "index.html").write_text("<html>dashboard falso</html>", encoding="utf-8")

        def gerar():
            return ResultadoGeracao(caminho=tmp_path / "index.html", meta_online=True, pixel_status="OK", purchase_status="OK")

        gm = GerenciadorAtualizacao(gerar, intervalo_seg=60)
        httpd = montar_servidor(tmp_path, gm, porta=0)  # porta 0 = o SO escolhe uma porta livre
        porta = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{porta}"

            with urllib.request.urlopen(f"{base}/") as resp:
                assert resp.status == 200
                assert b"dashboard falso" in resp.read()

            with urllib.request.urlopen(f"{base}/api/status") as resp:
                estado = json.loads(resp.read())
                assert estado["status_coleta"] == "nunca_executada"

            req = urllib.request.Request(f"{base}/api/atualizar", method="POST", data=b"")
            with urllib.request.urlopen(req) as resp:
                assert resp.status == 202
                assert json.loads(resp.read())["status"] == "iniciado"

            for _ in range(50):
                with urllib.request.urlopen(f"{base}/api/dados") as resp:
                    estado = json.loads(resp.read())
                if estado["status_coleta"] != "em_andamento":
                    break
                time.sleep(0.02)
            assert estado["status_coleta"] == "ok"
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_rota_desconhecida_retorna_404(self, tmp_path):
        (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")
        gm = GerenciadorAtualizacao(lambda: ResultadoGeracao(caminho=tmp_path / "index.html", meta_online=True, pixel_status="OK", purchase_status="OK"), intervalo_seg=60)
        httpd = montar_servidor(tmp_path, gm, porta=0)
        porta = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{porta}"
            req = urllib.request.Request(f"{base}/api/rota-que-nao-existe", method="POST", data=b"")
            try:
                urllib.request.urlopen(req)
                assert False, "esperava HTTPError 404"
            except urllib.error.HTTPError as exc:
                assert exc.code == 404
        finally:
            httpd.shutdown()
            httpd.server_close()
