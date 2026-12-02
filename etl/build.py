#!/usr/bin/env python3
"""
DW OLAP — Mobilidade Urbana em São Carlos SP
ETL: dados locais (JSONL + Parquet) + sources/ibge_sectors/ (IBGE) → DuckDB

Constelação de Fatos:
  1. fact_posicao_veiculo    → dim_dia_mes_ano, dim_hora_minuto, dim_veiculo, dim_rota, dim_setor_censitario (→ dim_regiao_cidade via snowflake), dim_situacao_operacional
  2. fact_partida_programada → dim_dia_mes_ano, dim_hora_minuto, dim_programacao
  3. fact_parada_itinerario  → dim_dia_mes_ano, dim_rota, dim_parada, dim_setor_censitario
  4. fact_clima_horario      → dim_dia_mes_ano, dim_hora_minuto, dim_regiao_cidade, dim_condicao_clima

Hierarquia Geográfica e Climática:
  Posição GPS (lat, lon) → Setor Censitário IBGE (nome_setor) → Região Climática (5 Macrorregiões)

Variáveis de ambiente (ou .env / sources/.env):
  DATA_DIR   caminho para sources/data/raw (padrão: sources/data/raw relativo à raiz)
"""

import os
from pathlib import Path

import duckdb
from dotenv import load_dotenv

from .dims import (
    DESCRICOES_WMO,
    DimBucket15minProcessor,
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

CAMINHO_DW = DIRETORIO_BASE / "datawarehouse" / "warehouse.duckdb"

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

    data_dir = Path(os.environ.get("DATA_DIR", str(DIRETORIO_BASE / "sources" / "data" / "raw")))

    CAMINHO_DW.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(CAMINHO_DW))

    print("=== Staging ===")
    carregar_staging(con, data_dir, CAMINHO_SETORES)
    carregar_staging_onibus(con, _PARQUETS_ONIBUS)

    print("\n=== Dimensões ===")
    limpar_tabelas(con)
    DimDiaMesAnoProcessor(con).execute()
    DimBucket15minProcessor(con).execute()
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

    print("\n=== Views ===")
    con.execute("""
        CREATE OR REPLACE VIEW vw_clima_hora AS
        SELECT * FROM fact_clima_horario
        QUALIFY ROW_NUMBER() OVER (
            PARTITION BY dia_sk, bucket_sk, regiao_sk
            ORDER BY coletado_em DESC
        ) = 1
    """)
    print("  vw_clima_hora                  OK")
    if con.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'dim_rota'"
    ).fetchone()[0]:
        con.execute("""
            CREATE OR REPLACE VIEW vw_rota_viagem AS
            SELECT
                id_viagem,
                id_rota,
                COALESCE(nome_curto, id_rota) AS rota,
                nome_rota,
                id_direcao,
                descricao_direcao,
                descricao_viagem
            FROM dim_rota
        """)
        print("  vw_rota_viagem                 OK")

    print("\n=== Resumo ===")
    resumo(con)

    limpar_staging(con)
    con.close()

    print(f"\nWarehouse salvo em {CAMINHO_DW}")


if __name__ == "__main__":
    construir()
