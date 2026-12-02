"""Consultas do cubo de mobilidade para as cinco operações OLAP.

O grão de fact_posicao_veiculo é uma captura. Médias sobem na hierarquia
recalculando AVG sobre as capturas (a média não é aditiva).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import NamedTuple

import duckdb
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
WAREHOUSE = REPO / "datawarehouse" / "warehouse.duckdb"

SLICE_DIMENSOES: dict[str, str] = {
    "Região": "r.nome_regiao",
    "Tipo de dia": "d.tipo_dia",
    "Período do dia": "h.periodo_dia",
    "Faixa de pico": "h.faixa_pico",
    "Categoria de atraso": "fl.categoria_atraso",
    "Direção": "fl.direcao_cardinal",
}

# Rótulo -> (expressão do membro, expressão de ordem)
PIVOT_DIMENSOES: dict[str, tuple[str, str]] = {
    "Dia da semana": ("d.dia_semana_nome", "d.dia_semana_num"),
    "Hora": ("lpad(CAST(h.hora AS VARCHAR), 2, '0') || 'h'", "h.hora"),
    "Período do dia": (
        "h.periodo_dia",
        "CASE h.periodo_dia WHEN 'Madrugada' THEN 1 WHEN 'Manhã' THEN 2 "
        "WHEN 'Tarde' THEN 3 WHEN 'Noite' THEN 4 ELSE 5 END",
    ),
    "Região": ("COALESCE(r.nome_regiao, 'Sem região')", "COALESCE(r.regiao_sk, 99)"),
    "Tipo de dia": (
        "d.tipo_dia",
        "CASE d.tipo_dia WHEN 'Dia útil' THEN 1 WHEN 'Fim de semana' THEN 2 "
        "WHEN 'Feriado' THEN 3 WHEN 'Ponto facultativo' THEN 4 ELSE 5 END",
    ),
    "Categoria de atraso": (
        "fl.categoria_atraso",
        "CASE fl.categoria_atraso WHEN 'Não informado' THEN 0 WHEN 'Adiantado' THEN 1 "
        "WHEN 'No horário' THEN 2 WHEN 'Atraso leve' THEN 3 WHEN 'Atraso moderado' THEN 4 "
        "WHEN 'Atraso severo' THEN 5 ELSE 9 END",
    ),
    "Direção": (
        "fl.direcao_cardinal",
        "CASE fl.direcao_cardinal WHEN 'N' THEN 1 WHEN 'NE' THEN 2 WHEN 'L' THEN 3 "
        "WHEN 'SE' THEN 4 WHEN 'S' THEN 5 WHEN 'SO' THEN 6 WHEN 'O' THEN 7 "
        "WHEN 'NO' THEN 8 ELSE 9 END",
    ),
}

MEDIDAS: dict[str, str] = {
    "Atraso médio (min)": "AVG(f.atraso_seg) / 60.0",
    "Capturas": "COUNT(*)",
    "% no horário": "100.0 * AVG(CASE WHEN f.atraso_seg <= 60 THEN 1 ELSE 0 END)",
}

CORES_REGIAO = ["#e63946", "#457b9d", "#2a9d8f", "#f4a261", "#8d5fd3"]
ORDEM_REGIAO = ["Centro", "Norte", "Sul", "Leste", "Oeste"]


class Consulta(NamedTuple):
    dados: pd.DataFrame
    sql: str
    params: tuple


@dataclass(frozen=True)
class Subcubo:
    inicio: date
    fim: date
    tipos_dia: tuple[str, ...] = ()
    regioes: tuple[str, ...] = ()
    periodos: tuple[str, ...] = ()
    rotas: tuple[str, ...] = ()

    def dimensoes_restritas(self, cobertura: tuple[date, date]) -> list[str]:
        nomes = []
        if (self.inicio, self.fim) != cobertura:
            nomes.append("período")
        if self.tipos_dia:
            nomes.append("tipo de dia")
        if self.regioes:
            nomes.append("região")
        if self.periodos:
            nomes.append("período do dia")
        if self.rotas:
            nomes.append("rota")
        return nomes


def connect() -> tuple[duckdb.DuckDBPyConnection, str]:
    if WAREHOUSE.exists() and WAREHOUSE.stat().st_size > 0:
        con = duckdb.connect(str(WAREHOUSE), read_only=True)
        return con, "datawarehouse/warehouse.duckdb (somente leitura)"
    import sys

    sys.path.insert(0, str(REPO))
    sys.path.insert(0, str(REPO / "tools"))
    import dw

    con, fonte = dw.conectar()
    return con, fonte


def _colunas(con: duckdb.DuckDBPyConnection, tabela: str) -> set[str]:
    rows = con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
        [tabela],
    ).fetchall()
    return {r[0] for r in rows}


def _existe(con: duckdb.DuckDBPyConnection, nome: str) -> bool:
    return con.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?",
        [nome],
    ).fetchone()[0] > 0


def _join_rota(con: duckdb.DuckDBPyConnection) -> tuple[str, str | None]:
    if "rota_sk" in _colunas(con, "fact_posicao_veiculo") and _existe(con, "dim_rota"):
        return "LEFT JOIN dim_rota rt ON rt.rota_sk = f.rota_sk", "rt.nome_curto"
    if _existe(con, "vw_rota_viagem"):
        return (
            "LEFT JOIN vw_rota_viagem rt ON rt.id_viagem = CAST(f.id_viagem AS VARCHAR)",
            "rt.rota",
        )
    return "", None


def _from(con: duckdb.DuckDBPyConnection) -> tuple[str, str | None]:
    rota_join, rota_col = _join_rota(con)
    sql = f"""
        FROM fact_posicao_veiculo f
        JOIN dim_dia_mes_ano d USING (dia_sk)
        JOIN dim_hora_minuto h USING (hora_sk)
        JOIN dim_situacao_operacional fl USING (situacao_sk)
        LEFT JOIN dim_setor_censitario s ON s.setor_sk = f.setor_sk
        LEFT JOIN dim_regiao_cidade r ON r.regiao_sk = s.regiao_sk
        {rota_join}
    """
    return sql, rota_col


def _exec(con: duckdb.DuckDBPyConnection, sql: str, params: list | tuple = ()) -> Consulta:
    dados = con.execute(sql, list(params)).df()
    return Consulta(dados, sql.strip(), tuple(params))


def _como_data(valor) -> date:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return pd.Timestamp(valor).date()


def periodo_disponivel(con: duckdb.DuckDBPyConnection) -> tuple[date, date]:
    inicio, fim = con.execute(
        """
        SELECT MIN(d.data_completa), MAX(d.data_completa)
        FROM fact_posicao_veiculo f
        JOIN dim_dia_mes_ano d USING (dia_sk)
        """
    ).fetchone()
    if inicio is None:
        raise RuntimeError("fact_posicao_veiculo não tem capturas.")
    return _como_data(inicio), _como_data(fim)


def clausula(con: duckdb.DuckDBPyConnection, sub: Subcubo) -> tuple[str, list]:
    _, rota_col = _join_rota(con)
    partes = ["d.data_completa BETWEEN ? AND ?"]
    params: list = [sub.inicio, sub.fim]
    if sub.tipos_dia:
        partes.append(f"d.tipo_dia IN ({', '.join('?' * len(sub.tipos_dia))})")
        params.extend(sub.tipos_dia)
    if sub.regioes:
        partes.append(f"r.nome_regiao IN ({', '.join('?' * len(sub.regioes))})")
        params.extend(sub.regioes)
    if sub.periodos:
        partes.append(f"h.periodo_dia IN ({', '.join('?' * len(sub.periodos))})")
        params.extend(sub.periodos)
    if sub.rotas:
        if rota_col is None:
            raise RuntimeError("dim_rota não está disponível para filtrar rotas.")
        partes.append(f"{rota_col} IN ({', '.join('?' * len(sub.rotas))})")
        params.extend(sub.rotas)
    return " AND ".join(partes), params


def membros(con: duckdb.DuckDBPyConnection, dimensao: str) -> list[str]:
    expr = SLICE_DIMENSOES[dimensao]
    fonte, _ = _from(con)
    df = con.execute(
        f"SELECT DISTINCT {expr} AS valor {fonte} WHERE {expr} IS NOT NULL ORDER BY 1"
    ).df()
    return [str(v) for v in df["valor"].tolist()]


def coluna_rota(con: duckdb.DuckDBPyConnection) -> str | None:
    _, rota_col = _join_rota(con)
    return rota_col


def opcoes(con: duckdb.DuckDBPyConnection, expr: str) -> list[str]:
    permitidas = {"d.tipo_dia", "r.nome_regiao", "h.periodo_dia"}
    _, rota_col = _join_rota(con)
    if rota_col:
        permitidas.add(rota_col)
    if expr not in permitidas:
        raise ValueError(expr)
    fonte, _ = _from(con)
    df = con.execute(
        f"SELECT DISTINCT {expr} AS valor {fonte} WHERE {expr} IS NOT NULL ORDER BY 1"
    ).df()
    return [str(v) for v in df["valor"].tolist()]


def kpis(con: duckdb.DuckDBPyConnection, sub: Subcubo | None = None) -> Consulta:
    fonte, _ = _from(con)
    where, params = ("TRUE", []) if sub is None else clausula(con, sub)
    sql = f"""
        SELECT COUNT(*) AS capturas,
               COUNT(DISTINCT f.veiculo_sk) AS veiculos,
               COUNT(DISTINCT f.id_viagem) AS itinerarios,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio,
               100.0 * AVG(CASE WHEN f.atraso_seg <= 60 THEN 1 ELSE 0 END) AS pct_horario
        {fonte}
        WHERE {where}
    """
    return _exec(con, sql, params)


def slice_resumo(con: duckdb.DuckDBPyConnection, dimensao: str, membro: str) -> Consulta:
    expr = SLICE_DIMENSOES[dimensao]
    fonte, _ = _from(con)
    sql = f"""
        SELECT COUNT(*) FILTER (WHERE {expr} = ?) AS capturas_fatia,
               COUNT(*) FILTER (WHERE {expr} IS DISTINCT FROM ?) AS capturas_resto,
               AVG(f.atraso_seg) FILTER (WHERE {expr} = ?) / 60.0 AS atraso_fatia,
               AVG(f.atraso_seg) FILTER (WHERE {expr} IS DISTINCT FROM ?) / 60.0 AS atraso_resto
        {fonte}
    """
    return _exec(con, sql, (membro, membro, membro, membro))


def slice_por_hora(con: duckdb.DuckDBPyConnection, dimensao: str, membro: str) -> Consulta:
    expr = SLICE_DIMENSOES[dimensao]
    fonte, _ = _from(con)
    sql = f"""
        SELECT h.hora AS ordem,
               lpad(CAST(h.hora AS VARCHAR), 2, '0') AS hora,
               AVG(f.atraso_seg) FILTER (WHERE {expr} = ?) / 60.0 AS fatia,
               AVG(f.atraso_seg) FILTER (WHERE {expr} IS DISTINCT FROM ?) / 60.0 AS restante,
               COUNT(*) FILTER (WHERE {expr} = ?) AS capturas_fatia
        {fonte}
        GROUP BY h.hora
        ORDER BY h.hora
    """
    return _exec(con, sql, (membro, membro, membro))


def slice_membros(con: duckdb.DuckDBPyConnection, dimensao: str) -> Consulta:
    expr = SLICE_DIMENSOES[dimensao]
    fonte, _ = _from(con)
    sql = f"""
        SELECT {expr} AS membro,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas
        {fonte}
        WHERE {expr} IS NOT NULL
        GROUP BY 1
        ORDER BY 1
    """
    return _exec(con, sql)


def heatmap_atraso(con: duckdb.DuckDBPyConnection, sub: Subcubo) -> Consulta:
    fonte, _ = _from(con)
    where, params = clausula(con, sub)
    sql = f"""
        SELECT d.dia_semana_nome,
               MIN(d.dia_semana_num) AS ordem_dia,
               h.hora,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas
        {fonte}
        WHERE {where}
        GROUP BY d.dia_semana_nome, h.hora
    """
    return _exec(con, sql, params)


def atraso_por_regiao(con: duckdb.DuckDBPyConnection, sub: Subcubo) -> Consulta:
    fonte, _ = _from(con)
    where, params = clausula(con, sub)
    sql = f"""
        SELECT COALESCE(r.nome_regiao, 'Sem região') AS nome_regiao,
               MIN(COALESCE(r.regiao_sk, 99)) AS ordem,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas
        {fonte}
        WHERE {where}
        GROUP BY 1
        ORDER BY ordem
    """
    return _exec(con, sql, params)


def _nivel_geo(nivel: str) -> tuple[str, str, str]:
    if nivel == "Setor censitário":
        return (
            "COALESCE(s.nome_setor, s.cd_setor, 'Sem setor')",
            "AVG(f.atraso_seg)",
            "HAVING COUNT(*) >= 30 ORDER BY atraso_medio_min DESC LIMIT 20",
        )
    if nivel == "Região":
        return (
            "COALESCE(r.nome_regiao, 'Sem região')",
            "MIN(COALESCE(r.regiao_sk, 99))",
            "ORDER BY ordem",
        )
    if nivel == "Município":
        return (
            "COALESCE(s.nome_municipio, 'São Carlos')",
            "MIN(COALESCE(s.nome_municipio, 'São Carlos'))",
            "ORDER BY ordem",
        )
    raise ValueError(nivel)


def rollup_geo(con: duckdb.DuckDBPyConnection, nivel: str) -> Consulta:
    expr, ordem, cauda = _nivel_geo(nivel)
    fonte, _ = _from(con)
    sql = f"""
        SELECT {expr} AS membro,
               {ordem} AS ordem,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas,
               COUNT(DISTINCT f.setor_sk) AS setores
        {fonte}
        GROUP BY 1
        {cauda}
    """
    return _exec(con, sql)


def rollup_relogio(con: duckdb.DuckDBPyConnection, nivel: str) -> Consulta:
    if nivel == "15 minutos":
        expr, ordem = "ANY_VALUE(h.bucket_15min_rotulo)", "h.bucket_15min_id"
        grupo = "h.bucket_15min_id"
    elif nivel == "Hora":
        expr = "lpad(CAST(h.hora AS VARCHAR), 2, '0') || 'h'"
        ordem, grupo = "h.hora", "h.hora"
    elif nivel == "Período do dia":
        expr = "h.periodo_dia"
        ordem = (
            "CASE h.periodo_dia WHEN 'Madrugada' THEN 1 WHEN 'Manhã' THEN 2 "
            "WHEN 'Tarde' THEN 3 WHEN 'Noite' THEN 4 ELSE 5 END"
        )
        grupo = "h.periodo_dia"
    else:
        raise ValueError(nivel)
    fonte, _ = _from(con)
    sql = f"""
        SELECT {expr} AS membro,
               MIN({ordem}) AS ordem,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas
        {fonte}
        GROUP BY {grupo}
        ORDER BY ordem
    """
    return _exec(con, sql)


def rollup_calendario(con: duckdb.DuckDBPyConnection, nivel: str) -> Consulta:
    if nivel == "Dia":
        expr, ordem, grupo = "strftime(d.data_completa, '%d/%m')", "d.data_completa", "d.data_completa"
    elif nivel == "Dia da semana":
        expr, ordem, grupo = "d.dia_semana_nome", "d.dia_semana_num", "d.dia_semana_nome"
    elif nivel == "Tipo de dia":
        expr, grupo = "d.tipo_dia", "d.tipo_dia"
        ordem = (
            "CASE d.tipo_dia WHEN 'Dia útil' THEN 1 WHEN 'Fim de semana' THEN 2 "
            "WHEN 'Feriado' THEN 3 WHEN 'Ponto facultativo' THEN 4 ELSE 5 END"
        )
    else:
        raise ValueError(nivel)
    fonte, _ = _from(con)
    sql = f"""
        SELECT {expr} AS membro,
               MIN({ordem}) AS ordem,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas
        {fonte}
        GROUP BY {grupo}
        ORDER BY ordem
    """
    return _exec(con, sql)


def regioes(con: duckdb.DuckDBPyConnection) -> list[str]:
    df = con.execute(
        "SELECT nome_regiao FROM dim_regiao_cidade ORDER BY regiao_sk"
    ).df()
    return [str(v) for v in df["nome_regiao"].tolist()]


def drill_setores(con: duckdb.DuckDBPyConnection, regiao: str | None) -> Consulta:
    fonte, _ = _from(con)
    filtro = "" if regiao is None else "WHERE r.nome_regiao = ?"
    params = () if regiao is None else (regiao,)
    sql = f"""
        SELECT COALESCE(s.nome_setor, s.cd_setor, 'Sem setor') AS membro,
               s.setor_sk,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas
        {fonte}
        {filtro}
        GROUP BY 1, s.setor_sk
        HAVING COUNT(*) >= 30
        ORDER BY atraso_medio_min DESC
        LIMIT 20
    """
    return _exec(con, sql, params)


def drill_horas(con: duckdb.DuckDBPyConnection, setor_sk: int) -> Consulta:
    fonte, _ = _from(con)
    sql = f"""
        SELECT h.hora AS ordem,
               lpad(CAST(h.hora AS VARCHAR), 2, '0') AS membro,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas
        {fonte}
        WHERE f.setor_sk = ?
        GROUP BY h.hora
        ORDER BY h.hora
    """
    return _exec(con, sql, (int(setor_sk),))


def drill_mapa(con: duckdb.DuckDBPyConnection, regiao: str | None) -> Consulta:
    fonte, _ = _from(con)
    filtro = "" if regiao is None else "WHERE r.nome_regiao = ?"
    params = () if regiao is None else (regiao,)
    sql = f"""
        SELECT s.setor_sk,
               COALESCE(s.nome_setor, s.cd_setor) AS nome,
               COALESCE(r.nome_regiao, 'Sem região') AS nome_regiao,
               s.latitude_centroide,
               s.longitude_centroide,
               ROUND(AVG(f.atraso_seg) / 60.0, 2) AS atraso_medio_min,
               COUNT(*) AS capturas
        {fonte}
        {filtro}
          {"AND" if regiao else "WHERE"} s.latitude_centroide IS NOT NULL
        GROUP BY 1, 2, 3, 4, 5
    """
    return _exec(con, sql, params)


def pivot(
    con: duckdb.DuckDBPyConnection,
    linha: str,
    coluna: str,
    medida: str,
) -> Consulta:
    expr_l, ord_l = PIVOT_DIMENSOES[linha]
    expr_c, ord_c = PIVOT_DIMENSOES[coluna]
    agregacao = MEDIDAS[medida]
    fonte, _ = _from(con)
    sql = f"""
        SELECT {expr_l} AS linha,
               MIN({ord_l}) AS linha_ordem,
               {expr_c} AS coluna,
               MIN({ord_c}) AS coluna_ordem,
               {agregacao} AS medida,
               COUNT(*) AS capturas
        {fonte}
        GROUP BY 1, 3
    """
    return _exec(con, sql)


def drill_across_chuva(con: duckdb.DuckDBPyConnection) -> Consulta | None:
    clima = "vw_clima_hora" if _existe(con, "vw_clima_hora") else "fact_clima_horario"
    if not _existe(con, clima):
        return None
    cols = _colunas(con, "fact_clima_horario")
    if "bucket_sk" in cols:
        sql = f"""
            WITH p AS (
                SELECT f.dia_sk, h.bucket_sk, s.regiao_sk,
                       SUM(f.atraso_seg) / 60.0 AS soma_atraso,
                       COUNT(*) AS capturas
                FROM fact_posicao_veiculo f
                JOIN dim_hora_minuto h USING (hora_sk)
                JOIN dim_setor_censitario s ON s.setor_sk = f.setor_sk
                WHERE h.bucket_sk IS NOT NULL AND s.regiao_sk IS NOT NULL
                GROUP BY 1, 2, 3
            )
            SELECT CASE
                       WHEN COALESCE(c.precipitacao_mm, 0) <= 0 THEN '1. Sem chuva'
                       WHEN c.precipitacao_mm < 2.5 THEN '2. Fraca (< 2,5 mm)'
                       WHEN c.precipitacao_mm < 7.6 THEN '3. Moderada (2,5–7,6 mm)'
                       ELSE '4. Forte (≥ 7,6 mm)'
                   END AS faixa_chuva,
                   SUM(p.soma_atraso) / NULLIF(SUM(p.capturas), 0) AS atraso_medio_min,
                   SUM(p.capturas) AS capturas
            FROM p
            JOIN {clima} c
              ON c.dia_sk = p.dia_sk
             AND c.bucket_sk = p.bucket_sk
             AND c.regiao_sk = p.regiao_sk
            GROUP BY 1
            ORDER BY 1
        """
    elif "hora_sk" in cols:
        sql = f"""
            WITH p AS (
                SELECT f.dia_sk, h.hora, s.regiao_sk,
                       SUM(f.atraso_seg) / 60.0 AS soma_atraso,
                       COUNT(*) AS capturas
                FROM fact_posicao_veiculo f
                JOIN dim_hora_minuto h USING (hora_sk)
                JOIN dim_setor_censitario s ON s.setor_sk = f.setor_sk
                WHERE s.regiao_sk IS NOT NULL
                GROUP BY 1, 2, 3
            )
            SELECT CASE
                       WHEN COALESCE(c.precipitacao_mm, 0) <= 0 THEN '1. Sem chuva'
                       WHEN c.precipitacao_mm < 2.5 THEN '2. Fraca (< 2,5 mm)'
                       WHEN c.precipitacao_mm < 7.6 THEN '3. Moderada (2,5–7,6 mm)'
                       ELSE '4. Forte (≥ 7,6 mm)'
                   END AS faixa_chuva,
                   SUM(p.soma_atraso) / NULLIF(SUM(p.capturas), 0) AS atraso_medio_min,
                   SUM(p.capturas) AS capturas
            FROM p
            JOIN dim_hora_minuto hc ON hc.hora = p.hora AND hc.minuto = 0
            JOIN {clima} c
              ON c.dia_sk = p.dia_sk AND c.hora_sk = hc.hora_sk AND c.regiao_sk = p.regiao_sk
            GROUP BY 1
            ORDER BY 1
        """
    else:
        return None
    return _exec(con, sql)


def resumo_fatos(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    fatos = [
        "fact_posicao_veiculo",
        "fact_clima_horario",
        "fact_partida_programada",
        "fact_parada_itinerario",
    ]
    totais = {}
    for fato in fatos:
        if _existe(con, fato):
            totais[fato] = int(con.execute(f"SELECT COUNT(*) FROM {fato}").fetchone()[0])
    return totais
