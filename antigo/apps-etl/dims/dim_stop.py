from duckdb import DuckDBPyConnection


class DimStopProcessor:
    _conn: DuckDBPyConnection

    def __init__(self, conn: DuckDBPyConnection):
        self._conn = conn

    def query(self, path: str):
        return f"""
            CREATE TABLE dim_stop AS
            SELECT 
               stop_id,
               name,
               lat,
               lng
            FROM read_parquet('{path}')
            ORDER BY stop_id
        """

    def execute(self, path: str):
        self._conn.begin()
        try:
            self._conn.execute("DROP TABLE IF EXISTS dim_stop")
            self._conn.execute(self.query(path))
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
