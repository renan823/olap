#!/usr/bin/env python3
import io
import json
import logging
import os
import time
import datetime

import boto3
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from botocore.config import Config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

S3_ENDPOINT           = os.environ["S3_ENDPOINT"]
S3_BUCKET             = os.environ["S3_BUCKET"]
S3_REGION             = os.environ.get("S3_REGION", "us-east-1")
AWS_ACCESS_KEY_ID     = os.environ["AWS_ACCESS_KEY_ID"]
AWS_SECRET_ACCESS_KEY = os.environ["AWS_SECRET_ACCESS_KEY"]
LOOKBACK_DAYS         = int(os.environ.get("WEATHER_LOOKBACK_DAYS", "7"))

BAIRROS_PATH = "/app/data/bairros.json"
HOURLY_VARS  = "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,rain,weather_code,wind_speed_10m,wind_direction_10m"

SCHEMA = pa.schema([
    pa.field("bairro_sk",            pa.int64()),
    pa.field("osm_id",               pa.int64()),
    pa.field("valid_at",             pa.int64()),
    pa.field("collected_at",         pa.string()),
    pa.field("requested_latitude",   pa.float64()),
    pa.field("requested_longitude",  pa.float64()),
    pa.field("temperature_2m",       pa.float64()),
    pa.field("relative_humidity_2m", pa.float64()),
    pa.field("apparent_temperature", pa.float64()),
    pa.field("precipitation",        pa.float64()),
    pa.field("rain",                 pa.float64()),
    pa.field("weather_code",         pa.int64()),
    pa.field("wind_speed_10m",       pa.float64()),
    pa.field("wind_direction_10m",   pa.float64()),
])


def s3_client():
    return boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        aws_access_key_id=AWS_ACCESS_KEY_ID,
        aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
        region_name=S3_REGION,
        config=Config(signature_version="s3v4"),
    )


def fetch_bairro(bairro: dict, start_date: str, end_date: str) -> dict:
    params = {
        "latitude":   bairro["latitude"],
        "longitude":  bairro["longitude"],
        "start_date": start_date,
        "end_date":   end_date,
        "timezone":   "America/Sao_Paulo",
        "timeformat": "unixtime",
        "hourly":     HOURLY_VARS,
    }
    for attempt in range(3):
        try:
            r = requests.get(
                "https://archive-api.open-meteo.com/v1/archive",
                params=params,
                timeout=30,
            )
            if r.status_code == 429:
                time.sleep(10 * (attempt + 1))
                continue
            r.raise_for_status()
            data = r.json()
            if "hourly" not in data:
                raise ValueError(f"sem campo 'hourly' na resposta: {data}")
            return data
        except Exception as exc:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def collect():
    with open(BAIRROS_PATH) as f:
        bairros = json.load(f)

    today      = datetime.date.today()
    end_date   = (today - datetime.timedelta(days=1)).isoformat()
    start_date = (today - datetime.timedelta(days=LOOKBACK_DAYS)).isoformat()
    collected_at = datetime.datetime.now(datetime.timezone.utc).isoformat()

    log.info("Coletando %s → %s para %d bairros", start_date, end_date, len(bairros))

    columns: dict[str, list] = {f.name: [] for f in SCHEMA}

    for i, bairro in enumerate(bairros):
        time.sleep(0.3)
        try:
            data = fetch_bairro(bairro, start_date, end_date)
            h = data["hourly"]
            for j, t in enumerate(h["time"]):
                columns["bairro_sk"].append(int(bairro["bairro_sk"]))
                columns["osm_id"].append(int(bairro["osm_id"]))
                columns["valid_at"].append(int(t))
                columns["collected_at"].append(collected_at)
                columns["requested_latitude"].append(float(bairro["latitude"]))
                columns["requested_longitude"].append(float(bairro["longitude"]))
                columns["temperature_2m"].append(h["temperature_2m"][j])
                columns["relative_humidity_2m"].append(h["relative_humidity_2m"][j])
                columns["apparent_temperature"].append(h["apparent_temperature"][j])
                columns["precipitation"].append(h["precipitation"][j])
                columns["rain"].append(h["rain"][j])
                columns["weather_code"].append(
                    int(h["weather_code"][j]) if h["weather_code"][j] is not None else None
                )
                columns["wind_speed_10m"].append(h["wind_speed_10m"][j])
                columns["wind_direction_10m"].append(h["wind_direction_10m"][j])
        except Exception as exc:
            log.warning("Falha bairro_sk=%s: %s", bairro["bairro_sk"], exc)

        if (i + 1) % 50 == 0:
            log.info("  %d/%d bairros coletados", i + 1, len(bairros))

    total = len(columns["valid_at"])
    if total == 0:
        log.error("Nenhum dado coletado — abortando")
        return

    table = pa.table(
        {f.name: pa.array(columns[f.name], type=f.type) for f in SCHEMA}
    )

    buf = io.BytesIO()
    pq.write_table(table, buf, compression="zstd")
    buf.seek(0)

    brt = datetime.timezone(datetime.timedelta(hours=-3))
    now_brt = datetime.datetime.now(brt)
    key = (
        f"raw/clima_horaria"
        f"/year={now_brt.strftime('%Y')}"
        f"/month={now_brt.strftime('%m')}"
        f"/day={now_brt.strftime('%d')}"
        f"/clima_{time.time_ns()}.parquet"
    )

    s3_client().put_object(
        Bucket=S3_BUCKET,
        Key=key,
        Body=buf.getvalue(),
        ContentType="application/vnd.apache.parquet",
    )
    log.info("Gravado %s linhas → s3://%s/%s", f"{total:,}", S3_BUCKET, key)


if __name__ == "__main__":
    while True:
        try:
            collect()
        except Exception as exc:
            log.error("Erro na coleta: %s", exc)
        log.info("Próxima coleta em 24h")
        time.sleep(86400)
