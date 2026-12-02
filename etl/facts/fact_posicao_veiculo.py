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
                CASE
                    WHEN atraso_seg IS NULL THEN 'Não informado'
                    WHEN atraso_seg < -60   THEN 'Adiantado'
                    WHEN atraso_seg <= 60   THEN 'No horário'
                    WHEN atraso_seg <= 180  THEN 'Atraso leve'
                    WHEN atraso_seg <= 300  THEN 'Atraso moderado'
                    ELSE                        'Atraso severo'
                END AS categoria_atraso,
                percentual_percorrido >= 90 AS eh_chegando,
                CASE
                    WHEN percentual_percorrido = 100              THEN 'Finalizou'
                    WHEN percentual_percorrido >= 80              THEN 'Chegando'
                    WHEN percentual_percorrido >= 21              THEN 'Meio'
                    ELSE                                               'Início'
                END AS estagio_percurso,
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
            dd.dia_sk,
            dt.hora_sk,
            v.veiculo_sk,
            f.situacao_sk,
            e.setor_sk,
            r.rota_sk,
            e.horario_inicio,
            e.capturado_em,
            e.latitude,
            e.longitude,
            e.direcao_graus,
            e.id_viagem,
            e.percentual_percorrido,
            e.estagio_percurso,
            e.atraso_seg,
            ROUND((e.atraso_seg / 60.0)::NUMERIC, 2) AS atraso_min,
            e.sequencia,
            1 AS quantidade_capturas
        FROM enriquecido e
        JOIN  dim_dia_mes_ano       dd ON dd.data_completa = e.capturado_em::DATE
        JOIN  dim_hora_minuto       dt ON dt.hora   = EXTRACT(HOUR   FROM e.capturado_em)::INT
                                     AND dt.minuto  = EXTRACT(MINUTE FROM e.capturado_em)::INT
        JOIN  dim_veiculo           v  ON v.id_veiculo       = e.id_veiculo
        JOIN  dim_situacao_operacional     f  ON f.categoria_atraso = e.categoria_atraso
                                     AND f.eh_chegando      = e.eh_chegando
                                     AND f.direcao_cardinal = e.direcao_cardinal
        LEFT JOIN (
            SELECT DISTINCT ON (id_rota) rota_sk, id_rota
            FROM dim_rota
            ORDER BY id_rota, rota_sk
        ) r ON r.id_rota = e.id_rota::VARCHAR
        """

    def execute(self) -> None:
        self._con.execute(self.query)
        self._registrar("fact_posicao_veiculo")
