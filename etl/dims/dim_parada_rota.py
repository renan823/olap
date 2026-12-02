from ..utils import BaseProcessor


class DimParadaRotaOpcionalProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_parada_rota AS
        SELECT
            r.parada_sk,
            s.route_id     AS id_rota,
            s.trip_id      AS id_viagem,
            s.position     AS posicao,
            s.int_seconds  AS segundos_intervalo
        FROM stg_paradas_rotas s
        JOIN dim_parada r ON r.id_parada = s.stop_id
        ORDER BY s.route_id, s.trip_id, s.position
        """

    def execute(self) -> None:
        if not self._tabela_existe("stg_paradas_rotas"):
            print("  dim_parada_rota: stg_paradas_rotas ausente, pulando")
            return
        self._con.execute(self.query)
        self._registrar("dim_parada_rota")
