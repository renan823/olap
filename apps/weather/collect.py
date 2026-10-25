#!/usr/bin/env python3
"""Open-Meteo → JSON auditável + Parquet tipado, usando os bairros do OSM."""
import argparse
from datetime import datetime, timezone
import json
import logging
import math
from pathlib import Path
import time
from uuid import uuid4
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

try:
    from .schema import API_URL, SOURCE_SK, TIMEZONE, VARIABLES, WMO, fact_schema, stable_id
except ImportError:
    from schema import API_URL, SOURCE_SK, TIMEZONE, VARIABLES, WMO, fact_schema, stable_id

BASE = Path(__file__).resolve().parent
LOG = logging.getLogger(__name__)


def api_session():
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=Retry(
        total=3, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",), respect_retry_after_header=True)))
    return session


def request_params(neighborhood, forecast_days, past_days):
    return {
        "latitude": float(neighborhood["latitude"]),
        "longitude": float(neighborhood["longitude"]),
        "timezone": TIMEZONE, "timeformat": "unixtime",
        "temperature_unit": "celsius", "wind_speed_unit": "kmh",
        "precipitation_unit": "mm", "forecast_days": forecast_days,
        "past_days": past_days,
        **{kind: ",".join(fields) for kind, fields in VARIABLES.items()},
    }


def read_neighborhoods(path, selected=None):
    frame = pd.read_parquet(path)
    required = ["bairro_sk", "osm_id", "latitude", "longitude"]
    if not set(required).issubset(frame):
        raise ValueError(f"Bairros precisam das colunas {required}")
    if frame[required].isna().any().any() or frame.bairro_sk.duplicated().any():
        raise ValueError("Bairros com chave duplicada ou atributo obrigatório nulo")
    if frame.osm_id.duplicated().any():
        raise ValueError("osm_id duplicado: identidade geográfica ambígua")
    for key in ("bairro_sk", "osm_id"):
        if (frame[key] <= 0).any() or (frame[key] % 1 != 0).any():
            raise ValueError(f"{key} deve ser inteiro positivo")
    if not (frame.latitude.between(-90, 90).all() and
            frame.longitude.between(-180, 180).all()):
        raise ValueError("Coordenadas de bairro inválidas")
    if selected:
        missing = set(selected) - set(frame.bairro_sk)
        if missing:
            raise ValueError(f"bairro_sk inexistente: {sorted(missing)}")
        frame = frame[frame.bairro_sk.isin(selected)]
    if frame.empty:
        raise ValueError("Nenhum bairro selecionado")
    return frame.sort_values("bairro_sk").to_dict("records")


def utc_timestamp(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"Timestamp Unix inválido: {value!r}")
    return datetime.fromtimestamp(value, timezone.utc)


def normalize(payload, neighborhood, collected_at):
    """Nulos continuam nulos; zero nunca substitui variável ausente."""
    if payload.get("error"):
        raise ValueError(payload.get("reason", "Erro Open-Meteo"))
    if collected_at.tzinfo is None:
        raise ValueError("collected_at precisa de timezone")
    rows = {}
    for kind, variables in VARIABLES.items():
        block = payload.get(kind)
        units = payload.get(kind + "_units", {})
        if not isinstance(block, dict) or "time" not in block:
            raise ValueError(f"Resposta sem {kind}.time")
        times = [block["time"]] if kind == "current" else block["time"]
        if not isinstance(times, list) or not times or len(set(times)) != len(times):
            raise ValueError(f"Eixo temporal inválido em {kind}")
        for field, expected in variables.items():
            if field not in block:
                raise ValueError(f"Variável solicitada ausente: {kind}.{field}")
            if units.get(field) != expected:
                raise ValueError(f"Unidade inesperada: {kind}.{field}={units.get(field)!r}")
            if kind != "current" and (not isinstance(block[field], list) or
                                       len(block[field]) != len(times)):
                raise ValueError(f"Série desalinhada: {kind}.{field}")
        if units.get("time") != "unixtime":
            raise ValueError(f"{kind}.time deve estar em unixtime")
        interval = block.get("interval") if kind == "current" else (3600 if kind == "hourly" else 86400)
        if not isinstance(interval, int) or interval <= 0:
            raise ValueError("Intervalo inválido")
        records = []
        for i, value in enumerate(times):
            valid_at = utc_timestamp(value)
            values = {key: block[key] if kind == "current" else block[key][i]
                      for key in variables}
            code = values.pop("weather_code")
            if code is not None and code not in WMO:
                raise ValueError(f"Código WMO desconhecido: {code}")
            record = {
                "clima_id": stable_id(SOURCE_SK, int(neighborhood["osm_id"]), kind,
                                      valid_at.isoformat(),
                                      collected_at.isoformat() if kind != "current" else "current"),
                "bairro_sk": int(neighborhood["bairro_sk"]),
                "osm_id": int(neighborhood["osm_id"]),
                "tempo_sk": int(valid_at.astimezone(ZoneInfo(TIMEZONE)).strftime("%Y%m%d%H%M")),
                "condicao_sk": int(code) + 1 if code is not None else 0,
                "fonte_sk": SOURCE_SK, "valid_at": valid_at, "collected_at": collected_at,
                "interval_seconds": interval,
                "requested_latitude": float(neighborhood["latitude"]),
                "requested_longitude": float(neighborhood["longitude"]),
                "grid_latitude": payload.get("latitude"), "grid_longitude": payload.get("longitude"),
                "elevation_m": payload.get("elevation"),
                "utc_offset_seconds": payload.get("utc_offset_seconds"),
                "generationtime_ms": payload.get("generationtime_ms"),
            }
            for field, val in values.items():
                if val is not None:
                    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                        raise ValueError(f"Valor numérico inválido: {kind}.{field}")
                    if variables[field] == "%" and not 0 <= val <= 100:
                        raise ValueError(f"Percentual fora de 0–100: {field}")
                    if field == "is_day":
                        if val not in (0, 1):
                            raise ValueError("is_day deve ser 0 ou 1")
                        val = bool(val)
                    elif field in ("sunrise", "sunset"):
                        val = utc_timestamp(val)
                record[field] = val
            records.append(record)
        rows[kind] = records
    return rows


def write_snapshot(output, payload, neighborhood, collected_at):
    # Valida tudo antes de publicar arquivos consumíveis pelo ETL.
    rows = normalize(payload, neighborhood, collected_at)
    run_id = collected_at.strftime("%Y%m%dT%H%M%S%fZ") + "_" + str(neighborhood["osm_id"])
    raw = output / "raw" / (run_id + ".json")
    raw.parent.mkdir(parents=True, exist_ok=True)
    envelope = {"schema_version": 1, "source": API_URL, "neighborhood": neighborhood,
                "collected_at": collected_at.isoformat(), "response": payload}
    atomic_write(raw, json.dumps(envelope, ensure_ascii=False, allow_nan=False).encode())
    for kind, records in rows.items():
        path = output / kind / (run_id + ".parquet")
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix("." + uuid4().hex + ".tmp")
        try:
            pq.write_table(pa.Table.from_pylist(records, schema=fact_schema(kind)), temporary,
                           compression="zstd")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return {kind: len(records) for kind, records in rows.items()}


def atomic_write(path, content):
    temporary = path.with_suffix("." + uuid4().hex + ".tmp")
    try:
        temporary.write_bytes(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def collect(neighborhoods, output, forecast_days=7, past_days=0):
    failures = 0
    with api_session() as session:
        for neighborhood in neighborhoods:
            try:
                response = session.get(API_URL, params=request_params(neighborhood, forecast_days, past_days),
                                       timeout=(10, 90))
                response.raise_for_status()
                counts = write_snapshot(output, response.json(), neighborhood, datetime.now(timezone.utc))
                LOG.info("bairro_sk=%s: %s", neighborhood["bairro_sk"], counts)
            except (requests.RequestException, ValueError, OSError, pa.ArrowException):
                failures += 1
                LOG.exception("Falha no bairro_sk=%s", neighborhood["bairro_sk"])
            # Limita rajadas; HTTP 429 também respeita Retry-After.
            time.sleep(0.25)
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--neighborhoods", type=Path,
                        default=BASE.parent / "adresses/data/neighborhoods_clean.parquet")
    parser.add_argument("--output", type=Path, default=BASE / "data")
    parser.add_argument("--bairro-sk", type=int, action="append", help="Repita para selecionar bairros")
    parser.add_argument("--forecast-days", type=int, default=7, choices=range(1, 17))
    parser.add_argument("--past-days", type=int, default=0, choices=range(0, 93))
    parser.add_argument("--interval-minutes", type=int, default=0,
                        help="0: uma execução; >=60: coleta contínua")
    args = parser.parse_args()
    if args.interval_minutes != 0 and args.interval_minutes < 60:
        parser.error("Use intervalo >=60 minutos para a coleta completa")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    neighborhoods = read_neighborhoods(args.neighborhoods, args.bairro_sk)
    while True:
        failures = collect(neighborhoods, args.output, args.forecast_days, args.past_days)
        if not args.interval_minutes:
            return 1 if failures else 0
        if failures:
            LOG.error("Ciclo concluído com %d falhas", failures)
        time.sleep(args.interval_minutes * 60)


if __name__ == "__main__":
    raise SystemExit(main())
