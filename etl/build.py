#!/usr/bin/env python3
"""
DW OLAP — Mobilidade Urbana em São Carlos SP
ETL: S3 (Parquet) + geo/ (IBGE / OSM) → PostgreSQL

Constelação de Fatos:
  1. fact_posicao_veiculo → dim_tempo, dim_veiculo, dim_setor_censitario, dim_bairro, dim_regiao_clima, dim_flags_veiculo
  2. fact_viagem          → dim_tempo, dim_veiculo  (agregação de fact_posicao_veiculo)
  3. fact_clima_horario   → dim_tempo, dim_regiao_clima, dim_condicao_clima

Hierarquia Geográfica e Climática:
  Posição GPS (lat, lon) → Setor Censitário (IBGE) → Bairro Oficial → Região Climática (5 Macrorregiões)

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

DIRETORIO_BASE = Path(__file__).parent.parent

# Caminhos de dados geográficos
CAMINHO_BAIRROS = DIRETORIO_BASE / "geo" / "data" / "bairros_limpos.parquet"
if not CAMINHO_BAIRROS.exists():
    CAMINHO_BAIRROS = DIRETORIO_BASE / "geo" / "data" / "neighborhoods_clean.parquet"

CAMINHO_SETORES = DIRETORIO_BASE / "geo" / "data" / "setores_sao_carlos.parquet"

# Dados estáticos de rotas/paradas — opcionais, gerar com tools/bus
_DADOS_ONIBUS = DIRETORIO_BASE / "tools" / "bus" / "data"
_PARQUETS_ONIBUS: dict[str, Path] = {
    "stg_rotas":         _DADOS_ONIBUS / "routes.parquet",
    "stg_paradas":       _DADOS_ONIBUS / "stops.parquet",
    "stg_paradas_rotas": _DADOS_ONIBUS / "route_stops.parquet",
    "stg_horarios":      _DADOS_ONIBUS / "schedules.parquet",
    "stg_formas":        _DADOS_ONIBUS / "shapes.parquet",
}

# Descrições dos códigos WMO (World Meteorological Organization)
_DESCRICOES_WMO: dict[int, str] = {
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
# Pipeline de Construção
# ---------------------------------------------------------------------------


def construir() -> None:
    load_dotenv()
    load_dotenv(DIRETORIO_BASE / "collectors" / ".env", override=False)

    url_banco = (
        os.environ["DATABASE_URL"]
        .replace("postgresql://", "postgresql+psycopg2://", 1)
        .replace("postgres://", "postgresql+psycopg2://", 1)
    )
    motor = create_engine(url_banco)

    endpoint_s3 = os.environ.get("S3_ENDPOINT_EXTERNAL", "http://localhost:9000").split("://")[-1]
    chave_s3    = os.environ.get("S3_ROOT_USER",     "admin_access_key")
    segredo_s3  = os.environ.get("S3_ROOT_PASSWORD", "admin_secret_key")
    bucket_s3   = os.environ.get("S3_BUCKET",        "olap")
    regiao_s3   = os.environ.get("S3_REGION",        "us-east-1")

    conexao_duck = _conectar_duckdb_s3(endpoint_s3, chave_s3, segredo_s3, regiao_s3)

    print("=== Staging ===")
    _carregar_staging(conexao_duck, motor, bucket_s3)
    _carregar_staging_onibus(motor)

    print("\n=== Dimensões ===")
    with motor.begin() as con:
        _limpar_tabelas(con)
        _dim_tempo(con)
        _dim_veiculo(con)
        _dim_regiao_clima(con)
        _dim_bairro(con)
        _dim_setor_censitario(con)
        _dim_flags_veiculo(con)
        _dim_condicao_clima(con)
        _dim_rota_opcional(con)
        _dim_parada_opcional(con)

        print("\n=== Fatos ===")
        _fato_posicao_veiculo(con)
        _fato_viagem(con)
        _fato_clima_horario(con)

        print("\n=== Resumo ===")
        _resumo(con)

    print("\nWarehouse salvo no PostgreSQL")


# Retrocompatibilidade
build = construir


# ---------------------------------------------------------------------------
# Conexão DuckDB com S3
# ---------------------------------------------------------------------------


def _conectar_duckdb_s3(endpoint: str, chave: str, segredo: str, regiao: str) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("INSTALL httpfs")
    con.execute("LOAD httpfs")
    con.execute(f"SET s3_endpoint='{endpoint}'")
    con.execute("SET s3_use_ssl=false")
    con.execute("SET s3_url_style='path'")
    con.execute(f"SET s3_access_key_id='{chave}'")
    con.execute(f"SET s3_secret_access_key='{segredo}'")
    con.execute(f"SET s3_region='{regiao}'")
    return con


# ---------------------------------------------------------------------------
# Staging — Parquets → Tabelas de Staging no PostgreSQL
# ---------------------------------------------------------------------------


def _carregar_staging(duck: duckdb.DuckDBPyConnection, motor, bucket_s3: str) -> None:
    # 1. Posições dos veículos (Mobilibus API)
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
        FROM read_parquet('s3://{bucket_s3}/raw/vehicles/**/*.parquet', hive_partitioning=true)
    """).df()
    posicao_df.to_sql("stg_posicao", motor, if_exists="replace", index=False, chunksize=10_000)
    print(f"  stg_posicao                    {len(posicao_df):>6} linhas")

    # 2. Clima histórico horário (Open-Meteo ERA5 para as 5 regiões)
    try:
        clima_df = duck.execute(f"""
            SELECT
                bairro_sk            AS regiao_sk,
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
            FROM read_parquet('s3://{bucket_s3}/raw/clima_horaria/**/*.parquet', hive_partitioning=true)
        """).df()
    except Exception as exc:
        if "No files found" not in str(exc):
            raise
        clima_df = pd.DataFrame({
            "regiao_sk": pd.array([], dtype="int64"),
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
    clima_df.to_sql("stg_clima_horaria", motor, if_exists="replace", index=False, chunksize=10_000)
    print(f"  stg_clima_horaria              {len(clima_df):>6} linhas")

    # 3. Bairros (OpenStreetMap)
    bairro_df = pd.read_parquet(CAMINHO_BAIRROS)
    bairro_df.to_sql("stg_bairro", motor, if_exists="replace", index=False)
    print(f"  stg_bairro                     {len(bairro_df):>6} linhas")

    # 4. Setores Censitários (IBGE Censo 2022)
    if CAMINHO_SETORES.exists():
        setor_df = pd.read_parquet(CAMINHO_SETORES)
        setor_df.to_sql("stg_setor_censitario", motor, if_exists="replace", index=False)
        print(f"  stg_setor_censitario           {len(setor_df):>6} linhas")
    else:
        print("  stg_setor_censitario                 — (gerar com geo/processar_setores.py)")


def _carregar_staging_onibus(motor) -> None:
    for tabela, caminho in _PARQUETS_ONIBUS.items():
        if caminho.exists():
            df = pd.read_parquet(caminho)
            df.to_sql(tabela, motor, if_exists="replace", index=False)
            print(f"  {tabela:<30} {len(df):>6} linhas")
        else:
            print(f"  {tabela:<30}        — (gerar com tools/bus)")


# ---------------------------------------------------------------------------
# Utilitários Internos
# ---------------------------------------------------------------------------


def _registrar_linhas(tabela: str, con) -> None:
    n = con.execute(text(f"SELECT COUNT(*) FROM {tabela}")).scalar()
    print(f"  {tabela:<30} {n:>6} linhas")


def _tabela_existe(con, tabela: str) -> bool:
    return con.execute(text(
        "SELECT COUNT(*) FROM information_schema.tables"
        " WHERE table_schema = 'public' AND table_name = :t"
    ), {"t": tabela}).scalar() > 0


# ---------------------------------------------------------------------------
# Limpeza de Tabelas (ordem inversa às Chaves Estrangeiras)
# ---------------------------------------------------------------------------


def _limpar_tabelas(con) -> None:
    for view in ["vw_mobilidade_clima"]:
        con.execute(text(f"DROP VIEW IF EXISTS {view}"))
    for tabela in [
        "fact_clima_horario", "fact_viagem", "fact_posicao_veiculo",
        "dim_flags_veiculo", "dim_condicao_clima",
        "dim_horario", "dim_forma", "dim_shape", "dim_parada_rota", "dim_parada", "dim_rota",
        "dim_veiculo", "dim_setor_censitario", "dim_bairro", "dim_regiao_clima", "dim_tempo",
        # legado de execuções anteriores
        "fact_clima_atual", "fact_clima_diario", "dim_fonte_clima",
    ]:
        con.execute(text(f"DROP TABLE IF EXISTS {tabela} CASCADE"))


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
        lpad(h::text, 2, '0') || ':' || lpad(((m/15)*15)::text, 2, '0') AS bucket_15min_rotulo,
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
    _registrar_linhas("dim_tempo", con)


def _dim_veiculo(con) -> None:
    con.execute(text("""
    CREATE TABLE dim_veiculo AS
    SELECT ROW_NUMBER() OVER (ORDER BY id_veiculo) AS veiculo_sk, id_veiculo
    FROM (SELECT DISTINCT id_veiculo FROM stg_posicao) t
    """))
    con.execute(text("ALTER TABLE dim_veiculo ADD PRIMARY KEY (veiculo_sk)"))
    _registrar_linhas("dim_veiculo", con)


def _dim_regiao_clima(con) -> None:
    """As 5 Macrorregiões Climáticas Estratégicas de São Carlos: Centro, Norte, Sul, Leste, Oeste."""
    con.execute(text("""
    CREATE TABLE dim_regiao_clima (
        regiao_sk   BIGINT PRIMARY KEY,
        nome_regiao VARCHAR(20)  NOT NULL,
        descricao   VARCHAR(100) NOT NULL,
        latitude    DOUBLE PRECISION NOT NULL,
        longitude   DOUBLE PRECISION NOT NULL
    )
    """))
    regioes = [
        {"sk": 1, "nome": "Centro", "desc": "Região Central (Catedral / Centro Comercial)",          "lat": -22.0175, "lon": -47.8908},
        {"sk": 2, "nome": "Norte",  "desc": "Região Norte (UFSCar / Jardim Santa Felícia)",         "lat": -21.9840, "lon": -47.8810},
        {"sk": 3, "nome": "Sul",    "desc": "Região Sul (Cidade Aracy / CDHU)",                     "lat": -22.0620, "lon": -47.9150},
        {"sk": 4, "nome": "Leste",  "desc": "Região Leste (Vila Nery / Jockey Club)",               "lat": -22.0080, "lon": -47.8650},
        {"sk": 5, "nome": "Oeste",  "desc": "Região Oeste (Vila Prado / Redenção / Boa Vista)",     "lat": -22.0284, "lon": -47.9150},
    ]
    con.execute(text("""
    INSERT INTO dim_regiao_clima (regiao_sk, nome_regiao, descricao, latitude, longitude)
    VALUES (:sk, :nome, :desc, :lat, :lon)
    """), regioes)
    _registrar_linhas("dim_regiao_clima", con)


def _dim_bairro(con) -> None:
    """Bairros de São Carlos (OSM) vinculados à Macrorregião Climática mais próxima."""
    con.execute(text("""
    CREATE TABLE dim_bairro AS
    SELECT
        b.bairro_sk,
        b.nome,
        b.tipo_osm,
        b.latitude,
        b.longitude,
        b.osm_id,
        'São Carlos' AS cidade,
        'SP'         AS estado,
        r.regiao_sk
    FROM stg_bairro b
    CROSS JOIN LATERAL (
        SELECT regiao_sk
        FROM dim_regiao_clima rc
        ORDER BY (power(rc.latitude - b.latitude, 2) + power(rc.longitude - b.longitude, 2)) ASC
        LIMIT 1
    ) r
    WHERE b.latitude  IS NOT NULL
      AND b.longitude IS NOT NULL
    """))
    con.execute(text("ALTER TABLE dim_bairro ADD PRIMARY KEY (bairro_sk)"))
    con.execute(text("ALTER TABLE dim_bairro ADD FOREIGN KEY (regiao_sk) REFERENCES dim_regiao_clima(regiao_sk)"))
    _registrar_linhas("dim_bairro", con)


def _dim_setor_censitario(con) -> None:
    """Setores censitários do Censo 2022 (IBGE) vinculados ao bairro e região climática."""
    if not _tabela_existe(con, "stg_setor_censitario"):
        con.execute(text("""
        CREATE TABLE dim_setor_censitario (
            setor_sk            BIGINT PRIMARY KEY,
            cd_setor            VARCHAR(20),
            cd_mun              VARCHAR(10),
            nome_municipio      VARCHAR(100),
            cd_dist             VARCHAR(10),
            nome_distrito       VARCHAR(100),
            cd_subdist          VARCHAR(10),
            nome_subdist        VARCHAR(100),
            bairro_sk           BIGINT REFERENCES dim_bairro(bairro_sk),
            nome_bairro         VARCHAR(100),
            regiao_sk           BIGINT REFERENCES dim_regiao_clima(regiao_sk),
            latitude_centroide  DOUBLE PRECISION,
            longitude_centroide DOUBLE PRECISION,
            geometria_wkt       TEXT
        )
        """))
        print("  dim_setor_censitario           (tabela criada vazia — aguardando dados)")
        return

    con.execute(text("""
    CREATE TABLE dim_setor_censitario AS
    SELECT
        s.setor_sk,
        s.cd_setor,
        s.cd_mun,
        s.nome_municipio,
        s.cd_dist,
        s.nome_distrito,
        s.cd_subdist,
        s.nome_subdist,
        s.bairro_sk,
        s.nome_bairro,
        b.regiao_sk,
        s.latitude_centroide,
        s.longitude_centroide,
        s.geometria_wkt
    FROM stg_setor_censitario s
    LEFT JOIN dim_bairro b ON b.bairro_sk = s.bairro_sk
    """))
    con.execute(text("ALTER TABLE dim_setor_censitario ADD PRIMARY KEY (setor_sk)"))
    con.execute(text("ALTER TABLE dim_setor_censitario ADD FOREIGN KEY (bairro_sk) REFERENCES dim_bairro(bairro_sk)"))
    con.execute(text("ALTER TABLE dim_setor_censitario ADD FOREIGN KEY (regiao_sk) REFERENCES dim_regiao_clima(regiao_sk)"))
    _registrar_linhas("dim_setor_censitario", con)


def _dim_flags_veiculo(con) -> None:
    """Dimensão junk: 4 × 2 × 8 = 64 combinações de categoria/chegando/direção."""
    combos = [
        (c, h, d)
        for c in ["No horário", "Atraso leve", "Atraso moderado", "Atraso severo"]
        for h in [True, False]
        for d in ["N", "NE", "L", "SE", "S", "SO", "O", "NO"]
    ]
    valores = ", ".join(
        f"({sk}, '{cat}', {str(cheg).upper()}, '{card}')"
        for sk, (cat, cheg, card) in enumerate(combos, start=1)
    )
    con.execute(text(f"""
    CREATE TABLE dim_flags_veiculo AS
    SELECT * FROM (VALUES {valores})
    AS t(flags_sk, categoria_atraso, eh_chegando, direcao_cardinal)
    """))
    con.execute(text("ALTER TABLE dim_flags_veiculo ADD PRIMARY KEY (flags_sk)"))
    con.execute(text("CREATE INDEX ON dim_flags_veiculo (categoria_atraso, eh_chegando, direcao_cardinal)"))
    _registrar_linhas("dim_flags_veiculo", con)


def _dim_condicao_clima(con) -> None:
    """Descrições textuais dos códigos WMO (World Meteorological Organization)."""
    con.execute(text("""
    CREATE TABLE dim_condicao_clima (
        condicao_sk BIGINT  PRIMARY KEY,
        codigo_wmo  INTEGER UNIQUE,
        descricao   TEXT    NOT NULL
    )
    """))
    linhas = [{"sk": 0, "code": None, "desc": "Não informado"}]
    linhas.extend({"sk": code + 1, "code": code, "desc": desc} for code, desc in _DESCRICOES_WMO.items())
    con.execute(text("INSERT INTO dim_condicao_clima VALUES (:sk, :code, :desc)"), linhas)
    _registrar_linhas("dim_condicao_clima", con)


def _dim_rota_opcional(con) -> None:
    """Rotas, horários e formas geométricas — requerem tools/bus/data/."""
    if not _tabela_existe(con, "stg_rotas"):
        print("  dim_rota / dim_horario / dim_forma: stg_rotas ausente, pulando")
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
    FROM stg_rotas
    """))
    _registrar_linhas("dim_rota", con)

    if _tabela_existe(con, "stg_horarios"):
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
            extra    AS viagem_extra
        FROM stg_horarios
        """))
        _registrar_linhas("dim_horario", con)

    if _tabela_existe(con, "stg_formas"):
        con.execute(text("""
        CREATE TABLE dim_forma AS
        SELECT trip_id AS id_viagem, shape_encoded AS geometria_codificada
        FROM stg_formas
        """))
        _registrar_linhas("dim_forma", con)


def _dim_parada_opcional(con) -> None:
    """Paradas e sequência por rota — requerem tools/bus/data/."""
    if not _tabela_existe(con, "stg_paradas"):
        print("  dim_parada / dim_parada_rota: stg_paradas ausente, pulando")
        return

    con.execute(text("""
    CREATE TABLE dim_parada AS
    SELECT
        stop_id  AS id_parada,
        name     AS nome,
        lat      AS latitude,
        lng      AS longitude
    FROM stg_paradas
    ORDER BY stop_id
    """))
    _registrar_linhas("dim_parada", con)

    if _tabela_existe(con, "stg_paradas_rotas"):
        con.execute(text("""
        CREATE TABLE dim_parada_rota AS
        SELECT
            route_id     AS id_rota,
            trip_id      AS id_viagem,
            stop_id      AS id_parada,
            position     AS posicao,
            int_seconds  AS segundos_intervalo,
            wait_seconds AS segundos_espera
        FROM stg_paradas_rotas
        ORDER BY route_id, trip_id, position
        """))
        _registrar_linhas("dim_parada_rota", con)


# ---------------------------------------------------------------------------
# Fatos
# ---------------------------------------------------------------------------


def _fato_posicao_veiculo(con) -> None:
    """
    Grão: captura de posição de um veículo num instante.
    Associação espacial e climática:
      - setor_sk: Setor censitário IBGE mais próximo / contido
      - bairro_sk: Bairro oficial correspondente
      - regiao_sk: Macrorregião climática (1 a 5) para drill-across imediato
    """
    tem_setores = con.execute(text("SELECT COUNT(*) FROM dim_setor_censitario")).scalar() > 0

    if tem_setores:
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
        dist_setor AS (
            SELECT
                p.latitude, p.longitude,
                s.setor_sk,
                s.bairro_sk,
                s.regiao_sk,
                2.0 * 6371.0 * asin(sqrt(
                    power(sin(radians((s.latitude_centroide  - p.latitude)  / 2.0)), 2)
                    + cos(radians(p.latitude)) * cos(radians(s.latitude_centroide))
                      * power(sin(radians((s.longitude_centroide - p.longitude) / 2.0)), 2)
                )) AS dist_setor_km
            FROM posicoes_unicas p
            CROSS JOIN dim_setor_censitario s
        ),
        setor_mais_proximo AS (
            SELECT DISTINCT ON (latitude, longitude)
                latitude, longitude, setor_sk, bairro_sk, regiao_sk, dist_setor_km
            FROM dist_setor
            ORDER BY latitude, longitude, dist_setor_km ASC
        )
        SELECT
            e.tempo_sk,
            v.veiculo_sk,
            f.flags_sk,
            ns.setor_sk,
            ns.bairro_sk,
            ns.regiao_sk,
            e.horario_inicio,
            e.capturado_em,
            e.latitude,
            e.longitude,
            e.direcao_graus,
            e.id_viagem,
            e.perc_percorrido,
            e.atraso_seg,
            ROUND((e.atraso_seg / 60.0)::NUMERIC, 2) AS atraso_min,
            ns.dist_setor_km,
            e.sequencia
        FROM enriquecido e
        JOIN dim_veiculo         v  ON v.id_veiculo       = e.id_veiculo
        JOIN dim_flags_veiculo   f  ON f.categoria_atraso = e.categoria_atraso
                                   AND f.eh_chegando      = e.eh_chegando
                                   AND f.direcao_cardinal = e.direcao_cardinal
        JOIN setor_mais_proximo ns ON ns.latitude  = e.latitude
                                   AND ns.longitude = e.longitude
        """))
    else:
        # Fallback para dim_bairro caso setores não estejam carregados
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
                b.regiao_sk,
                2.0 * 6371.0 * asin(sqrt(
                    power(sin(radians((b.latitude  - p.latitude)  / 2.0)), 2)
                    + cos(radians(p.latitude)) * cos(radians(b.latitude))
                      * power(sin(radians((b.longitude - p.longitude) / 2.0)), 2)
                )) AS dist_bairro_km
            FROM posicoes_unicas p
            CROSS JOIN dim_bairro b
        ),
        bairro_mais_proximo AS (
            SELECT DISTINCT ON (latitude, longitude)
                latitude, longitude, bairro_sk, regiao_sk, dist_bairro_km
            FROM dist_bairro
            ORDER BY latitude, longitude, dist_bairro_km ASC
        )
        SELECT
            e.tempo_sk,
            v.veiculo_sk,
            f.flags_sk,
            NULL::BIGINT AS setor_sk,
            nb.bairro_sk,
            nb.regiao_sk,
            e.horario_inicio,
            e.capturado_em,
            e.latitude,
            e.longitude,
            e.direcao_graus,
            e.id_viagem,
            e.perc_percorrido,
            e.atraso_seg,
            ROUND((e.atraso_seg / 60.0)::NUMERIC, 2) AS atraso_min,
            nb.dist_bairro_km AS dist_setor_km,
            e.sequencia
        FROM enriquecido e
        JOIN dim_veiculo         v  ON v.id_veiculo       = e.id_veiculo
        JOIN dim_flags_veiculo   f  ON f.categoria_atraso = e.categoria_atraso
                                   AND f.eh_chegando      = e.eh_chegando
                                   AND f.direcao_cardinal = e.direcao_cardinal
        JOIN bairro_mais_proximo nb ON nb.latitude  = e.latitude
                                   AND nb.longitude = e.longitude
        """))

    _registrar_linhas("fact_posicao_veiculo", con)


def _fato_viagem(con) -> None:
    """
    Grão: viagem completa de um veículo (veículo + horário de início + data).
    Derivado por agregação de fact_posicao_veiculo.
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
    _registrar_linhas("fact_viagem", con)


def _fato_clima_horario(con) -> None:
    """
    Grão: leitura climática ERA5 por Macrorregião (1..5) por hora.
    tempo_sk alinhado na hora exata (minuto = 00).
    """
    con.execute(text("""
    CREATE TABLE fact_clima_horario AS
    SELECT
        ROW_NUMBER() OVER (ORDER BY c.regiao_sk, c.valido_em) AS clima_sk,
        (
            EXTRACT(YEAR  FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 100000000
            + EXTRACT(MONTH FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 1000000
            + EXTRACT(DAY   FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 10000
            + EXTRACT(HOUR  FROM (to_timestamp(c.valido_em) AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 100
        ) AS tempo_sk,
        c.regiao_sk,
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
    con.execute(text("ALTER TABLE fact_clima_horario ADD FOREIGN KEY (regiao_sk)   REFERENCES dim_regiao_clima(regiao_sk)"))
    con.execute(text("ALTER TABLE fact_clima_horario ADD FOREIGN KEY (condicao_sk) REFERENCES dim_condicao_clima(condicao_sk)"))
    con.execute(text("ALTER TABLE fact_clima_horario ADD FOREIGN KEY (tempo_sk)    REFERENCES dim_tempo(tempo_sk)"))
    con.execute(text("CREATE INDEX ON fact_clima_horario (regiao_sk, valido_em_ts)"))
    _registrar_linhas("fact_clima_horario", con)


# ---------------------------------------------------------------------------
# Resumo
# ---------------------------------------------------------------------------


def _resumo(con) -> None:
    tabelas = [
        "dim_tempo", "dim_veiculo", "dim_regiao_clima", "dim_bairro", "dim_setor_censitario", "dim_flags_veiculo", "dim_condicao_clima",
        "dim_rota", "dim_parada", "dim_parada_rota", "dim_horario", "dim_forma",
        "fact_posicao_veiculo", "fact_viagem", "fact_clima_horario",
    ]
    print(f"\n  {'Tabela':<30} {'Linhas':>8}")
    print(f"  {'-'*30} {'-'*8}")
    total = 0
    for t in tabelas:
        if not _tabela_existe(con, t):
            continue
        n = con.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
        total += n
        print(f"  {t:<30} {n:>8}")
    print(f"  {'TOTAL':<30} {total:>8}")


if __name__ == "__main__":
    construir()
