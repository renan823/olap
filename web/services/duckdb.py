from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

DIRETORIO_BASE = Path(__file__).resolve().parent.parent.parent

@st.cache_resource
def create_duckdb_engine() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(DIRETORIO_BASE / "datawarehouse" / "warehouse.duckdb", read_only=True)
    return con


def run_query(sql: str, params: list | None = None) -> pd.DataFrame:
    cur = create_duckdb_engine().cursor()
    try:
        return cur.execute(sql, params or []).df()
    finally:
        cur.close()
