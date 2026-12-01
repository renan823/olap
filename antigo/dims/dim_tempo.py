from datetime import date

from sqlalchemy import text

from ..feriados import calcular_feriados
from ..utils import BaseProcessor


class DimTempoProcessor(BaseProcessor):

    def _intervalo_anos(self) -> tuple[int, int]:
        row = self._con.execute(text("""
            SELECT
                MIN(EXTRACT(YEAR FROM d))::INT,
                MAX(EXTRACT(YEAR FROM d))::INT
            FROM (
                SELECT (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo')::DATE AS d
                FROM stg_posicao
                UNION ALL
                SELECT (to_timestamp(valido_em) AT TIME ZONE 'America/Sao_Paulo')::DATE AS d
                FROM stg_clima_horaria
            ) t
        """)).fetchone()
        current = date.today().year
        return (row[0] or current, row[1] or current)

    def _criar_tmp_feriados(self, feriados: dict) -> None:
        self._con.execute(text("DROP TABLE IF EXISTS _tmp_feriados"))
        self._con.execute(text("""
            CREATE TEMP TABLE _tmp_feriados (
                data_completa  DATE PRIMARY KEY,
                nome_feriado   TEXT NOT NULL,
                escopo_feriado TEXT NOT NULL,
                tipo_feriado   TEXT NOT NULL
            )
        """))
        if feriados:
            params = [
                {"d": str(d), "n": info.nome, "e": info.escopo, "t": info.tipo}
                for d, info in feriados.items()
            ]
            self._con.execute(
                text("INSERT INTO _tmp_feriados VALUES (:d, :n, :e, :t)"),
                params,
            )

    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_tempo AS
        WITH datas AS (
            SELECT generate_series(min_data, max_data, '1 day')::DATE AS d
            FROM (
                SELECT
                    COALESCE(MIN(d), CURRENT_DATE) AS min_data,
                    COALESCE(MAX(d), CURRENT_DATE) AS max_data
                FROM (
                    SELECT (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo')::DATE AS d
                    FROM stg_posicao
                    UNION ALL
                    SELECT (to_timestamp(valido_em) AT TIME ZONE 'America/Sao_Paulo')::DATE AS d
                    FROM stg_clima_horaria
                ) todas_datas
            ) intervalo
        ),
        calendario AS (
            SELECT
                d, h, m,
                COALESCE(
                    f.tipo_feriado,
                    CASE WHEN EXTRACT(DOW FROM d)::INT IN (0, 6)
                         THEN 'Fim de semana' ELSE 'Dia útil' END
                ) AS tipo_dia,
                f.nome_feriado,
                f.escopo_feriado
            FROM datas
            CROSS JOIN generate_series(0, 23) AS s_hora(h)
            CROSS JOIN generate_series(0, 59) AS s_minuto(m)
            LEFT JOIN _tmp_feriados f ON f.data_completa = d
        )
        SELECT
            ROW_NUMBER() OVER (ORDER BY d, h, m)              AS tempo_sk,
            d                                                  AS data_completa,
            EXTRACT(YEAR    FROM d)::INT                       AS ano,
            EXTRACT(QUARTER FROM d)::INT                       AS trimestre,
            EXTRACT(MONTH   FROM d)::INT                       AS mes,
            CASE EXTRACT(MONTH FROM d)::INT
                WHEN 1  THEN 'Janeiro'    WHEN 2  THEN 'Fevereiro'
                WHEN 3  THEN 'Março'      WHEN 4  THEN 'Abril'
                WHEN 5  THEN 'Maio'       WHEN 6  THEN 'Junho'
                WHEN 7  THEN 'Julho'      WHEN 8  THEN 'Agosto'
                WHEN 9  THEN 'Setembro'   WHEN 10 THEN 'Outubro'
                WHEN 11 THEN 'Novembro'   WHEN 12 THEN 'Dezembro'
            END                                                AS nome_mes,
            EXTRACT(DAY     FROM d)::INT                       AS dia,
            CASE WHEN EXTRACT(MONTH FROM d)::INT <= 6
                 THEN 1 ELSE 2 END                             AS semestre,
            EXTRACT(DOW     FROM d)::INT                       AS dia_semana_num,
            CASE EXTRACT(DOW FROM d)::INT
                WHEN 0 THEN 'Domingo'       WHEN 1 THEN 'Segunda-feira'
                WHEN 2 THEN 'Terça-feira'   WHEN 3 THEN 'Quarta-feira'
                WHEN 4 THEN 'Quinta-feira'  WHEN 5 THEN 'Sexta-feira'
                WHEN 6 THEN 'Sábado'
            END                                                AS dia_semana_nome,
            EXTRACT(DOW FROM d)::INT IN (0, 6)                 AS eh_fim_semana,
            tipo_dia,
            nome_feriado,
            escopo_feriado,
            h                                                  AS hora,
            m                                                  AS minuto,
            h * 4 + m / 15                                     AS bucket_15min_id,
            lpad(h::text, 2, '0') || ':' ||
                lpad(((m / 15) * 15)::text, 2, '0')           AS bucket_15min_rotulo,
            CASE
                WHEN h < 6  THEN 'Madrugada'
                WHEN h < 12 THEN 'Manhã'
                WHEN h < 18 THEN 'Tarde'
                ELSE             'Noite'
            END                                                AS periodo_dia,
            tipo_dia = 'Dia útil' AND h IN (7, 8, 17, 18)     AS eh_pico,
            CASE
                WHEN tipo_dia = 'Dia útil' AND h IN (7, 8)    THEN '07:00–09:00'
                WHEN tipo_dia = 'Dia útil' AND h IN (17, 18)  THEN '17:00–19:00'
            END                                                AS faixa_pico
        FROM calendario
        """

    def execute(self) -> None:
        start_year, end_year = self._intervalo_anos()
        feriados = calcular_feriados(start_year, end_year)
        self._criar_tmp_feriados(feriados)
        self._con.execute(text(self.query))
        self._con.execute(text("ALTER TABLE dim_tempo ADD PRIMARY KEY (tempo_sk)"))
        self._registrar("dim_tempo")
