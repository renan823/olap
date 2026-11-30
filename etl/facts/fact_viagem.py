from sqlalchemy import text
from ..utils import BaseProcessor


class FactViagemProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE fact_viagem AS
        WITH ultimo_atraso AS (
            SELECT DISTINCT ON (veiculo_sk, horario_inicio)
                veiculo_sk, horario_inicio, atraso_seg AS atraso_final_seg
            FROM fact_posicao_veiculo
            ORDER BY veiculo_sk, horario_inicio, capturado_em DESC
        ),
        viagens AS (
            SELECT
                p.veiculo_sk,
                t.data_completa,
                p.horario_inicio,
                MIN(p.tempo_sk)                              AS tempo_sk,
                COUNT(*)                                     AS num_capturas,
                ROUND(AVG(p.atraso_seg)::NUMERIC, 1)        AS atraso_medio_seg,
                MIN(p.atraso_seg)                            AS atraso_minimo_seg,
                MAX(p.atraso_seg)                            AS atraso_maximo_seg,
                MIN(p.perc_percorrido)                       AS perc_inicio,
                MAX(p.perc_percorrido)                       AS perc_fim
            FROM fact_posicao_veiculo p
            JOIN dim_tempo t ON t.tempo_sk = p.tempo_sk
            GROUP BY p.veiculo_sk, t.data_completa, p.horario_inicio
        )
        SELECT
            ROW_NUMBER() OVER (ORDER BY v.veiculo_sk, v.data_completa, v.horario_inicio) AS viagem_sk,
            v.veiculo_sk,
            v.tempo_sk,
            v.horario_inicio,
            v.data_completa,
            v.num_capturas,
            v.atraso_medio_seg,
            v.atraso_minimo_seg,
            v.atraso_maximo_seg,
            u.atraso_final_seg,
            ROUND((v.atraso_medio_seg  / 60.0)::NUMERIC, 2) AS atraso_medio_min,
            ROUND((v.atraso_maximo_seg / 60.0)::NUMERIC, 2) AS atraso_maximo_min,
            v.perc_inicio,
            v.perc_fim
        FROM viagens v
        JOIN ultimo_atraso u ON u.veiculo_sk = v.veiculo_sk AND u.horario_inicio = v.horario_inicio
        """

    def execute(self) -> None:
        self._con.execute(text(self.query))
        self._registrar("fact_viagem")
