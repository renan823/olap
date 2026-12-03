"""Consultas do cubo de mobilidade para as cinco operações OLAP.

O grão de fato_posicao_veiculo é uma captura. Médias sobem na hierarquia
recalculando AVG sobre as capturas (a média não é aditiva).
"""

from __future__ import annotations

import colorsys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from services.duckdb import run_query

REPO = Path(__file__).resolve().parents[2]
WAREHOUSE = REPO / "datawarehouse" / "warehouse.duckdb"

SLICE_DIMENSOES: dict[str, str] = {
    "Região": "r.nome_regiao",
    "Tipo de dia": "d.tipo_dia",
    "Período do dia": "h.periodo_dia",
    "Faixa de pico": "h.faixa_pico",
    "Categoria de atraso": "fl.categoria_atraso",
    "Direção": "fl.direcao_cardinal",
    "Setor censitário": "COALESCE(s.nome_setor, s.cd_setor)",
}

DIMENSAO_SETOR = "Setor censitário"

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
    "ICO (%)": (
        "100.0 * AVG(CASE WHEN fl.conformidade_contrato = 'Em conformidade' THEN 1.0 ELSE 0.0 END)"
        " FILTER (WHERE f.atraso_seg IS NOT NULL)"
    ),
    "TRPP (%)": (
        "100.0 * AVG(CASE WHEN f.atraso_seg < -60 THEN 1.0 ELSE 0.0 END)"
        " FILTER (WHERE f.atraso_seg IS NOT NULL)"
    ),
    "% Atraso severo": (
        "100.0 * AVG(CASE WHEN fl.categoria_atraso = 'Atraso severo' THEN 1.0 ELSE 0.0 END)"
        " FILTER (WHERE f.atraso_seg IS NOT NULL)"
    ),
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


def _colunas(tabela: str) -> set[str]:
    df = run_query(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
        [tabela],
    )
    return set(df["column_name"].tolist())


def _existe(nome: str) -> bool:
    df = run_query(
        "SELECT COUNT(*) AS total FROM information_schema.tables WHERE table_name = ?",
        [nome],
    )
    return int(df["total"].iloc[0]) > 0


def join_rota() -> tuple[str, str | None]:
    if "rota_sk" in _colunas("fato_posicao_veiculo") and _existe("dim_rota"):
        return "LEFT JOIN dim_rota rt ON rt.rota_sk = f.rota_sk", "rt.nome_curto"
    if _existe("vw_rota_viagem"):
        return (
            "LEFT JOIN vw_rota_viagem rt ON rt.id_viagem = CAST(f.id_viagem AS VARCHAR)",
            "rt.rota",
        )
    return "", None


def from_tables() -> tuple[str, str | None]:
    rota_join, rota_col = join_rota()
    sql = f"""
        FROM fato_posicao_veiculo f
        JOIN dim_dia_mes_ano d USING (dia_sk)
        JOIN dim_hora_minuto h USING (hora_sk)
        JOIN dim_situacao_operacional fl USING (situacao_sk)
        LEFT JOIN dim_setor_censitario s ON s.setor_sk = f.setor_sk
        LEFT JOIN dim_regiao_cidade r ON r.regiao_sk = s.regiao_sk
        {rota_join}
    """
    return sql, rota_col


def exec_consulta(sql: str, params: list | tuple = ()) -> Consulta:
    dados = run_query(sql, list(params))
    return Consulta(dados, sql.strip(), tuple(params))


def _como_data(valor) -> date:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return pd.Timestamp(valor).date()


def periodo_disponivel() -> tuple[date, date]:
    df = run_query(
        """
        SELECT MIN(d.data_completa) AS inicio, MAX(d.data_completa) AS fim
        FROM fato_posicao_veiculo f
        JOIN dim_dia_mes_ano d USING (dia_sk)
        """
    )
    inicio, fim = df.iloc[0]["inicio"], df.iloc[0]["fim"]
    if pd.isna(inicio):
        raise RuntimeError("fato_posicao_veiculo não tem capturas.")
    return _como_data(inicio), _como_data(fim)


def clausula(sub: Subcubo) -> tuple[str, list]:
    _, rota_col = join_rota()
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


def membros(dimensao: str) -> list[str]:
    expr = SLICE_DIMENSOES[dimensao]
    fonte, _ = from_tables()
    df = run_query(
        f"SELECT DISTINCT {expr} AS valor {fonte} WHERE {expr} IS NOT NULL ORDER BY 1"
    )
    return [str(v) for v in df["valor"].tolist()]


def coluna_rota() -> str | None:
    _, rota_col = join_rota()
    return rota_col


def opcoes(expr: str) -> list[str]:
    permitidas = {"d.tipo_dia", "r.nome_regiao", "h.periodo_dia"}
    _, rota_col = join_rota()
    if rota_col:
        permitidas.add(rota_col)
    if expr not in permitidas:
        raise ValueError(expr)
    fonte, _ = from_tables()
    df = run_query(
        f"SELECT DISTINCT {expr} AS valor {fonte} WHERE {expr} IS NOT NULL ORDER BY 1"
    )
    return [str(v) for v in df["valor"].tolist()]


def kpis(sub: Subcubo | None = None) -> Consulta:
    fonte, _ = from_tables()
    where, params = ("TRUE", []) if sub is None else clausula(sub)
    sql = f"""
        SELECT COUNT(*) AS capturas,
               COUNT(DISTINCT f.id_veiculo) AS veiculos,
               COUNT(DISTINCT f.id_viagem) AS itinerarios,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio,
               100.0 * AVG(CASE WHEN f.atraso_seg <= 60 THEN 1 ELSE 0 END) AS pct_horario,
               100.0 * AVG(CASE WHEN fl.conformidade_contrato = 'Em conformidade' THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS ico,
               100.0 * AVG(CASE WHEN f.atraso_seg < -60 THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS trpp,
               100.0 * AVG(CASE WHEN fl.categoria_atraso = 'Atraso severo' THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS pct_atraso_severo
        {fonte}
        WHERE {where}
    """
    return exec_consulta(sql, params)


def slice_resumo(dimensao: str, membro: str) -> Consulta:
    expr = SLICE_DIMENSOES[dimensao]
    fonte, _ = from_tables()
    sql = f"""
        SELECT COUNT(*) FILTER (WHERE {expr} = ?) AS capturas_fatia,
               COUNT(*) FILTER (WHERE {expr} IS DISTINCT FROM ?) AS capturas_resto,
               AVG(f.atraso_seg) FILTER (WHERE {expr} = ?) / 60.0 AS atraso_fatia,
               AVG(f.atraso_seg) FILTER (WHERE {expr} IS DISTINCT FROM ?) / 60.0 AS atraso_resto
        {fonte}
    """
    return exec_consulta(sql, (membro, membro, membro, membro))


def slice_por_hora(dimensao: str, membro: str) -> Consulta:
    expr = SLICE_DIMENSOES[dimensao]
    fonte, _ = from_tables()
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
    return exec_consulta(sql, (membro, membro, membro))


def slice_membros(dimensao: str) -> Consulta:
    expr = SLICE_DIMENSOES[dimensao]
    fonte, _ = from_tables()
    sql = f"""
        SELECT {expr} AS membro,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas
        {fonte}
        WHERE {expr} IS NOT NULL
        GROUP BY 1
        ORDER BY 1
    """
    return exec_consulta(sql)


def heatmap_atraso(sub: Subcubo) -> Consulta:
    fonte, _ = from_tables()
    where, params = clausula(sub)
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
    return exec_consulta(sql, params)


def atraso_por_regiao(sub: Subcubo) -> Consulta:
    fonte, _ = from_tables()
    where, params = clausula(sub)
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
    return exec_consulta(sql, params)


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


def rollup_geo(nivel: str) -> Consulta:
    expr, ordem, cauda = _nivel_geo(nivel)
    fonte, _ = from_tables()
    sql = f"""
        SELECT {expr} AS membro,
               {ordem} AS ordem,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas,
               COUNT(DISTINCT f.setor_sk) AS setores,
               100.0 * AVG(CASE WHEN fl.conformidade_contrato = 'Em conformidade' THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS ico,
               100.0 * AVG(CASE WHEN f.atraso_seg < -60 THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS trpp
        {fonte}
        GROUP BY 1
        {cauda}
    """
    return exec_consulta(sql)


def rollup_relogio(nivel: str) -> Consulta:
    if nivel == "15 minutos":
        expr, ordem = "ANY_VALUE(h.intervalo_15min_rotulo)", "h.intervalo_15min_id"
        grupo = "h.intervalo_15min_id"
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
    fonte, _ = from_tables()
    sql = f"""
        SELECT {expr} AS membro,
               MIN({ordem}) AS ordem,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas,
               100.0 * AVG(CASE WHEN fl.conformidade_contrato = 'Em conformidade' THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS ico,
               100.0 * AVG(CASE WHEN f.atraso_seg < -60 THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS trpp
        {fonte}
        GROUP BY {grupo}
        ORDER BY ordem
    """
    return exec_consulta(sql)


def rollup_calendario(nivel: str) -> Consulta:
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
    fonte, _ = from_tables()
    sql = f"""
        SELECT {expr} AS membro,
               MIN({ordem}) AS ordem,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas,
               100.0 * AVG(CASE WHEN fl.conformidade_contrato = 'Em conformidade' THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS ico,
               100.0 * AVG(CASE WHEN f.atraso_seg < -60 THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS trpp
        {fonte}
        GROUP BY {grupo}
        ORDER BY ordem
    """
    return exec_consulta(sql)


def regioes() -> list[str]:
    df = run_query(
        "SELECT nome_regiao FROM dim_regiao_cidade ORDER BY regiao_sk"
    )
    return [str(v) for v in df["nome_regiao"].tolist()]


def drill_setores(regiao: str | None) -> Consulta:
    fonte, _ = from_tables()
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
    return exec_consulta(sql, params)


def drill_horas(setor_sk: int) -> Consulta:
    fonte, _ = from_tables()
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
    return exec_consulta(sql, (int(setor_sk),))


def drill_mapa(regiao: str | None) -> Consulta:
    fonte, _ = from_tables()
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
    return exec_consulta(sql, params)


def pivot(
    linha: str,
    coluna: str,
    medida: str,
) -> Consulta:
    expr_l, ord_l = PIVOT_DIMENSOES[linha]
    expr_c, ord_c = PIVOT_DIMENSOES[coluna]
    agregacao = MEDIDAS[medida]
    fonte, _ = from_tables()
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
    return exec_consulta(sql)


def drill_across_chuva() -> Consulta | None:
    clima = "vw_clima_hora" if _existe("vw_clima_hora") else "fato_clima_horario"
    if not _existe(clima):
        return None
    cols = _colunas("fato_clima_horario")
    if "intervalo_sk" in cols:
        sql = f"""
            WITH p AS (
                SELECT f.dia_sk, h.intervalo_sk, s.regiao_sk,
                       SUM(f.atraso_seg) / 60.0 AS soma_atraso,
                       COUNT(*) AS capturas
                FROM fato_posicao_veiculo f
                JOIN dim_hora_minuto h USING (hora_sk)
                JOIN dim_setor_censitario s ON s.setor_sk = f.setor_sk
                WHERE h.intervalo_sk IS NOT NULL AND s.regiao_sk IS NOT NULL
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
             AND c.intervalo_sk = p.intervalo_sk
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
                FROM fato_posicao_veiculo f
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
    return exec_consulta(sql)


def resumo_fatos() -> dict[str, int]:
    fatos = [
        "fato_posicao_veiculo",
        "fato_clima_horario",
        "fato_partida_programada",
        "fato_parada_itinerario",
    ]
    totais = {}
    for fato in fatos:
        if _existe(fato):
            df = run_query(f"SELECT COUNT(*) AS total FROM {fato}")
            totais[fato] = int(df["total"].iloc[0])
    return totais


def kpis_home() -> dict:
    """KPIs globais para a página inicial."""
    fonte, _ = from_tables()
    df = run_query(f"""
        SELECT COUNT(*) AS capturas,
               COUNT(DISTINCT f.id_veiculo) AS veiculos,
               COUNT(DISTINCT f.id_viagem) AS viagens,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio,
               100.0 * AVG(CASE WHEN f.atraso_seg <= 60 THEN 1 ELSE 0 END) AS pct_horario,
               MIN(d.data_completa) AS inicio,
               MAX(d.data_completa) AS fim,
               COUNT(DISTINCT d.data_completa) AS dias
        {fonte}
    """)
    linhas_df = run_query("SELECT COUNT(DISTINCT nome_curto) AS n FROM dim_rota")
    paradas_df = run_query(
        "SELECT COUNT(DISTINCT parada_sk) AS n FROM fato_parada_itinerario"
    )
    row = df.iloc[0]
    return {
        "capturas": int(row["capturas"]),
        "veiculos": int(row["veiculos"]),
        "viagens": int(row["viagens"]),
        "atraso_medio": float(row["atraso_medio"]),
        "pct_horario": float(row["pct_horario"]),
        "inicio": _como_data(row["inicio"]),
        "fim": _como_data(row["fim"]),
        "dias": int(row["dias"]),
        "linhas": int(linhas_df.iloc[0]["n"]),
        "paradas": int(paradas_df.iloc[0]["n"]),
    }


def setores_geo(regiao: str) -> Consulta:
    """Setores censitários de uma região com geometria WKT para mapa."""
    sql = """
        SELECT s.setor_sk,
               s.cd_setor,
               COALESCE(s.nome_setor, s.cd_setor) AS nome,
               s.latitude_centroide,
               s.longitude_centroide,
               s.geometria_wkt
        FROM dim_setor_censitario s
        JOIN dim_regiao_cidade r ON r.regiao_sk = s.regiao_sk
        WHERE (? = 'Todas' OR r.nome_regiao = ?)
          AND s.geometria_wkt IS NOT NULL
        ORDER BY s.setor_sk
    """
    return exec_consulta(sql, (regiao, regiao))


def atraso_por_setor(regiao: str) -> Consulta:
    """Atraso médio por setor censitário para uma dada região."""
    fonte, _ = from_tables()
    sql = f"""
        SELECT s.cd_setor,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               COUNT(*) AS capturas
        {fonte}
        WHERE r.nome_regiao = ?
          AND s.cd_setor IS NOT NULL
        GROUP BY s.cd_setor
    """
    return exec_consulta(sql, (regiao,))


def _decodifica_polyline(encoded: str) -> list[list[float]]:
    """Decodifica Google Encoded Polyline. Retorna [[lon, lat], ...] para pydeck PathLayer."""
    coords: list[list[float]] = []
    index = lat = lng = 0
    while index < len(encoded):
        for is_lng in (False, True):
            shift = result = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lng:
                lng += delta
            else:
                lat += delta
        coords.append([lng / 1e5, lat / 1e5])
    return coords


def _cor_por_indice(idx: int, total: int) -> list[int]:
    h = (idx / max(total, 1)) % 1.0
    r, g, b = colorsys.hsv_to_rgb(h, 0.72, 0.88)
    return [int(r * 255), int(g * 255), int(b * 255), 210]


def rotas_mapa() -> tuple[list[dict], list[dict]]:
    """Retorna (paths_pydeck, pontos_parada) para o mapa estático da home."""
    df_geom = run_query("""
        SELECT fr.id_viagem,
               fr.geometria_codificada,
               COALESCE(rt.nome_curto, fr.id_viagem) AS linha
        FROM dim_formato_rota fr
        LEFT JOIN dim_rota rt ON rt.id_viagem = fr.id_viagem
    """)
    df_paradas = run_query("""
        SELECT DISTINCT p.latitude, p.longitude
        FROM fato_parada_itinerario pi
        JOIN dim_parada p USING (parada_sk)
        WHERE p.latitude IS NOT NULL AND p.longitude IS NOT NULL
    """)

    linhas_unicas = sorted(df_geom["linha"].unique())
    n = len(linhas_unicas)
    paleta = {linha: _cor_por_indice(i, n) for i, linha in enumerate(linhas_unicas)}

    paths: list[dict] = []
    for _, row in df_geom.iterrows():
        enc = row["geometria_codificada"]
        if not enc:
            continue
        coords = _decodifica_polyline(str(enc))
        if len(coords) >= 2:
            paths.append({
                "path": coords,
                "cor": paleta.get(row["linha"], [120, 120, 120, 150]),
                "linha": str(row["linha"]),
            })

    return paths, df_paradas.to_dict("records")


def kpis_por_linha(sub: Subcubo, min_capturas: int = 30) -> Consulta | None:
    fonte, rota_col = from_tables()
    if rota_col is None:
        return None
    where, params = clausula(sub)
    sql = f"""
        SELECT {rota_col} AS linha,
               COUNT(*) AS capturas,
               AVG(f.atraso_seg) / 60.0 AS atraso_medio_min,
               100.0 * AVG(CASE WHEN fl.conformidade_contrato = 'Em conformidade' THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS ico,
               100.0 * AVG(CASE WHEN f.atraso_seg < -60 THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS trpp,
               100.0 * AVG(CASE WHEN fl.categoria_atraso = 'Atraso severo' THEN 1.0 ELSE 0.0 END)
                   FILTER (WHERE f.atraso_seg IS NOT NULL) AS pct_atraso_severo
        {fonte}
        WHERE {where}
          AND {rota_col} IS NOT NULL
        GROUP BY {rota_col}
        HAVING COUNT(*) >= {min_capturas}
        ORDER BY atraso_medio_min DESC
    """
    return exec_consulta(sql, params)
