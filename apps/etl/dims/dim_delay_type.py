from duckdb import DuckDBPyConnection


class DimDelayTypeProcessor:
    """
    Considera -1 para desconhecido.
    Considera os limites para classificar o tipo de atraso.
    Os limites podem ser NULL.

    Query pra juntar com o delay conhecido (filtro de -1 pra remover o desconhecido):
    SELECT p.*, COALESCE(b.delay_band_sk, -1) AS delay_band_sk
        FROM positions p
        LEFT JOIN dim_delay_band b
        ON b.delay_band_sk <> -1
        AND p.delay_seconds >= COALESCE(b.lower_seconds, -2147483648)
        AND p.delay_seconds <  COALESCE(b.upper_seconds,  2147483647);
    """
    
    _conn: DuckDBPyConnection

    def __init__(self, conn: DuckDBPyConnection):
        self._conn = conn

    @property
    def query(self):
        return """
            CREATE TABLE dim_delay_type (
                delay_band_sk INTEGER PRIMARY KEY,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                lower_seconds INTEGER,
                upper_seconds INTEGER,
                sort_order SMALLINT NOT NULL,
                is_on_time BOOLEAN NOT NULL
            )
        """

    @property
    def insert_query(self):
        return """
            INSERT INTO dim_delay_type VALUES
             (-1, 'unknown',  'Desconhecido',    NULL, NULL, 99, FALSE),
             ( 1, 'early',    'Adiantado',       NULL,  -60,  1, FALSE),
             ( 2, 'on_time',  'Pontual',          -60,  60,  2, TRUE),
             ( 3, 'light',    'Atraso leve',      60,  180,  3, FALSE),
             ( 4, 'moderate', 'Atraso moderado',  180, 300,  4, FALSE),
             ( 5, 'severe',   'Atraso grave',    300, NULL,  5, FALSE)
        """

    def execute(self):
        self._conn.begin()
        try:
            self._conn.execute("DROP TABLE IF EXISTS dim_delay_type")
            self._conn.execute(self.query)
            self._conn.execute(self.insert_query)
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
