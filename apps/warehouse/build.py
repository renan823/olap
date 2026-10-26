#!/usr/bin/env python3
"""
DW OLAP — Mobilidade Urbana em São Carlos SP
ETL: Mobilibus + OpenStreetMap + Open-Meteo (Parquet) → PostgreSQL

Star schemas
  1. fact_posicao_veiculo → dim_tempo, dim_veiculo, dim_bairro, dim_flags_veiculo
                             dimensão degenerada: start_time
  2. fact_viagem          → dim_tempo, dim_veiculo (derivado de fact_posicao_veiculo)
  3. fact_clima_atual / fact_clima_horario / fact_clima_diario
                         → dim_tempo, dim_bairro, dim_condicao_clima, dim_fonte_clima

Constelação: dim_tempo e dim_bairro são compartilhados entre os fatos.

Spatial join:
  dim_bairro carregado de adresses/data/neighborhoods_clean.parquet (OSM real).
  Cada posição de ônibus recebe o bairro mais próximo via distância Haversine
  calculada sobre os centroides dos bairros.

Conexão: variável de ambiente DATABASE_URL (postgres://user:pass@host:5432/db)
"""

import glob
import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from weather import load_staging as load_weather_staging, drop_dependents, build_weather

BASE = Path(__file__).parent.parent
PARQUET_GLOB = str(BASE / "bus" / "data" / "2*.parquet")
NEIGHBORHOODS_PKT = str(BASE / "adresses" / "data" / "neighborhoods_clean.parquet")
STOPS_PKT = str(BASE / "bus" / "data" / "stops.parquet")
ROUTE_STOPS_PKT = str(BASE / "bus" / "data" / "route_stops.parquet")
ROUTES_PKT = str(BASE / "bus" / "data" / "routes.parquet")
SCHEDULES_PKT = str(BASE / "bus" / "data" / "schedules.parquet")
SHAPES_PKT = str(BASE / "bus" / "data" / "shapes.parquet")
WEATHER_DIR = Path(os.environ.get("WEATHER_DATA_DIR", str(BASE / "weather" / "data")))


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def build() -> None:
    load_dotenv()

    db_url = (
        os.environ["DATABASE_URL"]
        .replace("postgresql://", "postgresql+psycopg2://", 1)
        .replace("postgres://", "postgresql+psycopg2://", 1)
    )
    engine = create_engine(db_url)

    print("=== Staging ===")
    _load_staging(db_url, engine)

    print("\n=== Dimensões ===")
    with engine.begin() as con:
        # Os nomes dos snapshots de ônibus usam o horário local de São Carlos.
        con.execute(text("SET LOCAL TIME ZONE 'America/Sao_Paulo'"))
        drop_dependents(con)
        _dim_tempo(con)
        _dim_veiculo(con)
        _dim_rota(con)
        _dim_bairro(con)
        _dim_parada(con)
        _dim_flags_veiculo(con)
        _dim_horario(con)
        _dim_shape(con)

        print("\n=== Fatos ===")
        _fact_posicao_veiculo(con)
        _fact_viagem(con)
        build_weather(con)

        print("\n=== Resumo ===")
        _summary(con)

    print("\nWarehouse salvo no PostgreSQL")


# ---------------------------------------------------------------------------
# Staging — carrega parquets em tabelas temporárias
# ---------------------------------------------------------------------------


def _load_staging(db_url: str, engine) -> None:
    parquet_files = sorted(glob.glob(PARQUET_GLOB))
    if parquet_files:
        dfs = []
        for f in parquet_files:
            df = pd.read_parquet(f)
            df["filename"] = os.path.basename(f)
            dfs.append(df)
        raw_df = pd.concat(dfs, ignore_index=True)
        # Capturas legadas anteriores à descoberta de trips não têm trip_id.
        if "trip_id" not in raw_df:
            raw_df["trip_id"] = pd.Series(pd.NA, index=raw_df.index, dtype="string")
        raw_df.to_sql("stg_posicao", db_url, if_exists="replace", index=False)
        print(f"  stg_posicao                    {len(raw_df):>6} linhas")
    else:
        print("  stg_posicao: nenhum arquivo encontrado")

    nbhd_df = pd.read_parquet(NEIGHBORHOODS_PKT)
    nbhd_df.to_sql("stg_bairro", db_url, if_exists="replace", index=False)
    print(f"  stg_bairro                     {len(nbhd_df):>6} linhas")

    stops_df = pd.read_parquet(STOPS_PKT)
    stops_df.to_sql("stg_stops", db_url, if_exists="replace", index=False)
    print(f"  stg_stops                      {len(stops_df):>6} linhas")

    route_stops_df = pd.read_parquet(ROUTE_STOPS_PKT)
    route_stops_df.to_sql("stg_route_stops", db_url, if_exists="replace", index=False)
    print(f"  stg_route_stops                {len(route_stops_df):>6} linhas")

    routes_df = pd.read_parquet(ROUTES_PKT)
    routes_df.to_sql("stg_routes", db_url, if_exists="replace", index=False)
    print(f"  stg_routes                     {len(routes_df):>6} linhas")

    schedules_df = pd.read_parquet(SCHEDULES_PKT)
    schedules_df.to_sql("stg_schedules", db_url, if_exists="replace", index=False)
    print(f"  stg_schedules                  {len(schedules_df):>6} linhas")

    shapes_df = pd.read_parquet(SHAPES_PKT)
    shapes_df.to_sql("stg_shapes", db_url, if_exists="replace", index=False)
    print(f"  stg_shapes                     {len(shapes_df):>6} linhas")
    load_weather_staging(engine, WEATHER_DIR, nbhd_df)


# ---------------------------------------------------------------------------
# Dimensões
# ---------------------------------------------------------------------------


def _dim_tempo(con) -> None:
    """
    Dimensão temporal completa para o dia monitorado.
    Granularidade: 1 minuto.
    Hierarquias: minuto → bucket_15min → hora → periodo_dia → dia → mês → ano
    """
    con.execute(text("DROP TABLE IF EXISTS dim_tempo"))
    con.execute(
        text("""
    CREATE TABLE dim_tempo AS
    SELECT
        (
            EXTRACT(YEAR  FROM d)::BIGINT * 100000000
            + EXTRACT(MONTH FROM d)::BIGINT * 1000000
            + EXTRACT(DAY   FROM d)::BIGINT * 10000
            + h::BIGINT * 100 + m::BIGINT
        ) AS tempo_sk,
        d                                           AS data_completa,
        EXTRACT(YEAR  FROM d)::INT                  AS ano,
        EXTRACT(MONTH FROM d)::INT                  AS mes,
        EXTRACT(DAY   FROM d)::INT                  AS dia,
        EXTRACT(DOW   FROM d)::INT                  AS dia_semana_num,
        to_char(d, 'FMDay')                         AS dia_semana_nome,
        EXTRACT(DOW   FROM d)::INT IN (0, 6)        AS eh_fim_semana,
        h                                           AS hora,
        m                                           AS minuto,
        h * 4 + m / 15                              AS bucket_15min_id,
        lpad(h::text, 2, '0') || ':'
            || lpad(((m / 15) * 15)::text, 2, '0') AS bucket_15min_label,
        CASE
            WHEN h < 6  THEN 'Madrugada'
            WHEN h < 12 THEN 'Manhã'
            WHEN h < 18 THEN 'Tarde'
            ELSE 'Noite'
        END AS periodo_dia
    FROM (
        SELECT generate_series(min_date, max_date, '1 day')::DATE AS d
        FROM (
            SELECT MIN(day) AS min_date, MAX(day) AS max_date
            FROM (
                SELECT to_timestamp(substring(filename FROM '[0-9]{8}_[0-9]{6}'),
                       'YYYYMMDD_HH24MISS')::DATE AS day FROM stg_posicao
                UNION ALL SELECT valid_at::DATE FROM stg_clima_current
                UNION ALL SELECT valid_at::DATE FROM stg_clima_hourly
                UNION ALL SELECT valid_at::DATE FROM stg_clima_daily
            ) all_dates
        ) t
    ) dates
    CROSS JOIN generate_series(0, 23) AS h_series(h)
    CROSS JOIN generate_series(0, 59) AS m_series(m)
    """)
    )
    con.execute(text("ALTER TABLE dim_tempo ADD PRIMARY KEY (tempo_sk)"))
    _log("dim_tempo", con)


def _dim_veiculo(con) -> None:
    con.execute(text("DROP TABLE IF EXISTS dim_veiculo"))
    con.execute(
        text("""
    CREATE TABLE dim_veiculo AS
    SELECT ROW_NUMBER() OVER (ORDER BY vehicle_id) AS veiculo_sk, vehicle_id
    FROM (SELECT DISTINCT vehicle_id FROM stg_posicao) t
    """)
    )
    _log("dim_veiculo", con)


def _dim_rota(con) -> None:
    """Hierarquia: trip → rota → linha. Fonte: bus/data/routes.parquet (Mobilibus API)."""
    con.execute(text("DROP TABLE IF EXISTS dim_rota"))
    con.execute(
        text("""
    CREATE TABLE dim_rota AS
    SELECT
        ROW_NUMBER() OVER (ORDER BY route_id, direction_id, trip_id) AS rota_sk,
        route_id,
        short_name,
        long_name  AS route_name,
        trip_id,
        trip_desc,
        direction_id,
        CASE direction_id WHEN 0 THEN 'Ida' ELSE 'Volta' END AS direction_desc,
        ac
    FROM stg_routes
    """)
    )
    _log("dim_rota", con)


def _dim_bairro(con) -> None:
    """
    Dimensão bairro. Fonte: adresses/data/neighborhoods_clean.parquet (OSM).
    Hierarquia: bairro → cidade → estado.
    """
    con.execute(text("DROP TABLE IF EXISTS dim_bairro"))
    con.execute(
        text("""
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
    """)
    )
    con.execute(text("ALTER TABLE dim_bairro ADD PRIMARY KEY (bairro_sk)"))
    _log("dim_bairro", con)


def _dim_parada(con) -> None:
    """
    Dimensão parada. Fonte: bus/data/stops.parquet + route_stops.parquet.
    Hierarquia: parada → rota → linha.
    """
    con.execute(text("DROP TABLE IF EXISTS dim_parada"))
    con.execute(
        text("""
    CREATE TABLE dim_parada AS
    SELECT
        stop_id,
        name    AS nome,
        lat     AS latitude,
        lng     AS longitude
    FROM stg_stops
    ORDER BY stop_id
    """)
    )
    _log("dim_parada", con)

    con.execute(text("DROP TABLE IF EXISTS dim_parada_rota"))
    con.execute(
        text("""
    CREATE TABLE dim_parada_rota AS
    SELECT
        route_id,
        trip_id,
        stop_id,
        position,
        int_seconds,
        wait_seconds
    FROM stg_route_stops
    ORDER BY route_id, trip_id, position
    """)
    )
    _log("dim_parada_rota", con)


def _dim_horario(con) -> None:
    """
    Horários programados de todas as rotas.
    Fonte: bus/data/schedules.parquet (Mobilibus timetable API).
    Permite comparar horário previsto (dep_time) com start_time real de fact_posicao_veiculo.
    """
    con.execute(text("DROP TABLE IF EXISTS dim_horario"))
    con.execute(
        text("""
    CREATE TABLE dim_horario AS
    SELECT
        ROW_NUMBER() OVER (ORDER BY route_id, direction_id, service_id, dep_time) AS horario_sk,
        route_id,
        direction_id,
        service_id,
        service_desc,
        valid_from::DATE AS valid_from,
        valid_to::DATE   AS valid_to,
        sun, mon, tue, wed, thu, fri, sat,
        dep_time,
        arr_time,
        extra
    FROM stg_schedules
    """)
    )
    _log("dim_horario", con)


def _dim_shape(con) -> None:
    """Geometria codificada (Google Polyline) de cada trip. Fonte: trip-details API."""
    con.execute(text("DROP TABLE IF EXISTS dim_shape"))
    con.execute(
        text("""
    CREATE TABLE dim_shape AS
    SELECT trip_id, shape_encoded
    FROM stg_shapes
    """)
    )
    _log("dim_shape", con)


def _dim_flags_veiculo(con) -> None:
    """
    Tabela bugiganga: combina 3 flags categóricos (4 × 2 × 8 = 64 combinações).
      - categoria_atraso : No horário | Atraso leve | Atraso moderado | Atraso severo
      - eh_chegando      : perc_travelled >= 90%
      - direcao_cardinal : N / NE / L / SE / S / SO / O / NO
    """
    combos = [
        (c, h, d)
        for c in ["No horário", "Atraso leve", "Atraso moderado", "Atraso severo"]
        for h in [True, False]
        for d in ["N", "NE", "L", "SE", "S", "SO", "O", "NO"]
    ]
    rows = [
        (sk, cat, cheg, card) for sk, (cat, cheg, card) in enumerate(combos, start=1)
    ]
    vals = ", ".join(f"({r[0]}, '{r[1]}', {str(r[2]).upper()}, '{r[3]}')" for r in rows)
    con.execute(text("DROP TABLE IF EXISTS dim_flags_veiculo"))
    con.execute(
        text(f"""
    CREATE TABLE dim_flags_veiculo AS
    SELECT * FROM (VALUES {vals})
    AS t(flags_sk, categoria_atraso, eh_chegando, direcao_cardinal)
    """)
    )
    _log("dim_flags_veiculo", con)


# ---------------------------------------------------------------------------
# Fatos
# ---------------------------------------------------------------------------


def _fact_posicao_veiculo(con) -> None:
    """
    Grão: captura de posição de um veículo em um instante.
    Dimensão degenerada: start_time.

    Spatial join (Haversine nearest centroid):
      Para cada posição (lat, lng), encontra o bairro em dim_bairro
      com menor distância ao centróide.

    Fatos:
      delay_seg      — aditivo
      delay_min      — aditivo, derivado (delay_seg / 60)
      perc_travelled — semiaditivo
      dist_bairro_km — semiaditivo
    """
    con.execute(text("DROP TABLE IF EXISTS fact_posicao_veiculo"))
    con.execute(
        text("""
    CREATE TABLE fact_posicao_veiculo AS
    WITH raw AS (
        SELECT
            *,
            to_timestamp(
                substring(filename FROM '[0-9]{8}_[0-9]{6}'),
                'YYYYMMDD_HH24MISS'
            ) AS snapshot_ts
        FROM stg_posicao
    ),
    enriched AS (
        SELECT
            r.*,
            (
                EXTRACT(YEAR   FROM r.snapshot_ts::DATE)::BIGINT * 100000000
                + EXTRACT(MONTH  FROM r.snapshot_ts::DATE)::BIGINT * 1000000
                + EXTRACT(DAY    FROM r.snapshot_ts::DATE)::BIGINT * 10000
                + EXTRACT(HOUR   FROM r.snapshot_ts)::BIGINT * 100
                + EXTRACT(MINUTE FROM r.snapshot_ts)::BIGINT
            ) AS tempo_sk,
            CASE
                WHEN r.delay <= 60  THEN 'No horário'
                WHEN r.delay <= 180 THEN 'Atraso leve'
                WHEN r.delay <= 300 THEN 'Atraso moderado'
                ELSE 'Atraso severo'
            END AS categoria_atraso,
            r.perc_travelled >= 90 AS eh_chegando,
            CASE
                WHEN r.heading < 23  OR r.heading >= 338 THEN 'N'
                WHEN r.heading < 68  THEN 'NE'
                WHEN r.heading < 113 THEN 'L'
                WHEN r.heading < 158 THEN 'SE'
                WHEN r.heading < 203 THEN 'S'
                WHEN r.heading < 248 THEN 'SO'
                WHEN r.heading < 293 THEN 'O'
                ELSE 'NO'
            END AS direcao_cardinal
        FROM raw r
    ),
    unique_positions AS (
        SELECT DISTINCT lat, lng FROM enriched
    ),
    pos_bairro_dist AS (
        SELECT
            p.lat,
            p.lng,
            b.bairro_sk,
            2.0 * 6371.0 * asin(sqrt(
                power(sin(radians((b.latitude - p.lat) / 2.0)), 2)
                + cos(radians(p.lat)) * cos(radians(b.latitude))
                  * power(sin(radians((b.longitude - p.lng) / 2.0)), 2)
            )) AS dist_km
        FROM unique_positions p
        CROSS JOIN dim_bairro b
    ),
    nearest_bairro AS (
        SELECT DISTINCT ON (lat, lng)
            lat, lng, bairro_sk, dist_km AS dist_bairro_km
        FROM pos_bairro_dist
        ORDER BY lat, lng, dist_km ASC
    )
    SELECT
        e.tempo_sk,
        v.veiculo_sk,
        f.flags_sk,
        nb.bairro_sk,
        e.start_time,
        e.snapshot_ts,
        e.lat,
        e.lng,
        e.heading,
        e.trip_id,
        e.perc_travelled,
        e.delay        AS delay_seg,
        e.delay / 60.0 AS delay_min,
        nb.dist_bairro_km,
        e.seq
    FROM enriched e
    JOIN dim_veiculo       v  ON v.vehicle_id       = e.vehicle_id
    JOIN dim_flags_veiculo f  ON f.categoria_atraso = e.categoria_atraso
                              AND f.eh_chegando      = e.eh_chegando
                              AND f.direcao_cardinal  = e.direcao_cardinal
    JOIN nearest_bairro    nb ON nb.lat = e.lat AND nb.lng = e.lng
    """)
    )
    _log("fact_posicao_veiculo", con)

    top = con.execute(
        text("""
    SELECT b.nome, COUNT(*) AS capturas, ROUND(AVG(dist_bairro_km)::NUMERIC, 3) AS dist_media_km
    FROM fact_posicao_veiculo p
    JOIN dim_bairro b ON b.bairro_sk = p.bairro_sk
    GROUP BY b.nome ORDER BY capturas DESC LIMIT 8
    """)
    ).fetchall()
    print("     Top bairros por capturas:")
    for r in top:
        print(
            f"       {r[0]:<40} {int(r[1]):>4} capturas  dist_média={float(r[2]):.3f} km"
        )


def _fact_viagem(con) -> None:
    """
    Grão: viagem completa de um veículo (veiculo_sk + start_time + data).
    Derivado por agregação de fact_posicao_veiculo.
    Dimensão degenerada: start_time.

    Fatos:
      delay_medio_seg  — semiaditivo
      delay_maximo_seg — aditivo
      delay_final_seg  — semiaditivo (último registro da viagem por snapshot_ts)
    """
    con.execute(text("DROP TABLE IF EXISTS fact_viagem"))
    con.execute(
        text("""
    CREATE TABLE fact_viagem AS
    WITH last_delay AS (
        SELECT DISTINCT ON (veiculo_sk, start_time)
            veiculo_sk, start_time, delay_seg AS delay_final_seg
        FROM fact_posicao_veiculo
        ORDER BY veiculo_sk, start_time, snapshot_ts DESC
    ),
    trips AS (
        SELECT
            p.veiculo_sk,
            t.data_completa,
            p.start_time,
            MIN(p.tempo_sk)                     AS tempo_sk,
            COUNT(*)                             AS num_capturas,
            ROUND(AVG(p.delay_seg)::NUMERIC, 1) AS delay_medio_seg,
            MIN(p.delay_seg)                     AS delay_minimo_seg,
            MAX(p.delay_seg)                     AS delay_maximo_seg,
            MIN(p.perc_travelled)                AS perc_inicio,
            MAX(p.perc_travelled)                AS perc_fim
        FROM fact_posicao_veiculo p
        JOIN dim_tempo t ON t.tempo_sk = p.tempo_sk
        GROUP BY p.veiculo_sk, t.data_completa, p.start_time
    )
    SELECT
        ROW_NUMBER() OVER (ORDER BY tr.veiculo_sk, tr.data_completa, tr.start_time) AS viagem_sk,
        tr.veiculo_sk,
        tr.tempo_sk,
        tr.start_time,
        tr.data_completa,
        tr.num_capturas,
        tr.delay_medio_seg,
        tr.delay_minimo_seg,
        tr.delay_maximo_seg,
        ld.delay_final_seg,
        ROUND((tr.delay_medio_seg  / 60.0)::NUMERIC, 2) AS delay_medio_min,
        ROUND((tr.delay_maximo_seg / 60.0)::NUMERIC, 2) AS delay_maximo_min,
        tr.perc_inicio,
        tr.perc_fim
    FROM trips tr
    JOIN last_delay ld ON ld.veiculo_sk = tr.veiculo_sk AND ld.start_time = tr.start_time
    """)
    )
    _log("fact_viagem", con)


# ---------------------------------------------------------------------------
# Utilitários
# ---------------------------------------------------------------------------


def _log(table: str, con) -> None:
    n = con.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
    print(f"  {table:<30} {n:>6} linhas")


def _summary(con) -> None:
    tables = [
        "dim_tempo",
        "dim_veiculo",
        "dim_rota",
        "dim_bairro",
        "dim_parada",
        "dim_parada_rota",
        "dim_flags_veiculo",
        "dim_horario",
        "dim_shape",
        "fact_posicao_veiculo",
        "fact_viagem",
        "dim_condicao_clima",
        "dim_fonte_clima",
        "fact_clima_atual",
        "fact_clima_horario",
        "fact_clima_diario",
    ]
    print(f"  {'Tabela':<30} {'Linhas':>8}")
    print(f"  {'-' * 30} {'-' * 8}")
    total = 0
    for t in tables:
        n = con.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
        total += n
        print(f"  {t:<30} {n:>8}")
    print(f"  {'TOTAL':<30} {total:>8}")


if __name__ == "__main__":
    build()
