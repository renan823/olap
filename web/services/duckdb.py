import os

import duckdb
import pandas as pd
import streamlit as st


@st.cache_resource
def create_duckdb_engine() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")

    # Postgres setup
    url = os.environ.get("DATABASE_URL", "")

    # Postgres connection
    con.execute("INSTALL postgres")
    con.execute("LOAD postgres")

    con.execute(f"ATTACH '{url}' AS dw (TYPE postgres, READ_ONLY)")

    return con


def run_query(sql: str, params: list | None = None) -> pd.DataFrame:
    cur = create_duckdb_engine().cursor()
    try:
        cur.execute("USE dw.public")
        return cur.execute(sql, params or []).df()
    finally:
        cur.close()
