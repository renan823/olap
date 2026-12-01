#!/usr/bin/env python3
"""
DW OLAP — Mobilidade Urbana em São Carlos SP
ETL: dados locais (JSONL + Parquet) + sources/ibge_sectors/ (IBGE) → PostgreSQL

Constelação de Fatos:
  1. fact_posicao_veiculo    → dim_dia_mes_ano, dim_hora_minuto, dim_veiculo, dim_rota, dim_setor_censitario, dim_regiao_cidade, dim_situacao_operacional
  2. fact_partida_programada → dim_dia_mes_ano, dim_hora_minuto, dim_programacao
  3. fact_parada_itinerario  → dim_dia_mes_ano, dim_rota, dim_parada, dim_setor_censitario
  4. fact_clima_horario      → dim_dia_mes_ano, dim_hora_minuto, dim_regiao_cidade, dim_condicao_clima

Hierarquia Geográfica e Climática:
  Posição GPS (lat, lon) → Setor Censitário IBGE (nome_setor) → Região Climática (5 Macrorregiões)

Variáveis de ambiente (ou .env / sources/.env):
  DATABASE_URL   postgresql://user:pass@host:5432/db
  DATA_DIR       caminho para sources/data/raw (padrão: sources/data/raw relativo à raiz)
"""

import os
from pathlib import Path

import duckdb
from dotenv import load_dotenv
from sqlalchemy import create_engine

from .dims import (
    DESCRICOES_WMO,
    DimCondicaoClimaProcessor,
    DimDiaMesAnoProcessor,
    DimFormatoRotaOpcionalProcessor,
    DimSituacaoOperacionalProcessor,
    DimHoraMinutoProcessor,
    DimParadaOpcionalProcessor,
    DimParadaRotaOpcionalProcessor,
    DimProgramacaoOpcionalProcessor,
    DimRegiaoCidadeProcessor,
    DimRotaOpcionalProcessor,
    DimSetorCensitarioProcessor,
    DimVeiculoProcessor,
)
from .facts import (
    FactClimaHorarioProcessor,
    FactParadaItinerarioProcessor,
    FactPartidaProgramadaProcessor,
    FactPosicaoVeiculoProcessor,
)
from .staging import carregar_staging, carregar_staging_onibus
from .utils import limpar_tabelas, limpar_staging, resumo

DIRETORIO_BASE = Path(__file__).parent.parent

_DATA_RAW = DIRETORIO_BASE / "sources" / "data" / "raw"

CAMINHO_SETORES = _DATA_RAW / "ibge_sectors" / "setores_sao_carlos.parquet"

_PARQUETS_ONIBUS: dict[str, Path] = {
    "stg_rotas":         _DATA_RAW / "bus_routes" / "routes.parquet",
    "stg_paradas":       _DATA_RAW / "bus_routes" / "stops.parquet",
    "stg_paradas_rotas": _DATA_RAW / "bus_routes" / "route_stops.parquet",
    "stg_horarios":      _DATA_RAW / "bus_routes" / "schedules.parquet",
    "stg_formas":        _DATA_RAW / "bus_routes" / "shapes.parquet",
}


def construir() -> None:
    load_dotenv()
    load_dotenv(DIRETORIO_BASE / "sources" / "collectors" / ".env", override=False)

    url_banco = (
        os.environ["DATABASE_URL"]
        .replace("postgresql://", "postgresql+psycopg2://", 1)
        .replace("postgres://", "postgresql+psycopg2://", 1)
    )
    motor = create_engine(url_banco)

    data_dir = Path(os.environ.get("DATA_DIR", DIRETORIO_BASE / "sources" / "data" / "raw"))

    conexao_duck = duckdb.connect()

    print("=== Staging ===")
    carregar_staging(conexao_duck, motor, data_dir, CAMINHO_SETORES)
    carregar_staging_onibus(motor, _PARQUETS_ONIBUS)

    print("\n=== Dimensões ===")
    with motor.begin() as con:
        limpar_tabelas(con)
        DimDiaMesAnoProcessor(con).execute()
        DimHoraMinutoProcessor(con).execute()
        DimVeiculoProcessor(con).execute()
        DimRegiaoCidadeProcessor(con).execute()
        DimSetorCensitarioProcessor(con).execute()
        DimSituacaoOperacionalProcessor(con).execute()
        DimCondicaoClimaProcessor(con, DESCRICOES_WMO).execute()
        DimRotaOpcionalProcessor(con).execute()
        DimProgramacaoOpcionalProcessor(con).execute()
        DimFormatoRotaOpcionalProcessor(con).execute()
        DimParadaOpcionalProcessor(con).execute()
        DimParadaRotaOpcionalProcessor(con).execute()

        print("\n=== Fatos ===")
        FactPosicaoVeiculoProcessor(con).execute()
        FactPartidaProgramadaProcessor(con).execute()
        FactParadaItinerarioProcessor(con).execute()
        FactClimaHorarioProcessor(con).execute()

        print("\n=== Resumo ===")
        resumo(con)

        limpar_staging(con)

    print("\nWarehouse salvo no PostgreSQL")


if __name__ == "__main__":
    construir()
