"""
Servidor HTTP local do Dashboard Executivo — Etapa 7.6.

Serve reports/index.html em http://localhost:{porta} (nao depende de
file://) e expoe 3 endpoints, todos somente-leitura sobre a Meta (a unica
"escrita" aqui e regenerar o arquivo HTML local — nenhuma chamada de
escrita e feita a API da Meta):

  GET  /api/status     -> JSON com o estado atual (timestamps de ultima
                           coleta/pixel/relatorio/proxima atualizacao, e
                           status de coleta/API/pixel/Purchase/servidor)
  POST /api/atualizar  -> dispara uma nova coleta+recalculo+regeracao em
                           segundo plano; responde 202 se iniciou, 409 se
                           ja havia uma atualizacao em andamento (nunca
                           duas coletas simultaneas — GerenciadorAtualizacao
                           usa um lock para isso)
  GET  /api/dados      -> mesmo snapshot de /api/status (endpoint separado
                           pedido explicitamente, mesma fonte de verdade)

*** Nunca expoe token/credencial em nenhuma resposta — `redigir()` remove
qualquer access_token de mensagens de erro antes delas saírem daqui.
Se uma atualizacao falhar, o ULTIMO arquivo valido gerado continua no ar:
o callback de geracao so e considerado bem-sucedido (e o estado so e
atualizado) se terminar sem excecao — uma falha nunca apaga nem
sobrescreve o ultimo dashboard bom com dado quebrado ou pagina de erro. ***
"""

from __future__ import annotations

import http.server
import json
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

_PADRAO_TOKEN = re.compile(r"(access_token=)[^&\s]+", re.IGNORECASE)


def redigir(texto: str) -> str:
    """Remove qualquer access_token que por acaso apareca em uma mensagem de erro, antes dela ser exposta pela API ou logada."""
    return _PADRAO_TOKEN.sub(r"\1***", texto)


@dataclass
class ResultadoGeracao:
    """O que uma rodada de geracao do dashboard produz — usado pelo GerenciadorAtualizacao para atualizar o estado exposto em /api/status."""

    caminho: Path
    meta_online: bool
    pixel_status: str
    purchase_status: str


@dataclass
class EstadoServidor:
    ultima_coleta_meta: datetime | None = None
    ultima_atualizacao_pixel: datetime | None = None
    ultima_geracao_relatorio: datetime | None = None
    proxima_atualizacao_programada: datetime | None = None
    status_coleta: str = "nunca_executada"  # nunca_executada | em_andamento | ok | erro
    status_api: str = "desconhecido"
    status_pixel: str = "desconhecido"
    status_purchase: str = "desconhecido"
    ultimo_erro: str | None = None

    def to_dict(self) -> dict:
        def _fmt(d: datetime | None) -> str | None:
            return d.isoformat() if d else None

        return {
            "ultima_coleta_meta": _fmt(self.ultima_coleta_meta),
            "ultima_atualizacao_pixel": _fmt(self.ultima_atualizacao_pixel),
            "ultima_geracao_relatorio": _fmt(self.ultima_geracao_relatorio),
            "proxima_atualizacao_programada": _fmt(self.proxima_atualizacao_programada),
            "status_coleta": self.status_coleta,
            "status_api": self.status_api,
            "status_pixel": self.status_pixel,
            "status_purchase": self.status_purchase,
            "ultimo_erro": redigir(self.ultimo_erro) if self.ultimo_erro else None,
            "status_servidor": "ativo",
        }


class GerenciadorAtualizacao:
    """
    Coordena atualizacoes em segundo plano: nunca deixa duas coletas
    rodarem ao mesmo tempo (via `threading.Event`), mantem o estado mais
    recente (protegido por lock) e so considera uma atualizacao bem
    sucedida — e so entao atualiza o estado/arquivo — se `gerar_fn()`
    terminar sem excecao. Uma falha vira `status_coleta="erro"` com o
    motivo (redigido), sem tocar no ultimo dashboard valido no disco.
    """

    def __init__(self, gerar_fn: Callable[[], ResultadoGeracao], intervalo_seg: int):
        self._gerar_fn = gerar_fn
        self._intervalo_seg = intervalo_seg
        self._em_andamento = threading.Event()
        self._lock_estado = threading.Lock()
        self.estado = EstadoServidor()

    def snapshot(self) -> dict:
        with self._lock_estado:
            return self.estado.to_dict()

    def disparar(self) -> bool:
        """Tenta iniciar uma atualizacao em background. Retorna False se ja havia uma em andamento (nunca duas simultaneas)."""
        if self._em_andamento.is_set():
            return False
        self._em_andamento.set()
        with self._lock_estado:
            self.estado.status_coleta = "em_andamento"
        threading.Thread(target=self._executar, daemon=True).start()
        return True

    def _executar(self) -> None:
        try:
            resultado = self._gerar_fn()
            agora = datetime.now()
            with self._lock_estado:
                self.estado.ultima_coleta_meta = agora
                self.estado.ultima_atualizacao_pixel = agora
                self.estado.ultima_geracao_relatorio = agora
                self.estado.proxima_atualizacao_programada = agora + timedelta(seconds=self._intervalo_seg)
                self.estado.status_coleta = "ok"
                self.estado.status_api = "online" if resultado.meta_online else "offline"
                self.estado.status_pixel = "online" if resultado.pixel_status.lower().startswith("ok") else "atencao"
                self.estado.status_purchase = "online" if (resultado.purchase_status or "").lower().startswith("ok") else "atencao"
                self.estado.ultimo_erro = None
        except Exception as exc:  # limite da thread de fundo: nunca deixa morrer, nunca apaga o ultimo dado bom
            with self._lock_estado:
                self.estado.status_coleta = "erro"
                self.estado.ultimo_erro = redigir(str(exc))
        finally:
            self._em_andamento.clear()

    def loop_periodico(self, parar: threading.Event) -> None:
        """Roda em uma thread separada, disparando atualizacoes a cada intervalo ate `parar` ser sinalizado."""
        while not parar.wait(self._intervalo_seg):
            self.disparar()


def criar_handler(pasta: Path, gerenciador: GerenciadorAtualizacao) -> type[http.server.SimpleHTTPRequestHandler]:
    """Cria a classe de handler HTTP, com `pasta`/`gerenciador` fechados por closure (a API do http.server so aceita uma classe, nao uma instancia)."""

    class DashboardHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(pasta), **kwargs)

        def log_message(self, format: str, *args) -> None:  # noqa: A002 - assinatura exigida pela classe-base
            pass  # o CLI ja informa o essencial via Rich console; silencia o log padrao do http.server

        def _responder_json(self, codigo: int, corpo: dict) -> None:
            payload = json.dumps(corpo).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:  # noqa: N802 - nome exigido pela classe-base
            if self.path in ("/api/status", "/api/dados"):
                self._responder_json(200, gerenciador.snapshot())
                return
            super().do_GET()

        def do_POST(self) -> None:  # noqa: N802 - nome exigido pela classe-base
            if self.path == "/api/atualizar":
                iniciou = gerenciador.disparar()
                self._responder_json(202 if iniciou else 409, {"status": "iniciado" if iniciou else "ja_em_andamento"})
                return
            self._responder_json(404, {"erro": "rota nao encontrada"})

    return DashboardHandler


def montar_servidor(pasta: Path, gerenciador: GerenciadorAtualizacao, porta: int) -> http.server.ThreadingHTTPServer:
    handler = criar_handler(pasta, gerenciador)
    return http.server.ThreadingHTTPServer(("127.0.0.1", porta), handler)
