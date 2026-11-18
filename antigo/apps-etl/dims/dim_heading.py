from duckdb import DuckDBPyConnection


class DimHeadingProcessor:
    """
    Considera -1 para desconhecido.
    Considera setor circular para calcular a direção
    O setor pode ser NULL.

    Para ligar o heading com a dim, a consulta deve ser ser
    LEFT JOIN dim_heading h
        ON h.heading_sk =
            CAST(floor(((bus.heading % 360 + 360) % 360 + 22.5) / 45) AS INTEGER) % 8 + 1
    """
    
    _conn: DuckDBPyConnection

    def __init__(self, conn: DuckDBPyConnection):
        self._conn = conn

    @property
    def query(self):
        return """
            CREATE TABLE dim_heading (
                heading_sk INTEGER PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                center_degrees SMALLINT,
                sort_order SMALLINT NOT NULL
            )
        """

    @property
    def insert_query(self):
        return """
            INSERT INTO dim_heading VALUES
             (-1, 'unknown', 'Desconhecido', NULL, 99),
             (1, 'N','Norte', 0, 1),
             (2, 'NE', 'Nordeste', 45, 2),
             (3, 'L', 'Leste', 90, 3),
             (4, 'SE', 'Sudeste', 135, 4),
             (5, 'S', 'Sul', 180, 5),
             (6, 'SO', 'Sudoeste', 225, 6),
             (7, 'O', 'Oeste', 270, 7),
             (8, 'NO', 'Noroeste', 315, 8)
        """

    def execute(self):
        self._conn.begin()
        try:
            self._conn.execute("DROP TABLE IF EXISTS dim_heading")
            self._conn.execute(self.query)
            self._conn.execute(self.insert_query)
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
