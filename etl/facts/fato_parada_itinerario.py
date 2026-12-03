from ..utils import BaseProcessor


class FactParadaItinerarioProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE fato_parada_itinerario AS
        WITH acumulado AS (
            SELECT
                pr.id_rota,
                pr.id_viagem,
                pr.posicao,
                SUM(pr.segundos_intervalo) OVER (
                    PARTITION BY pr.id_rota, pr.id_viagem
                    ORDER BY pr.posicao
                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                ) AS tempo_previsto_acumulado_seg
            FROM dim_parada_rota pr
        ),
        parada_setor AS (
            SELECT DISTINCT ON (p.parada_sk)
                p.parada_sk,
                s.setor_sk
            FROM dim_parada p
            CROSS JOIN dim_setor_censitario s
            ORDER BY
                p.parada_sk,
                power(s.latitude_centroide - p.latitude,  2)
                + power(s.longitude_centroide - p.longitude, 2)
        )
        SELECT
            dd.dia_sk,
            r.rota_sk,
            pr.parada_sk,
            ps.setor_sk,
            a.posicao,
            1                               AS quantidade_ocorrencias,
            a.tempo_previsto_acumulado_seg
        FROM acumulado a
        JOIN  dim_parada_rota     pr ON pr.id_viagem      = a.id_viagem
                                   AND pr.posicao         = a.posicao
        JOIN  dim_rota            r  ON r.id_viagem        = a.id_viagem
        JOIN  dim_dia_mes_ano     dd ON dd.data_completa   = CURRENT_DATE
        LEFT JOIN parada_setor    ps ON ps.parada_sk       = pr.parada_sk
        """

    def execute(self) -> None:
        if not self._tabela_existe("dim_parada_rota"):
            print("  fato_parada_itinerario: dim_parada_rota ausente, pulando")
            return
        self._con.execute(self.query)
        self._registrar("fato_parada_itinerario")
