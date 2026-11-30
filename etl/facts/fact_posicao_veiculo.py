from sqlalchemy import text
from ..utils import BaseProcessor


class FactPosicaoVeiculoProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE fact_posicao_veiculo AS
        WITH enriquecido AS (
            SELECT
                *,
                (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo') AS capturado_em,
                (
                    EXTRACT(YEAR   FROM (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 100000000
                    + EXTRACT(MONTH  FROM (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 1000000
                    + EXTRACT(DAY    FROM (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 10000
                    + EXTRACT(HOUR   FROM (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo'))::BIGINT * 100
                    + EXTRACT(MINUTE FROM (coletado_em::TIMESTAMPTZ AT TIME ZONE 'America/Sao_Paulo'))::BIGINT
                ) AS tempo_sk,
                CASE
                    WHEN atraso_seg <= 60  THEN 'No horário'
                    WHEN atraso_seg <= 180 THEN 'Atraso leve'
                    WHEN atraso_seg <= 300 THEN 'Atraso moderado'
                    ELSE 'Atraso severo'
                END AS categoria_atraso,
                perc_percorrido >= 90 AS eh_chegando,
                CASE
                    WHEN direcao_graus < 23  OR direcao_graus >= 338 THEN 'N'
                    WHEN direcao_graus < 68  THEN 'NE'
                    WHEN direcao_graus < 113 THEN 'L'
                    WHEN direcao_graus < 158 THEN 'SE'
                    WHEN direcao_graus < 203 THEN 'S'
                    WHEN direcao_graus < 248 THEN 'SO'
                    WHEN direcao_graus < 293 THEN 'O'
                    ELSE 'NO'
                END AS direcao_cardinal
            FROM stg_posicao
        )
        SELECT
            e.tempo_sk,
            v.veiculo_sk,
            f.flags_sk,
            e.setor_sk,
            sc.regiao_sk,
            e.horario_inicio,
            e.capturado_em,
            e.latitude,
            e.longitude,
            e.direcao_graus,
            e.id_viagem,
            e.perc_percorrido,
            e.atraso_seg,
            ROUND((e.atraso_seg / 60.0)::NUMERIC, 2) AS atraso_min,
            e.sequencia
        FROM enriquecido e
        JOIN  dim_veiculo          v  ON v.id_veiculo       = e.id_veiculo
        JOIN  dim_flags_veiculo    f  ON f.categoria_atraso = e.categoria_atraso
                                    AND f.eh_chegando      = e.eh_chegando
                                    AND f.direcao_cardinal = e.direcao_cardinal
        LEFT JOIN dim_setor_censitario sc ON sc.setor_sk = e.setor_sk
        """

    def execute(self) -> None:
        self._con.execute(text(self.query))
        self._registrar("fact_posicao_veiculo")
