#!/usr/bin/env python3
"""
DW OLAP — Mobilidade Urbana em São Carlos SP
ETL: dados locais (JSONL + Parquet) + geo/ (IBGE / OSM) → PostgreSQL

Constelação de Fatos:
  1. fact_posicao_veiculo → dim_tempo, dim_veiculo, dim_setor_censitario, dim_regiao_clima, dim_flags_veiculo
  2. fact_viagem          → dim_tempo, dim_veiculo  (agregação de fact_posicao_veiculo)
  3. fact_clima_horario   → dim_tempo, dim_regiao_clima, dim_condicao_clima

Hierarquia Geográfica e Climática:
  Posição GPS (lat, lon) → Setor Censitário IBGE (nome_setor) → Região Climática (5 Macrorregiões)

Variáveis de ambiente (ou .env / collectors/.env):
  DATABASE_URL   postgresql://user:pass@host:5432/db
  DATA_DIR       caminho para collectors/data/raw (padrão: collectors/data/raw relativo à raiz)
"""

import os
from pathlib import Path

import duckdb
from dotenv import load_dotenv
from sqlalchemy import create_engine

from .dims import (
    DimCondicaoClimaProcessor,
    DimFlagsVeiculoProcessor,
    DimParadaOpcionalProcessor,
    DimRegiaoClimaProcessor,
    DimRotaOpcionalProcessor,
    DimSetorCensitarioProcessor,
    DimTempoProcessor,
    DimVeiculoProcessor,
)
from .facts import (
    FactClimaHorarioProcessor,
    FactPosicaoVeiculoProcessor,
    FactViagemProcessor,
)
from .staging import carregar_staging, carregar_staging_onibus
from .utils import limpar_tabelas, resumo

DIRETORIO_BASE = Path(__file__).parent.parent

CAMINHO_BAIRROS = DIRETORIO_BASE / "geo" / "data" / "bairros_limpos.parquet"
if not CAMINHO_BAIRROS.exists():
    CAMINHO_BAIRROS = DIRETORIO_BASE / "geo" / "data" / "neighborhoods_clean.parquet"

CAMINHO_SETORES = DIRETORIO_BASE / "geo" / "data" / "setores_sao_carlos.parquet"

_DADOS_ONIBUS = DIRETORIO_BASE / "tools" / "bus" / "data"
_PARQUETS_ONIBUS: dict[str, Path] = {
    "stg_rotas":         _DADOS_ONIBUS / "routes.parquet",
    "stg_paradas":       _DADOS_ONIBUS / "stops.parquet",
    "stg_paradas_rotas": _DADOS_ONIBUS / "route_stops.parquet",
    "stg_horarios":      _DADOS_ONIBUS / "schedules.parquet",
    "stg_formas":        _DADOS_ONIBUS / "shapes.parquet",
}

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


def construir() -> None:
    load_dotenv()
    load_dotenv(DIRETORIO_BASE / "collectors" / ".env", override=False)

    url_banco = (
        os.environ["DATABASE_URL"]
        .replace("postgresql://", "postgresql+psycopg2://", 1)
        .replace("postgres://", "postgresql+psycopg2://", 1)
    )
    motor = create_engine(url_banco)

    data_dir = Path(os.environ.get("DATA_DIR", DIRETORIO_BASE / "collectors" / "data" / "raw"))

    conexao_duck = duckdb.connect()

    print("=== Staging ===")
    carregar_staging(conexao_duck, motor, data_dir, CAMINHO_SETORES)
    carregar_staging_onibus(motor, _PARQUETS_ONIBUS)

    print("\n=== Dimensões ===")
    with motor.begin() as con:
        limpar_tabelas(con)
        DimTempoProcessor(con).execute()
        DimVeiculoProcessor(con).execute()
        DimRegiaoClimaProcessor(con).execute()
        DimSetorCensitarioProcessor(con).execute()
        DimFlagsVeiculoProcessor(con).execute()
        DimCondicaoClimaProcessor(con, _DESCRICOES_WMO).execute()
        DimRotaOpcionalProcessor(con).execute()
        DimParadaOpcionalProcessor(con).execute()

        print("\n=== Fatos ===")
        FactPosicaoVeiculoProcessor(con).execute()
        FactViagemProcessor(con).execute()
        FactClimaHorarioProcessor(con).execute()

        print("\n=== Resumo ===")
        resumo(con)

    print("\nWarehouse salvo no PostgreSQL")


# Retrocompatibilidade
build = construir


if __name__ == "__main__":
    construir()
