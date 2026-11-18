#!/usr/bin/env python3
"""
DW OLAP — Mobilidade Urbana em São Carlos SP
ETL: S3 (Parquet) + geo/ (OSM) → PostgreSQL

Star schemas:
  1. fact_posicao_veiculo → dim_tempo, dim_veiculo, dim_bairro, dim_flags_veiculo
  2. fact_viagem          → dim_tempo, dim_veiculo  (agregação de fact_posicao_veiculo)
  3. fact_clima_horario   → dim_tempo, dim_bairro, dim_condicao_clima

Constelação: dim_tempo e dim_bairro compartilhados — habilita drill-across.
Spatial join: posições de ônibus associadas ao bairro pelo centroide mais próximo (Haversine).

Variáveis de ambiente (ou .env / collectors/.env):
  DATABASE_URL          postgresql://user:pass@host:5432/db
  S3_ENDPOINT_EXTERNAL  http://localhost:9000
  S3_ROOT_USER          chave de acesso S3
  S3_ROOT_PASSWORD      segredo S3
  S3_BUCKET             nome do bucket
  S3_REGION             região (padrão: us-east-1)
"""

import os
from pathlib import Path

import duckdb
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

BASE = Path(__file__).parent.parent
NEIGHBORHOODS_PKT = str(BASE / "geo" / "data" / "neighborhoods_clean.parquet")

# Dados estáticos de rotas/paradas — opcionais, gerar com tools/bus
_BUS_DATA = BASE / "tools" / "bus" / "data"
_BUS_PARQUETS: dict[str, Path] = {
    "stg_routes":      _BUS_DATA / "routes.parquet",
    "stg_stops":       _BUS_DATA / "stops.parquet",
    "stg_route_stops": _BUS_DATA / "route_stops.parquet",
    "stg_schedules":   _BUS_DATA / "schedules.parquet",
    "stg_shapes":      _BUS_DATA / "shapes.parquet",
}

# Descrições dos códigos WMO (World Meteorological Organization)
_WMO: dict[int, str] = {
    0: "Céu limpo", 1: "Principalmente limpo", 2: "Parcialmente nublado", 3: "Nublado",
    45: "Neblina", 48: "Neblina com geada",
    51: "Garoa leve", 53: "Garoa moderada", 55: "Garoa densa",
    61: "Chuva leve", 63: "Chuva moderada", 65: "Chuva forte",
    71: "Neve leve", 73: "Neve moderada", 75: "Neve forte", 77: "Grãos de neve",
    80: "Chuva passageira leve", 81: "Chuva passageira moderada", 82: "Chuva passageira forte",
    85: "Neve passageira leve", 86: "Neve passageira forte",
    95: "Trovoada", 96: "Trovoada com granizo leve", 99: "Trovoada com granizo forte",
}


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def build() -> None:
    load_dotenv()
    load_dotenv(BASE / "collectors" / ".env", override=False)

    db_url = (
        os.environ["DATABASE_URL"]
        .replace("postgresql://", "postgresql+psycopg2://", 1)
        .replace("postgres://", "postgresql+psycopg2://", 1)
    )
    engine = create_engine(db_url)

    s3_endpoint = os.environ.get("S3_ENDPOINT_EXTERNAL", "http://localhost:9000").split("://")[-1]
    s3_key    = os.environ.get("S3_ROOT_USER",     "admin_access_key")
    s3_secret = os.environ.get("S3_ROOT_PASSWORD", "admin_secret_key")
    s3_bucket = os.environ.get("S3_BUCKET",        "olap")
    s3_region = os.environ.get("S3_REGION",        "us-east-1")

    duck = _duckdb_s3(s3_endpoint, s3_key, s3_secret, s3_region)

    print("=== Staging ===")
    _load_staging(duck, engine, s3_bucket)
    _load_staging_bus(engine)

    print("\n=== Dimensões ===")
    with engine.begin() as con:
        _drop_all(con)
        _dim_tempo(con)
        _dim_veiculo(con)
        _dim_bairro(con)
        _dim_flags_veiculo(con)
        _dim_condicao_clima(con)
        _dim_rota_opcional(con)
        _dim_parada_opcional(con)

        print("\n=== Fatos ===")
        _fact_posicao_veiculo(con)
        _fact_viagem(con)
        _fact_clima_horario(con)

        print("\n=== Resumo ===")
        _summary(con)

    print("\nWarehouse salvo no PostgreSQL")


# ---------------------------------------------------------------------------
# DuckDB — conexão S3
# ---------------------------------------------------------------------------


def _duckdb_s3(endpoint: str, key: str, secret: str, region: str) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("INSTALL httpfs")
    con.execute("LOAD httpfs")
    con.execute(f"SET s3_endpoint='{endpoint}'")
    con.execute("SET s3_use_ssl=false")
    con.execute("SET s3_url_style='path'")
    con.execute(f"SET s3_access_key_id='{key}'")
    con.execute(f"SET s3_secret_access_key='{secret}'")
    con.execute(f"SET s3_region='{region}'")
    return con


# ---------------------------------------------------------------------------
# Staging — carrega Parquets em tabelas temporárias no PostgreSQL
# ---------------------------------------------------------------------------


def _load_staging(duck: duckdb.DuckDBPyConnection, engine, s3_bucket: str) -> None:
    posicao_df = duck.execute(f"""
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
        FROM read_parquet('s3://{s3_bucket}/raw/vehicles/**/*.parquet', hive_partitioning=true)
    """).df()
    posicao_df.to_sql("stg_posicao", engine, if_exists="replace", index=False, chunksize=10_000)
    print(f"  stg_posicao                    {len(posicao_df):>6} linhas")

    try:
        clima_df = duck.execute(f"""
            SELECT
                bairro_sk,
                osm_id,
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
            FROM read_parquet('s3://{s3_bucket}/raw/clima_horaria/**/*.parquet', hive_partitioning=true)
        """).df()
    except Exception as exc:
        if "No files found" not in str(exc):
            raise
        clima_df = pd.DataFrame({
            "bairro_sk": pd.array([], dtype="int64"),
            "osm_id": pd.array([], dtype="int64"),
            "valido_em": pd.array([], dtype="int64"),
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
    clima_df.to_sql("stg_clima_horaria", engine, if_exists="replace", index=False, chunksize=10_000)
    print(f"  stg_clima_horaria              {len(clima_df):>6} linhas")

    bairro_df = pd.read_parquet(NEIGHBORHOODS_PKT)
    bairro_df.to_sql("stg_bairro", engine, if_exists="replace", index=False)
    print(f"  stg_bairro                     {len(bairro_df):>6} linhas")


def _load_staging_bus(engine) -> None:
    for table, path in _BUS_PARQUETS.items():
        if path.exists():
            df = pd.read_parquet(path)
            df.to_sql(table, engine, if_exists="replace", index=False)
            print(f"  {table:<30} {len(df):>6} linhas")
        else:
            print(f"  {table:<30}        — (gerar com tools/bus)")


# ---------------------------------------------------------------------------
# Utilitários internos
# ---------------------------------------------------------------------------


def _log(table: str, con) -> None:
    n = con.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
    print(f"  {table:<30} {n:>6} linhas")


def _tabela_existe(con, table: str) -> bool:
    return con.execute(text(
        "SELECT COUNT(*) FROM information_schema.tables"
        " WHERE table_schema = 'public' AND table_name = :t"
    ), {"t": table}).scalar() > 0


# ---------------------------------------------------------------------------
# Drop (ordem inversa às FKs)
# ---------------------------------------------------------------------------


def _drop_all(con) -> None:
    for view in ["vw_mobilidade_clima"]:
        con.execute(text(f"DROP VIEW IF EXISTS {view}"))
    for table in [
        "fact_clima_horario", "fact_viagem", "fact_posicao_veiculo",
        "dim_flags_veiculo", "dim_condicao_clima",
        "dim_horario", "dim_shape", "dim_parada_rota", "dim_parada", "dim_rota",
        "dim_veiculo", "dim_bairro", "dim_tempo",
        # legado de execuções anteriores
        "fact_clima_atual", "fact_clima_diario", "fact_clima_horario", "dim_fonte_clima",
    ]:
        con.execute(text(f"DROP TABLE IF EXISTS {table} CASCADE"))


# ---------------------------------------------------------------------------
# Dimensões
# ---------------------------------------------------------------------------


def _dim_tempo(con) -> None:
    """Granularidade: 1 minuto. Hierarquias: minuto → 15 min → hora → período → dia → mês → ano."""
    con.execute(text("""
    CREATE TABLE dim_tempo AS
    SELECT
        (
            EXTRACT(YEAR  FROM d)::BIGINT * 100000000
            + EXTRACT(MONTH FROM d)::BIGINT * 1000000
            + EXTRACT(DAY   FROM d)::BIGINT * 10000
            + h::BIGINT * 100 + m::BIGINT
        ) AS tempo_sk,
        d                                                AS data_completa,
        EXTRACT(YEAR  FROM d)::INT                       AS ano,
        EXTRACT(MONTH FROM d)::INT                       AS mes,
        EXTRACT(DAY   FROM d)::INT                       AS dia,
        EXTRACT(DOW   FROM d)::INT                       AS dia_semana_num,
        CASE EXTRACT(DOW FROM d)::INT
            WHEN 0 THEN 'Domingo'
            WHEN 1 THEN 'Segunda-feira'
            WHEN 2 THEN 'Terça-feira'
            WHEN 3 THEN 'Quarta-feira'
            WHEN 4 THEN 'Quinta-feira'
            WHEN 5 THEN 'Sexta-feira'
            WHEN 6 THEN 'Sábado'
        END                                              AS dia_semana_nome,
        EXTRACT(DOW FROM d)::INT IN (0, 6)              AS eh_fim_semana,
        h                                                AS hora,
        m                                                AS minuto,
        h * 4 + m / 15                                   AS bucket_15min_id,
        lpad(h::text, 2, '0') || ':' || lpad(((m/15)*15)::text, 2, '0') AS bucket_15min_label,
        CASE
            WHEN h < 6  THEN 'Madrugada'
            WHEN h < 12 THEN 'Manhã'
            WHEN h < 18 THEN 'Tarde'
            ELSE             'Noite'
        END AS periodo_dia
    FROM (
        SELECT generate_series(min_data, max_data, '1 day')::DATE AS d
        FROM (
            SELECT
                COALESCE(MIN(d), CURRENT_DATE) AS min_data,
                COALESCE(MAX(d), CURRENT_DATE) AS max_data
            FROM (
                SELECT (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo')::DATE AS d
                FROM stg_posicao
                UNION ALL
                SELECT (to_timestamp(valido_em) AT TIME ZONE 'America/Sao_Paulo')::DATE AS d
                FROM stg_clima_horaria
            ) todas_datas
        ) intervalo
    ) datas
    CROSS JOIN generate_series(0, 23) AS s_hora(h)
    CROSS JOIN generate_series(0, 59) AS s_minuto(m)
    """))
    con.execute(text("ALTER TABLE dim_tempo ADD PRIMARY KEY (tempo_sk)"))
    _log("dim_tempo", con)


def _dim_veiculo(con) -> None:
    con.execute(text("""
    CREATE TABLE dim_veiculo AS
    SELECT ROW_NUMBER() OVER (ORDER BY id_veiculo) AS veiculo_sk, id_veiculo
    FROM (SELECT DISTINCT id_veiculo FROM stg_posicao) t
    """))
    con.execute(text("ALTER TABLE dim_veiculo ADD PRIMARY KEY (veiculo_sk)"))
    _log("dim_veiculo", con)


def _dim_bairro(con) -> None:
    """197 bairros de São Carlos. Fonte: OpenStreetMap via Overpass API."""
    con.execute(text("""
    CREATE TABLE dim_bairro AS
    SELECT
        bairro_sk,
        nome,
        tipo_osm,
        latitude,
        longitude,
        osm_id,
        'São Carlos' AS cidade,
        'SP'         AS estado
    FROM stg_bairro
    WHERE latitude  IS NOT NULL
      AND longitude IS NOT NULL
    """))
    con.execute(text("ALTER TABLE dim_bairro ADD PRIMARY KEY (bairro_sk)"))
    _log("dim_bairro", con)


def _dim_flags_veiculo(con) -> None:
    """Dimensão bugiganga: 4 × 2 × 8 = 64 combinações de categoria/chegando/direção."""
    combos = [
        (c, h, d)
        for c in ["No horário", "Atraso leve", "Atraso moderado", "Atraso severo"]
        for h in [True, False]
        for d in ["N", "NE", "L", "SE", "S", "SO", "O", "NO"]
    ]
    vals = ", ".join(
        f"({sk}, '{cat}', {str(cheg).upper()}, '{card}')"
        for sk, (cat, cheg, card) in enumerate(combos, start=1)
    )
    con.execute(text(f"""
    CREATE TABLE dim_flags_veiculo AS
    SELECT * FROM (VALUES {vals})
    AS t(flags_sk, categoria_atraso, eh_chegando, direcao_cardinal)
    """))
    con.execute(text("ALTER TABLE dim_flags_veiculo ADD PRIMARY KEY (flags_sk)"))
    con.execute(text("CREATE INDEX ON dim_flags_veiculo (categoria_atraso, eh_chegando, direcao_cardinal)"))
    _log("dim_flags_veiculo", con)


def _dim_condicao_clima(con) -> None:
    """Descrições textuais dos códigos WMO (World Meteorological Organization)."""
    con.execute(text("""
    CREATE TABLE dim_condicao_clima (
        condicao_sk BIGINT  PRIMARY KEY,
        codigo_wmo  INTEGER UNIQUE,
        descricao   TEXT    NOT NULL
    )
    """))
    rows = [{"sk": 0, "code": None, "desc": "Não informado"}]
    rows.extend({"sk": code + 1, "code": code, "desc": desc} for code, desc in _WMO.items())
    con.execute(text("INSERT INTO dim_condicao_clima VALUES (:sk, :code, :desc)"), rows)
    _log("dim_condicao_clima", con)


def _dim_rota_opcional(con) -> None:
    """Rota/horário/shape — requerem tools/bus/data/. Pulados se ausentes."""
    if not _tabela_existe(con, "stg_routes"):
        print("  dim_rota / dim_horario / dim_shape: stg_routes ausente, pulando")
        return

    con.execute(text("""
    CREATE TABLE dim_rota AS
    SELECT
        ROW_NUMBER() OVER (ORDER BY route_id, direction_id, trip_id) AS rota_sk,
        route_id     AS id_rota,
        short_name   AS nome_curto,
        long_name    AS nome_rota,
        trip_id      AS id_viagem,
        trip_desc    AS descricao_viagem,
        direction_id AS id_direcao,
        CASE direction_id WHEN 0 THEN 'Ida' ELSE 'Volta' END AS descricao_direcao,
        ac           AS ar_condicionado
    FROM stg_routes
    """))
    _log("dim_rota", con)

    if _tabela_existe(con, "stg_schedules"):
        con.execute(text("""
        CREATE TABLE dim_horario AS
        SELECT
            ROW_NUMBER() OVER (ORDER BY route_id, direction_id, service_id, dep_time) AS horario_sk,
            route_id     AS id_rota,
            direction_id AS id_direcao,
            service_id   AS id_servico,
            service_desc AS descricao_servico,
            valid_from::DATE AS vigente_de,
            valid_to::DATE   AS vigente_ate,
            sun AS domingo, mon AS segunda, tue AS terca,
            wed AS quarta,  thu AS quinta,  fri AS sexta, sat AS sabado,
            dep_time AS horario_partida,
            arr_time AS horario_chegada,
            extra    AS extra
        FROM stg_schedules
        """))
        _log("dim_horario", con)

    if _tabela_existe(con, "stg_shapes"):
        con.execute(text("""
        CREATE TABLE dim_shape AS
        SELECT trip_id AS id_viagem, shape_encoded AS geometria_encoded
        FROM stg_shapes
        """))
        _log("dim_shape", con)


def _dim_parada_opcional(con) -> None:
    """Paradas e sequência por rota — requerem tools/bus/data/. Pulados se ausentes."""
    if not _tabela_existe(con, "stg_stops"):
        print("  dim_parada / dim_parada_rota: stg_stops ausente, pulando")
        return

    con.execute(text("""
    CREATE TABLE dim_parada AS
    SELECT
        stop_id  AS id_parada,
        name     AS nome,
        lat      AS latitude,
        lng      AS longitude
    FROM stg_stops
    ORDER BY stop_id
    """))
    _log("dim_parada", con)

    if _tabela_existe(con, "stg_route_stops"):
        con.execute(text("""
        CREATE TABLE dim_parada_rota AS
        SELECT
            route_id     AS id_rota,
            trip_id      AS id_viagem,
            stop_id      AS id_parada,
            position     AS posicao,
            int_seconds  AS segundos_intervalo,
            wait_seconds AS segundos_espera
        FROM stg_route_stops
        ORDER BY route_id, trip_id, position
        """))
        _log("dim_parada_rota", con)


# ---------------------------------------------------------------------------
# Fatos
# ---------------------------------------------------------------------------


def _fact_posicao_veiculo(con) -> None:
    """
    Grão: captura de posição de um veículo num instante.
    Spatial join Haversine: cada posição recebe o bairro cujo centroide é mais próximo.
    Dimensão degenerada: horario_inicio.
    """
    con.execute(text("""
    CREATE TABLE fact_posicao_veiculo AS
    WITH enriquecido AS (
        SELECT
            *,
            (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo') AS capturado_em,
            (
                EXTRACT(YEAR   FROM (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 100000000
                + EXTRACT(MONTH  FROM (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 1000000
                + EXTRACT(DAY    FROM (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 10000
                + EXTRACT(HOUR   FROM (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 100
                + EXTRACT(MINUTE FROM (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo'))::BIGINT
            ) AS tempo_sk,
            CASE
                WHEN atraso_seg <= 60  THEN 'No horário'
                WHEN atraso_seg <= 180 THEN 'Atraso leve'
                WHEN atraso_seg <= 300 THEN 'Atraso moderado'
                ELSE 'Atraso severo'
            END AS categoria_atraso,
            perc_percorrido >= 90 AS eh_chegando,
            CASE
                WHEN direcao_graus < 23  OR direcao_graus >= 338 THEN 'N'
                WHEN direcao_graus < 68  THEN 'NE'
                WHEN direcao_graus < 113 THEN 'L'
                WHEN direcao_graus < 158 THEN 'SE'
                WHEN direcao_graus < 203 THEN 'S'
                WHEN direcao_graus < 248 THEN 'SO'
                WHEN direcao_graus < 293 THEN 'O'
                ELSE 'NO'
            END AS direcao_cardinal
        FROM stg_posicao
    ),
    posicoes_unicas AS (
        SELECT DISTINCT latitude, longitude FROM enriquecido
    ),
    dist_bairro AS (
        SELECT
            p.latitude, p.longitude,
            b.bairro_sk,
            2.0 * 6371.0 * asin(sqrt(
                power(sin(radians((b.latitude  - p.latitude)  / 2.0)), 2)
                + cos(radians(p.latitude)) * cos(radians(b.latitude))
                  * power(sin(radians((b.longitude - p.longitude) / 2.0)), 2)
            )) AS dist_km
        FROM posicoes_unicas p
        CROSS JOIN dim_bairro b
    ),
    bairro_mais_proximo AS (
        SELECT DISTINCT ON (latitude, longitude)
            latitude, longitude, bairro_sk, dist_km AS dist_bairro_km
        FROM dist_bairro
        ORDER BY latitude, longitude, dist_km ASC
    )
    SELECT
        e.tempo_sk,
        v.veiculo_sk,
        f.flags_sk,
        nb.bairro_sk,
        e.horario_inicio,
        e.capturado_em,
        e.latitude,
        e.longitude,
        e.direcao_graus,
        e.id_viagem,
        e.perc_percorrido,
        e.atraso_seg,
        ROUND((e.atraso_seg / 60.0)::NUMERIC, 2) AS atraso_min,
        nb.dist_bairro_km,
        e.sequencia
    FROM enriquecido e
    JOIN dim_veiculo         v  ON v.id_veiculo       = e.id_veiculo
    JOIN dim_flags_veiculo   f  ON f.categoria_atraso = e.categoria_atraso
                               AND f.eh_chegando      = e.eh_chegando
                               AND f.direcao_cardinal = e.direcao_cardinal
    JOIN bairro_mais_proximo nb ON nb.latitude  = e.latitude
                               AND nb.longitude = e.longitude
    """))
    _log("fact_posicao_veiculo", con)
    top = con.execute(text("""
    SELECT b.nome, COUNT(*) AS capturas, ROUND(AVG(dist_bairro_km)::NUMERIC, 3) AS dist_media_km
    FROM fact_posicao_veiculo p
    JOIN dim_bairro b ON b.bairro_sk = p.bairro_sk
    GROUP BY b.nome ORDER BY capturas DESC LIMIT 8
    """)).fetchall()
    print("     Top bairros:")
    for r in top:
        print(f"       {r[0]:<40} {int(r[1]):>4} capturas  dist_média={float(r[2]):.3f} km")


def _fact_viagem(con) -> None:
    """
    Grão: viagem completa de um veículo (veiculo + horario_inicio + data).
    Derivado por agregação de fact_posicao_veiculo. Dimensão degenerada: horario_inicio.
    """
    con.execute(text("""
    CREATE TABLE fact_viagem AS
    WITH ultimo_atraso AS (
        SELECT DISTINCT ON (veiculo_sk, horario_inicio)
            veiculo_sk, horario_inicio, atraso_seg AS atraso_final_seg
        FROM fact_posicao_veiculo
        ORDER BY veiculo_sk, horario_inicio, capturado_em DESC
    ),
    viagens AS (
        SELECT
            p.veiculo_sk,
            t.data_completa,
            p.horario_inicio,
            MIN(p.tempo_sk)                              AS tempo_sk,
            COUNT(*)                                     AS num_capturas,
            ROUND(AVG(p.atraso_seg)::NUMERIC, 1)        AS atraso_medio_seg,
            MIN(p.atraso_seg)                            AS atraso_minimo_seg,
            MAX(p.atraso_seg)                            AS atraso_maximo_seg,
            MIN(p.perc_percorrido)                       AS perc_inicio,
            MAX(p.perc_percorrido)                       AS perc_fim
        FROM fact_posicao_veiculo p
        JOIN dim_tempo t ON t.tempo_sk = p.tempo_sk
        GROUP BY p.veiculo_sk, t.data_completa, p.horario_inicio
    )
    SELECT
        ROW_NUMBER() OVER (ORDER BY v.veiculo_sk, v.data_completa, v.horario_inicio) AS viagem_sk,
        v.veiculo_sk,
        v.tempo_sk,
        v.horario_inicio,
        v.data_completa,
        v.num_capturas,
        v.atraso_medio_seg,
        v.atraso_minimo_seg,
        v.atraso_maximo_seg,
        u.atraso_final_seg,
        ROUND((v.atraso_medio_seg  / 60.0)::NUMERIC, 2) AS atraso_medio_min,
        ROUND((v.atraso_maximo_seg / 60.0)::NUMERIC, 2) AS atraso_maximo_min,
        v.perc_inicio,
        v.perc_fim
    FROM viagens v
    JOIN ultimo_atraso u ON u.veiculo_sk = v.veiculo_sk AND u.horario_inicio = v.horario_inicio
    """))
    _log("fact_viagem", con)


def _fact_clima_horario(con) -> None:
    """
    Grão: leitura climática ERA5 por bairro por hora.
    valido_em é unix timestamp (INT64); tempo_sk alinhado na hora exata (minuto = 00).
    """
    con.execute(text("""
    CREATE TABLE fact_clima_horario AS
    SELECT
        ROW_NUMBER() OVER (ORDER BY c.bairro_sk, c.valido_em) AS clima_sk,
        (
            EXTRACT(YEAR  FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 100000000
            + EXTRACT(MONTH FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 1000000
            + EXTRACT(DAY   FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 10000
            + EXTRACT(HOUR  FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 100
        ) AS tempo_sk,
        c.bairro_sk,
        COALESCE(cond.condicao_sk, 0)             AS condicao_sk,
        to_timestamp(c.valido_em)                 AS valido_em_ts,
        c.coletado_em,
        c.temperatura_2m,
        c.umidade_relativa_pct,
        c.temperatura_aparente,
        c.precipitacao_mm,
        c.chuva_mm,
        c.codigo_wmo,
        c.velocidade_vento_kmh,
        c.direcao_vento_graus
    FROM stg_clima_horaria c
    LEFT JOIN dim_condicao_clima cond ON cond.codigo_wmo = c.codigo_wmo
    """))
    con.execute(text("ALTER TABLE fact_clima_horario ADD PRIMARY KEY (clima_sk)"))
    con.execute(text("ALTER TABLE fact_clima_horario ADD FOREIGN KEY (bairro_sk)   REFERENCES dim_bairro(bairro_sk)"))
    con.execute(text("ALTER TABLE fact_clima_horario ADD FOREIGN KEY (condicao_sk) REFERENCES dim_condicao_clima(condicao_sk)"))
    con.execute(text("ALTER TABLE fact_clima_horario ADD FOREIGN KEY (tempo_sk)    REFERENCES dim_tempo(tempo_sk)"))
    con.execute(text("CREATE INDEX ON fact_clima_horario (bairro_sk, valido_em_ts)"))
    _log("fact_clima_horario", con)


# ---------------------------------------------------------------------------
# Resumo
# ---------------------------------------------------------------------------


def _summary(con) -> None:
    tables = [
        "dim_tempo", "dim_veiculo", "dim_bairro", "dim_flags_veiculo", "dim_condicao_clima",
        "dim_rota", "dim_parada", "dim_parada_rota", "dim_horario", "dim_shape",
        "fact_posicao_veiculo", "fact_viagem", "fact_clima_horario",
    ]
    print(f"\n  {'Tabela':<30} {'Linhas':>8}")
    print(f"  {'-'*30} {'-'*8}")
    total = 0
    for t in tables:
        if not _tabela_existe(con, t):
            continue
        n = con.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
        total += n
        print(f"  {t:<30} {n:>8}")
    print(f"  {'TOTAL':<30} {total:>8}")


if __name__ == "__main__":
    build()
