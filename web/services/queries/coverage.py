"""Consulta C2: indicadores de atendimento territorial."""

from services.queries.cube import Consulta, exec_consulta

IAT_HIERARQUIAS = {
    "Por macrorregião": ("UF", "Município", "Macrorregião", "Setor censitário"),
    "Por distrito": ("UF", "Município", "Distrito", "Setor censitário"),
}

IAT_TIPOS_DIA = {
    "Todos os dias": "TRUE",
    "Dias úteis": "d.tipo_dia = 'Dia útil'",
    "Sábados": "d.tipo_dia = 'Fim de semana' AND d.dia_semana_num = 6",
    "Domingos": "d.tipo_dia = 'Fim de semana' AND d.dia_semana_num = 0",
    "Feriados": "d.tipo_dia = 'Feriado'",
    "Pontos facultativos": "d.tipo_dia = 'Ponto facultativo'",
}

_GRUPOS = {
    "UF": "s.sigla_uf",
    "Município": "s.nome_municipio",
    "Macrorregião": "COALESCE(r.nome_regiao, 'Sem macrorregião')",
    "Distrito": "COALESCE(s.nome_distrito, 'Sem distrito')",
    "Setor censitário": "s.cd_setor::VARCHAR",
}


def iat_rollup(
    nivel: str,
    tipo_dia: str = "Todos os dias",
    *,
    nivel_pai: str | None = None,
    membro_pai: str | None = None,
) -> Consulta:
    """Agrega as paradas e linhas distintas e a média diária de partidas."""
    if nivel == "Região":
        nivel = "Macrorregião"
    grupo = _GRUPOS[nivel]
    filtro = ""
    params = ()
    if nivel_pai is not None and membro_pai is not None:
        filtro = f"WHERE {_GRUPOS[nivel_pai]} = ?"
        params = (membro_pai,)

    sql = f"""
        WITH setores AS (
            SELECT s.setor_sk, {grupo} AS membro
            FROM dim_setor_censitario s
            LEFT JOIN dim_regiao_cidade r ON r.regiao_sk = s.regiao_sk
            {filtro}
        ),
        itinerarios AS (
            SELECT s.membro, s.setor_sk, pi.parada_sk, r.id_rota
            FROM setores s
            LEFT JOIN fato_parada_itinerario pi ON pi.setor_sk = s.setor_sk
            LEFT JOIN dim_rota r ON r.rota_sk = pi.rota_sk
        ),
        cobertura AS (
            SELECT membro,
                   MIN(setor_sk) AS ordem,
                   COUNT(DISTINCT parada_sk) AS qtd_paradas,
                   COUNT(DISTINCT id_rota) AS qtd_linhas,
                   COUNT(DISTINCT setor_sk) FILTER (WHERE parada_sk IS NOT NULL)
                       AS setores_atendidos,
                   COUNT(DISTINCT setor_sk) AS setores_total
            FROM itinerarios
            GROUP BY membro
        ),
        vigencia AS (
            SELECT MIN(d.data_completa) AS inicio, MAX(d.data_completa) AS fim
            FROM fato_partida_programada fp
            JOIN dim_dia_mes_ano d ON d.dia_sk = fp.dia_sk
        ),
        dias AS (
            SELECT d.dia_sk
            FROM dim_dia_mes_ano d
            CROSS JOIN vigencia v
            WHERE d.data_completa BETWEEN v.inicio AND v.fim
              AND ({IAT_TIPOS_DIA[tipo_dia]})
        ),
        periodo AS (
            SELECT COUNT(*) AS qtd_dias FROM dias
        ),
        partidas_linha AS (
            SELECT r.id_rota, SUM(fp.quantidade_partidas) AS partidas
            FROM fato_partida_programada fp
            JOIN dias d ON d.dia_sk = fp.dia_sk
            JOIN dim_rota r ON r.rota_sk = fp.rota_sk
            GROUP BY r.id_rota
        ),
        linhas_area AS (
            SELECT DISTINCT membro, id_rota
            FROM itinerarios
            WHERE id_rota IS NOT NULL
        ),
        partidas_area AS (
            SELECT la.membro, SUM(pl.partidas) AS partidas
            FROM linhas_area la
            JOIN partidas_linha pl ON pl.id_rota = la.id_rota
            GROUP BY la.membro
        )
        SELECT c.*,
               COALESCE(pa.partidas, 0) / NULLIF(p.qtd_dias, 0) AS qtd_partidas,
               p.qtd_dias,
               v.inicio AS inicio_programacao,
               v.fim AS fim_programacao
        FROM cobertura c
        LEFT JOIN partidas_area pa ON pa.membro IS NOT DISTINCT FROM c.membro
        CROSS JOIN periodo p
        CROSS JOIN vigencia v
        ORDER BY CASE WHEN c.membro = 'Centro' THEN 0 ELSE 1 END, c.membro
    """
    return exec_consulta(sql, params)
