#!/usr/bin/env python3
"""
Coletor de Clima Atual (Open-Meteo) para São Carlos, SP.
Coleta condições em tempo real a cada 15 minutos para 5 macrorregiões estratégicas.
"""

import datetime
import io
import json
import logging
import os
import time
from pathlib import Path

import boto3
import pyarrow as pa
import pyarrow.parquet as pq
import requests
from botocore.config import Config

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("coletor_clima")

S3_ENDPOINT = os.environ.get("S3_ENDPOINT", "http://localhost:9000")
S3_BUCKET = os.environ.get("S3_BUCKET", "olap")
S3_REGION = os.environ.get("S3_REGION", "us-east-1")
AWS_ACCESS_KEY_ID = os.environ.get("AWS_ACCESS_KEY_ID", "admin_access_key")
AWS_SECRET_ACCESS_KEY = os.environ.get("AWS_SECRET_ACCESS_KEY", "admin_secret_key")

CAMINHO_CONFIG = Path("/app/data/bairros.json")
if not CAMINHO_CONFIG.exists():
    CAMINHO_CONFIG = Path(__file__).parent / "config" / "bairros.json"

VARIAVEIS_ATUAIS = (
    "temperature_2m,relative_humidity_2m,apparent_temperature,"
    "precipitation,rain,weather_code,wind_speed_10m,wind_direction_10m"
)

SCHEMA = pa.schema([
    pa.field("regiao_sk",            pa.int64()),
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


def obter_cliente_s3():
    return boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        aws_access_key_id=AWS_ACCESS_KEY_ID,
        aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
        region_name=S3_REGION,
        config=Config(signature_version="s3v4"),
    )


def consultar_regiao(regiao: dict) -> dict:
    parametros = {
        "latitude":   regiao["latitude"],
        "longitude":  regiao["longitude"],
        "timezone":   "America/Sao_Paulo",
        "timeformat": "unixtime",
        "current":    VARIAVEIS_ATUAIS,
    }
    for tentativa in range(3):
        try:
            resp = requests.get(
                "https://api.open-meteo.com/v1/forecast",
                params=parametros,
                timeout=30,
            )
            if resp.status_code == 429:
                log.warning("Rate limit (429) na Open-Meteo. Aguardando 10s...")
                time.sleep(10 * (tentativa + 1))
                continue
            resp.raise_for_status()
            dados = resp.json()
            if "current" not in dados:
                raise ValueError(f"Sem campo 'current' na resposta da API: {dados}")
            return dados
        except Exception as exc:
            if tentativa == 2:
                raise
            time.sleep(2 ** tentativa)


def coletar():
    with open(CAMINHO_CONFIG, encoding="utf-8") as f:
        regioes = json.load(f)

    coletado_em = datetime.datetime.now(datetime.timezone.utc).isoformat()

    log.info("Coletando clima atual para %d regiões estratégicas de São Carlos", len(regioes))

    colunas: dict[str, list] = {f.name: [] for f in SCHEMA}

    for regiao in regioes:
        nome_regiao = regiao.get("nome", f"Região {regiao.get('regiao_sk')}")
        time.sleep(0.5)

        try:
            dados = consultar_regiao(regiao)
            c = dados["current"]
            regiao_id = int(regiao["regiao_sk"])

            colunas["regiao_sk"].append(regiao_id)
            colunas["valid_at"].append(int(c["time"]))
            colunas["collected_at"].append(coletado_em)
            colunas["requested_latitude"].append(float(regiao["latitude"]))
            colunas["requested_longitude"].append(float(regiao["longitude"]))
            colunas["temperature_2m"].append(c["temperature_2m"])
            colunas["relative_humidity_2m"].append(float(c["relative_humidity_2m"]))
            colunas["apparent_temperature"].append(c["apparent_temperature"])
            colunas["precipitation"].append(c["precipitation"])
            colunas["rain"].append(c["rain"])
            colunas["weather_code"].append(int(c["weather_code"]) if c["weather_code"] is not None else None)
            colunas["wind_speed_10m"].append(c["wind_speed_10m"])
            colunas["wind_direction_10m"].append(float(c["wind_direction_10m"]))

            log.info("  %s: %.1f°C, chuva=%.1fmm, wmo=%s", nome_regiao, c["temperature_2m"], c["rain"], c["weather_code"])
        except Exception as exc:
            log.warning("Falha ao coletar região %s: %s", nome_regiao, exc)

    total = len(colunas["valid_at"])
    if total == 0:
        log.error("Nenhum dado meteorológico coletado — abortando gravação")
        return

    tabela = pa.table(
        {f.name: pa.array(colunas[f.name], type=f.type) for f in SCHEMA}
    )

    buffer = io.BytesIO()
    pq.write_table(tabela, buffer, compression="zstd")
    buffer.seek(0)

    fuso_brt = datetime.timezone(datetime.timedelta(hours=-3))
    agora_brt = datetime.datetime.now(fuso_brt)
    chave_s3 = (
        f"raw/clima_horaria"
        f"/year={agora_brt.strftime('%Y')}"
        f"/month={agora_brt.strftime('%m')}"
        f"/day={agora_brt.strftime('%d')}"
        f"/clima_{time.time_ns()}.parquet"
    )

    obter_cliente_s3().put_object(
        Bucket=S3_BUCKET,
        Key=chave_s3,
        Body=buffer.getvalue(),
        ContentType="application/vnd.apache.parquet",
    )
    log.info("Sucesso! %d registros gravados -> s3://%s/%s", total, S3_BUCKET, chave_s3)


if __name__ == "__main__":
    while True:
        try:
            coletar()
        except Exception as exc:
            log.error("Erro na coleta de clima: %s", exc)
        log.info("Próxima coleta em 15 minutos")
        time.sleep(900)
