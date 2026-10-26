from duckdb import DuckDBPyConnection


class DimDateProcessor:
    _conn: DuckDBPyConnection

    def __init__(self, conn: DuckDBPyConnection):
        self._conn = conn

    @property
    def query(self):
        return """
            CREATE TABLE dim_date (
                date_sk INTEGER PRIMARY KEY,
                date_value DATE NOT NULL UNIQUE,
                year SMALLINT NOT NULL,
                quarter SMALLINT NOT NULL,
                month SMALLINT NOT NULL,
                month_name TEXT NOT NULL,
                day SMALLINT NOT NULL,
                day_of_week SMALLINT NOT NULL,
                day_name TEXT NOT NULL,
                is_weekend BOOLEAN NOT NULL,
                holiday_sk INTEGER NOT NULL,
                is_holiday BOOLEAN NOT NULL,
                is_optional_day BOOLEAN NOT NULL,
                is_business_day BOOLEAN NOT NULL
            )
        """

    @property
    def insert_query(self):
        return """
            INSERT INTO dim_date (
                date_sk, date_value, year, quarter, month, month_name, day,
                day_of_week, day_name, is_weekend,
                holiday_sk, is_holiday, is_optional_day, is_business_day
            )
            WITH
            -- Verificar feriados (inclui pascoa)
            holiday_dates AS (
                SELECT h.holiday_sk, h.holiday_type, h.precedence,
                        CASE h.rule
                            WHEN 'fixed'  THEN make_date(e.year, h.month, h.day)
                            WHEN 'easter' THEN e.easter_date + h.easter_offset
                        END AS holiday_date
                FROM holiday_ref h
                CROSS JOIN ref_easter e
                WHERE h.rule <> 'none'
                    AND e.year BETWEEN $start_year AND $end_year
                    AND (h.valid_from_year IS NULL OR e.year >= h.valid_from_year)
                    AND (h.valid_to_year   IS NULL OR e.year <= h.valid_to_year)
            ),
    
            -- Valida apenas um feriado por data
            chosen AS (
                SELECT holiday_date, holiday_sk, holiday_type
                FROM holiday_dates
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY holiday_date
                    ORDER BY CASE holiday_type WHEN 'holiday' THEN 0 ELSE 1 END,
                            precedence, holiday_sk
                ) = 1
            ),
    
            -- Calendário com todas as datas
            calendar AS (
                SELECT CAST(d AS DATE) AS date_value
                FROM generate_series(
                    make_date($start_year::INTEGER, 1, 1),
                    make_date($end_year::INTEGER, 12, 31),
                    INTERVAL 1 DAY
                ) t(d)
            )

            -- Preencher tabela
            SELECT
                year(c.date_value) * 10000 + month(c.date_value) * 100 + day(c.date_value),
                c.date_value,
                year(c.date_value),
                quarter(c.date_value),
                month(c.date_value),
                ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho',
                'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro'][month(c.date_value)],
                day(c.date_value),
                isodow(c.date_value),
                ['Segunda-feira', 'Terça-feira', 'Quarta-feira', 'Quinta-feira',
                'Sexta-feira', 'Sábado', 'Domingo'][isodow(c.date_value)],
                isodow(c.date_value) >= 6,
                COALESCE(ch.holiday_sk,
                        (SELECT holiday_sk FROM holiday_ref WHERE rule = 'none')),
                COALESCE(ch.holiday_type = 'holiday', FALSE),
                COALESCE(ch.holiday_type = 'optional', FALSE),
                isodow(c.date_value) < 6 AND COALESCE(ch.holiday_type <> 'holiday', TRUE)
            FROM calendar c
            LEFT JOIN chosen ch ON ch.holiday_date = c.date_value
            ORDER BY c.date_value
        """
 

    def execute(self, start: int, end: int):
        if start > end:
            raise ValueError("Período de tempo inválido")

        self._conn.begin()
        try:
            self._conn.execute("DROP TABLE IF EXISTS dim_date")
            self._conn.execute(self.query)
            self._conn.execute(self.insert_query,{"start_year": start, "end_year": end})
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            
            raise

