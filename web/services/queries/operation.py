from services.queries.cube import (
    Consulta,
    Subcubo,
    clausula,
    exec_consulta,
    from_tables,
)


def aderencia_programacao(sub: Subcubo) -> Consulta:
    """Compara partidas programadas vs. viagens distintas observadas por rota e hora."""
    where_sub, params_sub = clausula(sub)
    sql = f"""
        WITH prog AS (
            SELECT fp.rota_sk,
                   h.hora,
                   SUM(fp.quantidade_partidas) AS partidas_previstas,
                   SUM(fp.quantidade_partidas_extras) AS partidas_extras
            FROM fact_partida_programada fp
            JOIN dim_dia_mes_ano d USING (dia_sk)
            JOIN dim_hora_minuto h USING (hora_sk)
            WHERE d.data_completa BETWEEN ? AND ?
            GROUP BY 1, 2
        ),
        real AS (
            SELECT f.rota_sk,
                   h.hora,
                   COUNT(DISTINCT f.id_viagem) AS viagens_realizadas
            FROM fact_posicao_veiculo f
            JOIN dim_dia_mes_ano d USING (dia_sk)
            JOIN dim_hora_minuto h USING (hora_sk)
            LEFT JOIN dim_setor_censitario s ON s.setor_sk = f.setor_sk
            LEFT JOIN dim_regiao_cidade r ON r.regiao_sk = s.regiao_sk
            WHERE {where_sub} AND f.id_viagem IS NOT NULL
            GROUP BY 1, 2
        )
        SELECT COALESCE(rt.nome_curto, rt.id_rota, 'Sem rota') AS linha,
               rt.descricao_direcao AS sentido,
               COALESCE(p.hora, rl.hora) AS hora,
               COALESCE(p.partidas_previstas, 0) AS previstas,
               COALESCE(rl.viagens_realizadas, 0) AS realizadas,
               ROUND(
                   100.0 * COALESCE(rl.viagens_realizadas, 0) / NULLIF(p.partidas_previstas, 0),
                   1
               ) AS pct_aderencia
        FROM prog p
        FULL OUTER JOIN real rl
          ON p.rota_sk = rl.rota_sk AND p.hora = rl.hora
        LEFT JOIN dim_rota rt
          ON rt.rota_sk = COALESCE(p.rota_sk, rl.rota_sk)
        ORDER BY hora, linha
    """
    return exec_consulta(sql, [sub.inicio, sub.fim, *params_sub])


def ranking_criticidade_linhas(sub: Subcubo, min_capturas: int = 50) -> Consulta:
    """Ranking de linhas e sentidos por atraso médio, variabilidade e % no horário."""
    fonte, _ = from_tables()
    where, params = clausula(sub)
    sql = f"""
        SELECT COALESCE(rt.nome_curto, rt.id_rota, 'Sem rota') AS linha,
               COALESCE(rt.nome_rota, '') AS nome_rota,
               COALESCE(rt.descricao_direcao, 'Único') AS sentido,
               COUNT(*) AS capturas,
               COUNT(DISTINCT f.id_viagem) AS viagens,
               ROUND(AVG(f.atraso_seg) / 60.0, 2) AS atraso_medio_min,
               ROUND(STDDEV(f.atraso_seg) / 60.0, 2) AS desvio_padrao_min,
               ROUND(100.0 * AVG(CASE WHEN f.atraso_seg <= 60 THEN 1 ELSE 0 END), 1) AS pct_no_horario
        {fonte}
        WHERE {where}
        GROUP BY 1, 2, 3
        HAVING COUNT(*) >= ?
        ORDER BY atraso_medio_min DESC
    """
    return exec_consulta(sql, [*params, min_capturas])


def impacto_viagens_extras(sub: Subcubo) -> Consulta:
    """Compara atraso médio entre horários com injeção de partidas extras vs. operação regular."""
    fonte, _ = from_tables()
    where, params = clausula(sub)
    sql = f"""
        WITH extras_por_rota_hora AS (
            SELECT dia_sk,
                   rota_sk,
                   h.hora,
                   SUM(quantidade_partidas_extras) > 0 AS tem_extra
            FROM fact_partida_programada fp
            JOIN dim_hora_minuto h USING (hora_sk)
            GROUP BY 1, 2, 3
        )
        SELECT CASE WHEN COALESCE(e.tem_extra, FALSE)
                    THEN 'Com viagem extra'
                    ELSE 'Operação regular'
               END AS regime,
               h.faixa_pico,
               ROUND(AVG(f.atraso_seg) / 60.0, 2) AS atraso_medio_min,
               ROUND(100.0 * AVG(CASE WHEN f.atraso_seg <= 60 THEN 1 ELSE 0 END), 1) AS pct_no_horario,
               COUNT(*) AS capturas
        {fonte}
        LEFT JOIN extras_por_rota_hora e
          ON e.dia_sk = f.dia_sk
         AND e.rota_sk = f.rota_sk
         AND e.hora = h.hora
        WHERE {where}
        GROUP BY 1, 2
        ORDER BY 2, 1
    """
    return exec_consulta(sql, params)
