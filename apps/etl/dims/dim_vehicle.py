from duckdb import DuckDBPyConnection


class DimVehicleProcessor:
    _conn: DuckDBPyConnection

    def __init__(self, conn: DuckDBPyConnection):
        self._conn = conn

    def query(self, path: str):
        return f"""
            CREATE TABLE dim_vehicle AS
            SELECT 
                ROW_NUMBER() OVER (ORDER BY vehicle_id) AS vehicle_sk, 
                vehicle_id
            FROM read_parquet('{path}/*.parquet')
        """

    def execute(self, path: str):
        self._conn.begin()
        try:
            self._conn.execute("DROP TABLE IF EXISTS dim_vehicle")
            self._conn.execute(self.query(path))
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
