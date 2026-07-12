"""
Importador de vendas a partir de arquivo CSV.

Nao existe integracao automatica com nenhuma plataforma de ticketing nesta
etapa — a entrada de dados e manual, por arquivo (ex.: export da Clube do
Ingresso, ou planilha preenchida a mao). Uma integracao via API com a
plataforma de ticketing, quando autorizada, seguira o mesmo padrao
"somente leitura" usado na integracao com a Meta.

O importador tolera variacoes comuns de nome de coluna (case-insensitive) e
de formato de numero/data, para reduzir o quanto o CSV precisa ser ajustado
manualmente antes de importar.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from jdn_ai_manager.core.models import Venda
from jdn_ai_manager.sales.exceptions import VendaImportError

# Nomes de coluna aceitos (case-insensitive) para cada campo de `Venda`.
_ALIASES: dict[str, list[str]] = {
    "id": ["id", "codigo", "codigo_pedido", "pedido", "numero_pedido", "order_id"],
    "data_hora": ["data_hora", "data", "data_venda", "datetime", "date", "data_compra"],
    "quantidade_ingressos": ["quantidade_ingressos", "quantidade", "qtd", "qtd_ingressos", "ingressos"],
    "valor_total": ["valor_total", "valor", "total", "preco_total", "amount"],
    "lote": ["lote", "lot", "tier"],
    "origem": ["origem", "canal", "channel", "source"],
}

_CAMPOS_OBRIGATORIOS = ["data_hora", "quantidade_ingressos", "valor_total"]


def _resolver_colunas(colunas_arquivo: list[str]) -> dict[str, str]:
    """Mapeia cada campo esperado de `Venda` para o nome real da coluna no CSV."""
    normalizadas = {str(c).strip().lower(): c for c in colunas_arquivo}
    mapeamento = {}
    for campo, alternativas in _ALIASES.items():
        for alternativa in alternativas:
            if alternativa in normalizadas:
                mapeamento[campo] = normalizadas[alternativa]
                break
    return mapeamento


def _parse_valor(texto: str) -> float:
    """
    Converte um valor numerico em texto (formato BR "1.234,56" ou US "1234.56",
    com ou sem separador de milhar) para float.

    Quando o texto tem os dois separadores, o decimal e o que aparece por
    ULTIMO ("1.234,56" BR -> ',' por ultimo; "1,234.56" US -> '.' por ultimo)
    — o outro e o separador de milhar e e descartado. Assumir sempre BR nesse
    caso (comportamento anterior) corrompia valores US com milhar (ex.:
    "1,234.56" virava "1.23456" em vez de 1234.56).
    """
    texto = texto.strip().replace("R$", "").replace(" ", "")
    if not texto:
        return 0.0
    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")
    return float(texto)


def _gerar_id_fallback(linha: "pd.Series", mapeamento: dict[str, str], indice: int) -> str:
    """
    Gera um id deterministico quando a coluna id esta ausente/vazia, a partir
    do CONTEUDO da propria linha (nao so do indice do DataFrame).

    Usar apenas o indice sequencial (comportamento anterior) fazia duas
    importacoes de arquivos DIFERENTES sem coluna id colidirem no mesmo id
    ("0", "1", "2", ...) — como `VendasStore.mesclar()` deduplica por id, a
    segunda importacao sobrescrevia silenciosamente vendas da primeira, mesmo
    sendo pedidos completamente diferentes. Incluir o conteudo da linha no
    hash torna duas linhas com dados diferentes praticamente impossiveis de
    colidir, e mantem a reimportacao do MESMO arquivo idempotente (mesma
    linha, mesmo indice, mesmo conteudo -> mesmo id -> dedupe correto).
    """
    campos = ("data_hora", "quantidade_ingressos", "valor_total", "lote", "origem")
    partes = [str(linha[mapeamento[campo]]) if campo in mapeamento else "" for campo in campos]
    partes.append(str(indice))
    bruto = "|".join(partes)
    return hashlib.sha1(bruto.encode("utf-8")).hexdigest()[:16]


def importar_csv(caminho: str | Path, separador: str = ",") -> list[Venda]:
    """
    Le um arquivo CSV de vendas e retorna uma lista de `Venda`.

    Colunas obrigatorias (qualquer um dos aliases em `_ALIASES`): data da
    venda, quantidade de ingressos, valor total. `id` e opcional (gera um
    indice sequencial se ausente); `lote` e `origem` sao opcionais.
    """
    caminho = Path(caminho)
    if not caminho.exists():
        raise VendaImportError(f"Arquivo de vendas nao encontrado: {caminho}")

    try:
        df = pd.read_csv(caminho, sep=separador, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except Exception as exc:  # pd.errors.* variam bastante conforme o problema do arquivo
        raise VendaImportError(f"Falha ao ler o CSV '{caminho}': {exc}") from exc

    mapeamento = _resolver_colunas(list(df.columns))
    faltando = [campo for campo in _CAMPOS_OBRIGATORIOS if campo not in mapeamento]
    if faltando:
        raise VendaImportError(
            f"Colunas obrigatorias nao encontradas em '{caminho.name}': {faltando}. "
            f"Colunas disponiveis no arquivo: {list(df.columns)}"
        )

    vendas: list[Venda] = []
    for indice, linha in df.iterrows():
        try:
            id_venda = (
                linha[mapeamento["id"]].strip()
                if "id" in mapeamento and linha[mapeamento["id"]].strip()
                else _gerar_id_fallback(linha, mapeamento, indice)
            )
            data_hora = pd.to_datetime(linha[mapeamento["data_hora"]], dayfirst=True).to_pydatetime()
            quantidade = round(_parse_valor(linha[mapeamento["quantidade_ingressos"]]))
            valor_total = _parse_valor(linha[mapeamento["valor_total"]])
            lote = linha[mapeamento["lote"]].strip() or None if "lote" in mapeamento else None
            origem = linha[mapeamento["origem"]].strip() or None if "origem" in mapeamento else None
        except Exception as exc:
            raise VendaImportError(f"Falha ao interpretar a linha {indice + 2} de '{caminho.name}': {exc}") from exc

        vendas.append(
            Venda(
                id=id_venda,
                data_hora=data_hora,
                quantidade_ingressos=quantidade,
                valor_total=valor_total,
                lote=lote,
                origem=origem,
            )
        )

    return vendas
