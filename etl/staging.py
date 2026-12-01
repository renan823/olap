from pathlib import Path

import duckdb
import pandas as pd


def carregar_staging(
    duck: duckdb.DuckDBPyConnection,
    motor,
    data_dir: Path,
    caminho_setores: Path,
) -> None:
    duck.execute(f"""
        CREATE OR REPLACE TABLE _setores AS
        SELECT setor_sk, latitude_centroide AS lat_s, longitude_centroide AS lon_s
        FROM read_parquet('{caminho_setores}')
    """)

    posicao_df = duck.execute(f"""
        WITH veiculos AS (
            SELECT
                vehicleId        AS id_veiculo,
                positionTime     AS horario_posicao,
                lat              AS latitude,
                lng              AS longitude,
                percTravelled    AS perc_percorrido,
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
    """).df()
    posicao_df.to_sql("stg_posicao", motor, if_exists="replace", index=False, chunksize=10_000)
    print(f"  stg_posicao                    {len(posicao_df):>6} linhas")

    try:
        clima_df = duck.execute(f"""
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
        """).df()
    except Exception as exc:
        if "No files found" not in str(exc):
            raise
        clima_df = pd.DataFrame({
            "regiao_sk":  pd.array([], dtype="int64"),
            "valido_em":  pd.array([], dtype="int64"),
            "coletado_em": pd.array([], dtype="str"),
            "latitude_consultada": pd.array([], dtype="float64"),
            "longitude_consultada": pd.array([], dtype="float64"),
            "temperatura_2m": pd.array([], dtype="float64"),
            "umidade_relativa_pct": pd.array([], dtype="float64"),
            "temperatura_aparente": pd.array([], dtype="float64"),
            "precipitacao_mm": pd.array([], dtype="float64"),
            "chuva_mm": pd.array([], dtype="float64"),
            "codigo_wmo": pd.array([], dtype="int64"),
            "velocidade_vento_kmh": pd.array([], dtype="float64"),
            "direcao_vento_graus": pd.array([], dtype="float64"),
        })
    clima_df.to_sql("stg_clima_horaria", motor, if_exists="replace", index=False, chunksize=10_000)
    print(f"  stg_clima_horaria              {len(clima_df):>6} linhas")

    if caminho_setores.exists():
        setor_df = pd.read_parquet(caminho_setores)
        setor_df.to_sql("stg_setor_censitario", motor, if_exists="replace", index=False)
        print(f"  stg_setor_censitario           {len(setor_df):>6} linhas")
    else:
        print("  stg_setor_censitario                 — (gerar com sources/census_sectors/process.py)")


def carregar_staging_onibus(motor, parquets: dict) -> None:
    for tabela, caminho in parquets.items():
        if caminho.exists():
            df = pd.read_parquet(caminho)
            df.to_sql(tabela, motor, if_exists="replace", index=False)
            print(f"  {tabela:<30} {len(df):>6} linhas")
        else:
            print(f"  {tabela:<30}        — (gerar com tools/bus)")
