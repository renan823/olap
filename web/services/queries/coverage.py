"""Consultas de cobertura territorial — Indicadores de Atendimento Territorial (IAT)."""

from __future__ import annotations

from services.queries.cube import Consulta, exec_consulta

IAT_NIVEIS = ("Município", "Região", "Distrito")


def iat_rollup(nivel: str) -> Consulta:
    """C2: IAT (paradas, linhas, partidas) com roll-up Município → Região → Distrito."""
    if nivel == "Município":
        grupo = "COALESCE(s.nome_municipio, 'São Carlos')"
        ordem = "1"
    elif nivel == "Região":
        grupo = "COALESCE(r.nome_regiao, 'Sem região')"
        ordem = "MIN(COALESCE(r.regiao_sk, 99))"
    elif nivel == "Distrito":
        grupo = "COALESCE(s.nome_distrito, s.cd_dist, 'Sem distrito')"
        ordem = "MIN(s.cd_dist)"
    else:
        raise ValueError(nivel)

    sql = f"""
        WITH paradas_area AS (
            SELECT {grupo} AS membro,
                   MIN({ordem}) AS ordem,
                   COUNT(DISTINCT pi.parada_sk) AS qtd_paradas,
                   COUNT(DISTINCT pi.rota_sk)   AS qtd_linhas
            FROM fato_parada_itinerario pi
            JOIN dim_setor_censitario s ON s.setor_sk = pi.setor_sk
            LEFT JOIN dim_regiao_cidade r ON r.regiao_sk = s.regiao_sk
            GROUP BY {grupo}
        ),
        partidas_rota AS (
            SELECT fp.rota_sk, SUM(fp.quantidade_partidas) AS partidas
            FROM fato_partida_programada fp
            JOIN dim_dia_mes_ano d USING (dia_sk)
            WHERE d.tipo_dia = 'Dia útil'
            GROUP BY fp.rota_sk
        ),
        linhas_por_area AS (
            SELECT DISTINCT {grupo} AS membro, pi.rota_sk
            FROM fato_parada_itinerario pi
            JOIN dim_setor_censitario s ON s.setor_sk = pi.setor_sk
            LEFT JOIN dim_regiao_cidade r ON r.regiao_sk = s.regiao_sk
        ),
        partidas_area AS (
            SELECT la.membro,
                   SUM(COALESCE(pr.partidas, 0)) AS qtd_partidas
            FROM linhas_por_area la
            LEFT JOIN partidas_rota pr ON pr.rota_sk = la.rota_sk
            GROUP BY la.membro
        )
        SELECT pa.membro,
               pa.ordem,
               pa.qtd_paradas,
               pa.qtd_linhas,
               COALESCE(pta.qtd_partidas, 0) AS qtd_partidas
        FROM paradas_area pa
        LEFT JOIN partidas_area pta ON pta.membro = pa.membro
        ORDER BY pa.ordem
    """
    return exec_consulta(sql)
