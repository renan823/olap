"""Carga dos fatos climáticos e cruzamento temporal/espacial com a mobilidade."""
from pathlib import Path
import importlib.util

import pandas as pd
import pyarrow.parquet as pq
from sqlalchemy import BigInteger, Boolean, DateTime, Float, Text, text

# Carrega o contrato pelo caminho; funciona também com `python apps/warehouse/build.py`.
spec = importlib.util.spec_from_file_location(
    "weather_contract", Path(__file__).resolve().parents[1] / "weather/schema.py")
contract = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contract)


def load_frames(directory, neighborhoods):
    """Remapeia SK pelo OSM; uma nova limpeza pode renumerar bairro_sk."""
    mapping = neighborhoods.set_index("osm_id")["bairro_sk"]
    if mapping.index.duplicated().any() or mapping.isna().any():
        raise ValueError("Dimensão bairro tem osm_id ambíguo ou bairro_sk nulo")
    frames = {}
    for kind in contract.TABLES:
        schema = contract.fact_schema(kind)
        parts = []
        for path in sorted(Path(directory, kind).glob("*.parquet")):
            table = pq.read_table(path)
            if not table.schema.equals(schema, check_metadata=True):
                raise ValueError(f"Contrato Parquet incompatível: {path}")
            parts.append(table.to_pandas())
        frame = pd.concat(parts, ignore_index=True) if parts else schema.empty_table().to_pandas()
        if not frame.empty:
            frame["bairro_sk"] = frame.osm_id.map(mapping)
            if frame.bairro_sk.isna().any():
                raise ValueError("Clima referencia osm_id ausente na dimensão bairro")
            frame["bairro_sk"] = frame.bairro_sk.astype("int64")
            required = [field.name for field in schema if not field.nullable]
            if frame[required].isna().any().any():
                raise ValueError(f"Chaves/atributos obrigatórios nulos em {kind}")
            expected = frame.valid_at.dt.tz_convert(contract.TIMEZONE).dt.strftime("%Y%m%d%H%M").astype("int64")
            if not frame.tempo_sk.eq(expected).all():
                raise ValueError("tempo_sk incompatível com valid_at")
            # Repetir coleta atual substitui a revisão anterior, sem multiplicar fatos.
            frame = frame.sort_values("collected_at").drop_duplicates("clima_id", keep="last")
        frames[kind] = frame
    return frames


def sql_types(kind):
    import pyarrow as pa
    result = {}
    for field in contract.fact_schema(kind):
        result[field.name] = (BigInteger() if pa.types.is_integer(field.type) else
                              Boolean() if pa.types.is_boolean(field.type) else
                              DateTime(timezone=True) if pa.types.is_timestamp(field.type) else
                              Float() if pa.types.is_floating(field.type) else Text())
    return result


def load_staging(engine, directory, neighborhoods):
    frames = load_frames(directory, neighborhoods)
    with engine.begin() as con:
        for kind, frame in frames.items():
            frame.to_sql("stg_clima_" + kind, con, if_exists="replace", index=False,
                         dtype=sql_types(kind), chunksize=1000)
            print(f"  stg_clima_{kind:<20} {len(frame):>6} linhas")


def drop_dependents(con):
    # Ordem explícita permite reconstruir dimensões compartilhadas sem CASCADE.
    con.execute(text("DROP VIEW IF EXISTS vw_mobilidade_clima"))
    con.execute(text("DROP VIEW IF EXISTS vw_mobilidade_clima_horario"))
    for table in contract.TABLES.values():
        con.execute(text(f"DROP TABLE IF EXISTS {table}"))


def build_weather(con):
    con.execute(text("DROP TABLE IF EXISTS dim_condicao_clima"))
    con.execute(text("""CREATE TABLE dim_condicao_clima (
        condicao_sk BIGINT PRIMARY KEY, codigo_wmo INTEGER UNIQUE, descricao TEXT NOT NULL
    )"""))
    conditions = [{"sk": 0, "code": None, "description": "Não informado"}]
    conditions.extend({"sk": code + 1, "code": code, "description": description}
                      for code, description in contract.WMO.items())
    con.execute(text("INSERT INTO dim_condicao_clima VALUES (:sk, :code, :description)"), conditions)
    con.execute(text("DROP TABLE IF EXISTS dim_fonte_clima"))
    con.execute(text("""CREATE TABLE dim_fonte_clima (
        fonte_sk BIGINT PRIMARY KEY, nome TEXT, endpoint TEXT, modelo TEXT, timezone TEXT
    )"""))
    con.execute(text("INSERT INTO dim_fonte_clima VALUES (1, 'Open-Meteo', :url, 'best_match', :tz)"),
                {"url": contract.API_URL, "tz": contract.TIMEZONE})
    for kind, table in contract.TABLES.items():
        con.execute(text(f"CREATE TABLE {table} AS SELECT * FROM stg_clima_{kind}"))
        con.execute(text(f"""ALTER TABLE {table}
            ADD PRIMARY KEY (clima_id),
            ADD FOREIGN KEY (bairro_sk) REFERENCES dim_bairro(bairro_sk),
            ADD FOREIGN KEY (tempo_sk) REFERENCES dim_tempo(tempo_sk),
            ADD FOREIGN KEY (condicao_sk) REFERENCES dim_condicao_clima(condicao_sk),
            ADD FOREIGN KEY (fonte_sk) REFERENCES dim_fonte_clima(fonte_sk)"""))
        con.execute(text(f"CREATE INDEX ON {table} (bairro_sk, valid_at, collected_at)"))
    # Uma condição atual por captura, sem multiplicação por previsões ou revisões.
    # Valores acumulados da API se referem ao intervalo ANTERIOR a valid_at.
    for view, table in (("vw_mobilidade_clima", "fact_clima_atual"),
                        ("vw_mobilidade_clima_horario", "fact_clima_horario")):
        con.execute(text(f"""
        CREATE VIEW {view} AS
        SELECT p.*, c.clima_id, c.valid_at AS clima_valid_at,
               c.collected_at AS clima_collected_at, c.interval_seconds,
               c.temperature_2m, c.relative_humidity_2m, c.apparent_temperature,
               c.precipitation, c.rain, c.wind_speed_10m, c.wind_gusts_10m,
               c.cloud_cover, c.condicao_sk
        FROM fact_posicao_veiculo p
        LEFT JOIN LATERAL (
            SELECT c.* FROM {table} c
            WHERE c.bairro_sk = p.bairro_sk
              AND p.snapshot_ts > c.valid_at - make_interval(secs => c.interval_seconds::double precision)
              AND p.snapshot_ts <= c.valid_at
            ORDER BY c.valid_at, c.collected_at DESC, c.clima_id
            LIMIT 1
        ) c ON TRUE
        """))
