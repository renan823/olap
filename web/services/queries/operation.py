from services.queries.cube import (
    Consulta,
    Subcubo,
    clausula,
    exec_consulta,
    from_tables,
)
from services.queries.metrics import EXPR_PCT_NO_HORARIO


def partidas_por_nivel(nivel: str, tipo_dia: str | None = "Dia útil") -> Consulta:
    """C1: Drill-down de partidas programadas — Período do dia → Hora."""
    if nivel == "Período do dia":
        grupo = "h.periodo_dia"
        ordem = (
            "CASE h.periodo_dia WHEN 'Madrugada' THEN 1 WHEN 'Manhã' THEN 2 "
            "WHEN 'Tarde' THEN 3 WHEN 'Noite' THEN 4 ELSE 5 END"
        )
        membro = "h.periodo_dia"
    elif nivel == "Hora":
        grupo = "h.hora"
        ordem = "h.hora"
        membro = "lpad(CAST(h.hora AS VARCHAR), 2, '0') || 'h'"
    elif nivel == "Intervalo de 15 min":
        grupo = "h.intervalo_15min_id, h.intervalo_15min_rotulo"
        ordem = "h.intervalo_15min_id"
        membro = "h.intervalo_15min_rotulo"
    else:
        raise ValueError(nivel)
    where = f"WHERE d.tipo_dia = '{tipo_dia}'" if tipo_dia else ""
    sql = f"""
        SELECT {membro} AS membro,
               MIN({ordem}) AS ordem,
               COUNT(DISTINCT d.data_completa) AS dias,
               SUM(fp.quantidade_partidas) AS partidas_total,
               ROUND(
                   SUM(fp.quantidade_partidas) * 1.0
                   / NULLIF(COUNT(DISTINCT d.data_completa), 0),
                   1
               ) AS partidas_por_dia
        FROM fato_partida_programada fp
        JOIN dim_dia_mes_ano d USING (dia_sk)
        JOIN dim_hora_minuto h USING (hora_sk)
        {where}
        GROUP BY {grupo}
        ORDER BY ordem
    """
    return exec_consulta(sql)


def aderencia_programacao(sub: Subcubo) -> Consulta:
    """Calcula a TVO por data, linha e hora de partida."""
    filtros = ["d.data_completa BETWEEN ? AND ?"]
    params: list = [sub.inicio, sub.fim]
    if sub.tipos_dia:
        filtros.append(f"d.tipo_dia IN ({', '.join('?' * len(sub.tipos_dia))})")
        params.extend(sub.tipos_dia)
    if sub.periodos:
        filtros.append(f"h.periodo_dia IN ({', '.join('?' * len(sub.periodos))})")
        params.extend(sub.periodos)
    if sub.rotas:
        filtros.append(f"rn.linha IN ({', '.join('?' * len(sub.rotas))})")
        params.extend(sub.rotas)
    where = " AND ".join(filtros)

    sql = f"""
        WITH rotas AS (
            SELECT id_rota, MIN(COALESCE(nome_curto, id_rota)) AS linha
            FROM dim_rota
            GROUP BY id_rota
        ),
        ocorrencias_programadas AS (
            SELECT dia_sk,
                   programacao_sk,
                   hora_sk,
                   MAX(quantidade_partidas) AS quantidade_partidas
            FROM fato_partida_programada
            GROUP BY dia_sk, programacao_sk, hora_sk
        ),
        prog AS (
            SELECT fp.dia_sk,
                   p.id_rota,
                   h.hora,
                   SUM(fp.quantidade_partidas) AS partidas_previstas
            FROM ocorrencias_programadas fp
            JOIN dim_programacao p USING (programacao_sk)
            JOIN dim_dia_mes_ano d USING (dia_sk)
            JOIN dim_hora_minuto h USING (hora_sk)
            JOIN rotas rn ON rn.id_rota = p.id_rota
            WHERE {where}
            GROUP BY fp.dia_sk, p.id_rota, h.hora
        ),
        real AS (
            SELECT f.dia_sk,
                   rn.id_rota,
                   h.hora,
                   COUNT(DISTINCT f.id_viagem) AS viagens_observadas
            FROM fato_posicao_veiculo f
            JOIN dim_dia_mes_ano d USING (dia_sk)
            JOIN dim_rota rd ON rd.rota_sk = f.rota_sk
            JOIN rotas rn ON rn.id_rota = rd.id_rota
            JOIN dim_hora_minuto h
              ON h.hora = EXTRACT(HOUR FROM f.horario_inicio)::INTEGER
             AND h.minuto = EXTRACT(MINUTE FROM f.horario_inicio)::INTEGER
            WHERE {where} AND f.id_viagem IS NOT NULL
            GROUP BY f.dia_sk, rn.id_rota, h.hora
        )
        SELECT d.data_completa AS data,
               rn.linha,
               p.hora,
               p.partidas_previstas AS previstas,
               COALESCE(r.viagens_observadas, 0) AS observadas,
               ROUND(
                   100.0 * COALESCE(r.viagens_observadas, 0) / p.partidas_previstas,
                   1
               ) AS tvo_pct
        FROM prog p
        JOIN dim_dia_mes_ano d USING (dia_sk)
        JOIN rotas rn ON rn.id_rota = p.id_rota
        LEFT JOIN real r
          ON r.dia_sk = p.dia_sk
         AND r.id_rota = p.id_rota
         AND r.hora = p.hora
        ORDER BY data, tvo_pct, linha, hora
    """
    return exec_consulta(sql, [*params, *params])


def ranking_criticidade_linhas(sub: Subcubo, min_capturas: int = 50) -> Consulta:
    """Ranking de linhas e sentidos por atraso médio, variabilidade e % no horário."""
    fonte, rota_col = from_tables()
    where, params = clausula(sub)
    if rota_col == "rt.nome_curto":
        where += " AND rt.rota_sk IS NOT NULL"
    elif rota_col:
        where += f" AND {rota_col} IS NOT NULL"
    sql = f"""
        SELECT COALESCE(rt.nome_curto, rt.id_rota, 'Sem rota') AS linha,
               COALESCE(rt.nome_rota, '') AS nome_rota,
               COALESCE(rt.descricao_direcao, 'Único') AS sentido,
               COUNT(*) AS capturas,
               COUNT(DISTINCT f.id_viagem) AS viagens,
               ROUND(AVG(f.atraso_seg) / 60.0, 2) AS atraso_medio_min,
               ROUND(STDDEV(f.atraso_seg) / 60.0, 2) AS desvio_padrao_min,
               ROUND({EXPR_PCT_NO_HORARIO}, 1) AS pct_no_horario
        {fonte}
        WHERE {where}
        GROUP BY 1, 2, 3
        HAVING COUNT(*) >= ?
        ORDER BY atraso_medio_min DESC
    """
    return exec_consulta(sql, [*params, min_capturas])


def conformidade_por_estagio(sub: Subcubo) -> Consulta:
    """Analisa a conformidade contratual ao longo dos estágios do percurso e faixas de pico."""
    fonte, rota_col = from_tables()
    where, params = clausula(sub)
    if rota_col == "rt.nome_curto":
        where += " AND rt.rota_sk IS NOT NULL"
    elif rota_col:
        where += f" AND {rota_col} IS NOT NULL"
    sql = f"""
        SELECT COALESCE(fl.conformidade_contrato, 'Não classificado') AS conformidade,
               COALESCE(f.estagio_percurso, 'Não informado') AS estagio_percurso,
               h.faixa_pico,
               COUNT(*) AS capturas,
               ROUND(AVG(f.atraso_seg) / 60.0, 2) AS atraso_medio_min
        {fonte}
        WHERE {where}
        GROUP BY 1, 2, 3
        ORDER BY 3, 2, 1
    """
    return exec_consulta(sql, params)
