from sqlalchemy import text
from ..utils import BaseProcessor


class DimTempoProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_tempo AS
        SELECT
            (
                EXTRACT(YEAR  FROM d)::BIGINT * 100000000
                + EXTRACT(MONTH FROM d)::BIGINT * 1000000
                + EXTRACT(DAY   FROM d)::BIGINT * 10000
                + h::BIGINT * 100 + m::BIGINT
            ) AS tempo_sk,
            d                                                AS data_completa,
            EXTRACT(YEAR  FROM d)::INT                       AS ano,
            EXTRACT(MONTH FROM d)::INT                       AS mes,
            EXTRACT(DAY   FROM d)::INT                       AS dia,
            EXTRACT(DOW   FROM d)::INT                       AS dia_semana_num,
            CASE EXTRACT(DOW FROM d)::INT
                WHEN 0 THEN 'Domingo'
                WHEN 1 THEN 'Segunda-feira'
                WHEN 2 THEN 'Terça-feira'
                WHEN 3 THEN 'Quarta-feira'
                WHEN 4 THEN 'Quinta-feira'
                WHEN 5 THEN 'Sexta-feira'
                WHEN 6 THEN 'Sábado'
            END                                              AS dia_semana_nome,
            EXTRACT(DOW FROM d)::INT IN (0, 6)              AS eh_fim_semana,
            h                                                AS hora,
            m                                                AS minuto,
            h * 4 + m / 15                                   AS bucket_15min_id,
            lpad(h::text, 2, '0') || ':' || lpad(((m/15)*15)::text, 2, '0') AS bucket_15min_rotulo,
            CASE
                WHEN h < 6  THEN 'Madrugada'
                WHEN h < 12 THEN 'Manhã'
                WHEN h < 18 THEN 'Tarde'
                ELSE             'Noite'
            END AS periodo_dia
        FROM (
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
        ) datas
        CROSS JOIN generate_series(0, 23) AS s_hora(h)
        CROSS JOIN generate_series(0, 59) AS s_minuto(m)
        """

    def execute(self) -> None:
        self._con.execute(text(self.query))
        self._con.execute(text("ALTER TABLE dim_tempo ADD PRIMARY KEY (tempo_sk)"))
        self._registrar("dim_tempo")
