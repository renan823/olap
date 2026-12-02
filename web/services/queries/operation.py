from services.queries.cube import (
    Consulta,
    Subcubo,
    clausula,
    exec_consulta,
    from_tables,
    join_rota,
)


def aderencia_programacao(sub: Subcubo) -> Consulta:
    """Compara partidas programadas vs. viagens distintas observadas por rota e hora."""
    rota_join, rota_col = join_rota()
    where_real, params_real = clausula(sub)

    # Filtros aplicáveis à programação (que não possui região/setor)
    partes_prog = ["d.data_completa BETWEEN ? AND ?"]
    params_prog: list = [sub.inicio, sub.fim]

    if sub.tipos_dia:
        partes_prog.append(f"d.tipo_dia IN ({', '.join('?' * len(sub.tipos_dia))})")
        params_prog.extend(sub.tipos_dia)
    if sub.periodos:
        partes_prog.append(f"h.periodo_dia IN ({', '.join('?' * len(sub.periodos))})")
        params_prog.extend(sub.periodos)
    if sub.rotas and rota_col:
        partes_prog.append(f"{rota_col} IN ({', '.join('?' * len(sub.rotas))})")
        params_prog.extend(sub.rotas)

    where_prog = " AND ".join(partes_prog)

    sql = f"""
        WITH prog AS (
            SELECT fp.rota_sk,
                   h.hora,
                   SUM(fp.quantidade_partidas) AS partidas_previstas
            FROM fact_partida_programada fp
            JOIN dim_dia_mes_ano d USING (dia_sk)
            JOIN dim_hora_minuto h USING (hora_sk)
            {rota_join.replace("f.rota_sk", "fp.rota_sk")}
            WHERE {where_prog}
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
            {rota_join}
            WHERE {where_real} AND f.id_viagem IS NOT NULL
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
    return exec_consulta(sql, [*params_prog, *params_real])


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


def conformidade_por_estagio(sub: Subcubo) -> Consulta:
    """Analisa a conformidade contratual ao longo dos estágios do percurso e faixas de pico."""
    fonte, _ = from_tables()
    where, params = clausula(sub)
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
