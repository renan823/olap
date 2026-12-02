from pathlib import Path

import duckdb


def carregar_staging(
    duck: duckdb.DuckDBPyConnection,
    data_dir: Path,
    caminho_setores: Path,
) -> None:
    duck.execute(f"""
        CREATE OR REPLACE TABLE _setores AS
        SELECT setor_sk, latitude_centroide AS lat_s, longitude_centroide AS lon_s
        FROM read_parquet('{caminho_setores}')
    """)

    duck.execute(f"""
        CREATE OR REPLACE TABLE stg_posicao AS
        WITH veiculos AS (
            SELECT
                vehicleId        AS id_veiculo,
                positionTime     AS horario_posicao,
                lat              AS latitude,
                lng              AS longitude,
                percTravelled    AS percentual_percorrido,
                heading          AS direcao_graus,
                startTime        AS horario_inicio,
                delay            AS atraso_seg,
                seq              AS sequencia,
                trip_id          AS id_viagem,
                route_id         AS id_rota,
                collected_at     AS coletado_em
            FROM read_ndjson('{data_dir}/vehicles/**/*.jsonl', auto_detect=true)
        ),
        posicoes_unicas AS (
            SELECT DISTINCT
                ROUND(latitude::DOUBLE, 3)  AS lat_r,
                ROUND(longitude::DOUBLE, 3) AS lon_r
            FROM veiculos
        ),
        setor_por_grade AS (
            SELECT DISTINCT ON (lat_r, lon_r)
                p.lat_r, p.lon_r, s.setor_sk
            FROM posicoes_unicas p
            CROSS JOIN _setores s
            ORDER BY p.lat_r, p.lon_r,
                power(s.lat_s - p.lat_r, 2) + power(s.lon_s - p.lon_r, 2)
        )
        SELECT v.*, g.setor_sk
        FROM veiculos v
        LEFT JOIN setor_por_grade g
            ON g.lat_r = ROUND(v.latitude::DOUBLE,  3)
           AND g.lon_r = ROUND(v.longitude::DOUBLE, 3)
    """)
    n = duck.execute("SELECT COUNT(*) FROM stg_posicao").fetchone()[0]
    print(f"  stg_posicao                    {n:>6} linhas")

    try:
        duck.execute(f"""
            CREATE OR REPLACE TABLE stg_clima_horaria AS
            SELECT
                regiao_sk,
                valid_at             AS valido_em,
                collected_at         AS coletado_em,
                requested_latitude   AS latitude_consultada,
                requested_longitude  AS longitude_consultada,
                temperature_2m       AS temperatura_2m,
                relative_humidity_2m AS umidade_relativa_pct,
                apparent_temperature AS temperatura_aparente,
                precipitation        AS precipitacao_mm,
                rain                 AS chuva_mm,
                weather_code         AS codigo_wmo,
                wind_speed_10m       AS velocidade_vento_kmh,
                wind_direction_10m   AS direcao_vento_graus
            FROM read_parquet('{data_dir}/clima_horaria/**/*.parquet', hive_partitioning=true)
        """)
    except Exception as exc:
        if "No files found" not in str(exc):
            raise
        duck.execute("""
            CREATE OR REPLACE TABLE stg_clima_horaria (
                regiao_sk            BIGINT,
                valido_em            BIGINT,
                coletado_em          VARCHAR,
                latitude_consultada  DOUBLE,
                longitude_consultada DOUBLE,
                temperatura_2m       DOUBLE,
                umidade_relativa_pct DOUBLE,
                temperatura_aparente DOUBLE,
                precipitacao_mm      DOUBLE,
                chuva_mm             DOUBLE,
                codigo_wmo           BIGINT,
                velocidade_vento_kmh DOUBLE,
                direcao_vento_graus  DOUBLE
            )
        """)
    n = duck.execute("SELECT COUNT(*) FROM stg_clima_horaria").fetchone()[0]
    print(f"  stg_clima_horaria              {n:>6} linhas")

    if caminho_setores.exists():
        duck.execute(f"CREATE OR REPLACE TABLE stg_setor_censitario AS SELECT * FROM read_parquet('{caminho_setores}')")
        n = duck.execute("SELECT COUNT(*) FROM stg_setor_censitario").fetchone()[0]
        print(f"  stg_setor_censitario           {n:>6} linhas")
    else:
        print("  stg_setor_censitario                 — (gerar com sources/ibge_sectors/process.py)")


def carregar_staging_onibus(duck: duckdb.DuckDBPyConnection, parquets: dict) -> None:
    for tabela, caminho in parquets.items():
        if caminho.exists():
            duck.execute(f"CREATE OR REPLACE TABLE {tabela} AS SELECT * FROM read_parquet('{caminho}')")
            n = duck.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]
            print(f"  {tabela:<30} {n:>6} linhas")
        else:
            print(f"  {tabela:<30}        — (gerar com tools/bus)")
