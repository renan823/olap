from sqlalchemy import text
from ..utils import BaseProcessor


class DimParadaRotaOpcionalProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_parada_rota AS
        SELECT
            route_id     AS id_rota,
            trip_id      AS id_viagem,
            stop_id      AS id_parada,
            position     AS posicao,
            int_seconds  AS segundos_intervalo,
            wait_seconds AS segundos_espera
        FROM stg_paradas_rotas
        ORDER BY route_id, trip_id, position
        """

    def execute(self) -> None:
        if not self._tabela_existe("stg_paradas_rotas"):
            print("  dim_parada_rota: stg_paradas_rotas ausente, pulando")
            return
        self._con.execute(text(self.query))
        self._registrar("dim_parada_rota")
