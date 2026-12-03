#!/usr/bin/env python3
"""Inspeciona valores nulos no warehouse gerado pelo ETL.

Por padrão apenas relata os nulos (somente leitura). Com ``--substituir-texto``
substitui nulos de colunas textuais de dimensões por um valor padrão
(padrão: "Sem valor"). Nunca altera medidas numéricas nem chaves.

Uso:
    python tools/verificar_nulos.py
    python tools/verificar_nulos.py --tabela fato_posicao_veiculo
    python tools/verificar_nulos.py --csv nulos.csv
    python tools/verificar_nulos.py --substituir-texto --simular
    python tools/verificar_nulos.py --substituir-texto --valor "Não informado"

Observação: o ETL recria as tabelas a cada ``make etl``. Para que as
substituições sejam permanentes, aplique o mesmo COALESCE no ETL.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

import duckdb

DIRETORIO_BASE = Path(__file__).resolve().parent.parent
CAMINHO_DW = DIRETORIO_BASE / "datawarehouse" / "warehouse.duckdb"

# Colunas que não devem receber texto: chaves substitutas, chaves naturais e códigos.
_PADRAO_CHAVE = re.compile(r"(^id_|_sk$|^cd_)", re.IGNORECASE)


def _identificador(nome: str) -> str:
    """Escapa um identificador para uso em SQL."""
    return '"' + nome.replace('"', '""') + '"'


def _tabelas(con: duckdb.DuckDBPyConnection, filtro: str | None) -> list[str]:
    sql = """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'main' AND table_type = 'BASE TABLE'
        ORDER BY table_name
    """
    nomes = [r[0] for r in con.execute(sql).fetchall()]
    if filtro:
        nomes = [n for n in nomes if n == filtro]
    return nomes


def _colunas(con: duckdb.DuckDBPyConnection, tabela: str) -> list[tuple[str, str]]:
    rows = con.execute(
        """
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'main' AND table_name = ?
        ORDER BY ordinal_position
        """,
        [tabela],
    ).fetchall()
    return [(r[0], r[1]) for r in rows]


def _contar_nulos(con: duckdb.DuckDBPyConnection, tabela: str, colunas: list[tuple[str, str]]) -> tuple[int, list[tuple[str, str, int]]]:
    total = con.execute(f"SELECT COUNT(*) FROM {_identificador(tabela)}").fetchone()[0]
    if not colunas:
        return total, []

    contagens = ", ".join(
        f"COUNT({_identificador(col)}) AS {_identificador('_nn_' + str(i))}"
        for i, (col, _) in enumerate(colunas)
    )
    linha = con.execute(
        f"SELECT COUNT(*), {contagens} FROM {_identificador(tabela)}"
    ).fetchone()

    nulos: list[tuple[str, str, int]] = []
    for i, (col, tipo) in enumerate(colunas):
        nao_nulos = linha[i + 1] or 0
        qtd = total - nao_nulos
        if qtd:
            nulos.append((col, tipo, qtd))
    return total, nulos


def _e_texto_substituivel(coluna: str, tipo: str) -> bool:
    tipo = tipo.upper()
    if not any(t in tipo for t in ("CHAR", "TEXT", "STRING", "VARCHAR")):
        return False
    return _PADRAO_CHAVE.search(coluna) is None


def relatar(
    con: duckdb.DuckDBPyConnection,
    tabelas: list[str],
    csv_saida: Path | None,
    substituir: bool,
    valor: str,
    simular: bool,
) -> int:
    linhas_csv: list[list[object]] = []
    total_colunas_com_nulos = 0

    for tabela in tabelas:
        colunas = _colunas(con, tabela)
        total, nulos = _contar_nulos(con, tabela, colunas)
        if not nulos:
            print(f"{tabela:<32} {total:>10} linhas | sem nulos")
            continue

        total_colunas_com_nulos += len(nulos)
        print(f"\n{tabela}  ({total} linhas)")
        print(f"  {'coluna':<34} {'tipo':<28} {'nulos':>10} {'%':>7}")
        for col, tipo, qtd in sorted(nulos, key=lambda x: (-x[2], x[0])):
            pct = (qtd / total * 100) if total else 0.0
            print(f"  {col:<34} {tipo:<28} {qtd:>10} {pct:>6.2f}%")
            linhas_csv.append([tabela, col, tipo, total, qtd, f"{pct:.2f}"])

            if substituir and tabela.startswith("dim_") and _e_texto_substituivel(col, tipo):
                sql = (
                    f"UPDATE {_identificador(tabela)} SET {_identificador(col)} = ? "
                    f"WHERE {_identificador(col)} IS NULL"
                )
                if simular:
                    print(f"    [simulação] {sql}  -- valor: {valor!r}")
                else:
                    con.execute(sql, [valor])
                    print(f"    atualizado: NULL -> {valor!r}")

    if csv_saida:
        csv_saida.parent.mkdir(parents=True, exist_ok=True)
        with csv_saida.open("w", newline="", encoding="utf-8") as fh:
            escritor = csv.writer(fh)
            escritor.writerow(["tabela", "coluna", "tipo", "total_linhas", "nulos", "percentual"])
            escritor.writerows(linhas_csv)
        print(f"\nRelatório CSV salvo em {csv_saida}")

    return total_colunas_com_nulos


def main() -> int:
    parser = argparse.ArgumentParser(description="Verifica e substitui valores nulos no warehouse.")
    parser.add_argument("--db", type=Path, default=CAMINHO_DW, help=f"arquivo DuckDB (padrão: {CAMINHO_DW})")
    parser.add_argument("--tabela", help="analisa apenas uma tabela")
    parser.add_argument("--csv", type=Path, help="grava o relatório de nulos em CSV")
    parser.add_argument(
        "--substituir-texto",
        action="store_true",
        help="substitui nulos de colunas textuais de dimensões (ignora chaves/medidas)",
    )
    parser.add_argument("--valor", default="Sem valor", help="valor de substituição (padrão: 'Sem valor')")
    parser.add_argument("--simular", action="store_true", help="apenas mostra o SQL, sem alterar o banco")
    args = parser.parse_args()

    if not args.db.exists():
        print(f"Warehouse não encontrado: {args.db}. Rode `make etl` primeiro.", file=sys.stderr)
        return 1

    somente_leitura = not (args.substituir_texto and not args.simular)
    con = duckdb.connect(str(args.db), read_only=somente_leitura)
    try:
        tabelas = _tabelas(con, args.tabela)
        if not tabelas:
            print("Nenhuma tabela encontrada.", file=sys.stderr)
            return 1
        total = relatar(con, tabelas, args.csv, args.substituir_texto, args.valor, args.simular)
        if total == 0:
            print("\nNenhum valor nulo encontrado.")
        elif args.substituir_texto:
            modo = "simulação" if args.simular else "aplicação"
            print(f"\nModo {modo}: nulos textuais de dimensões tratados com {args.valor!r}.")
            if not args.simular:
                print("Atenção: um novo `make etl` recria as tabelas e desfaz estas alterações.")
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
