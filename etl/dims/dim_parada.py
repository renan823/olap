from sqlalchemy import text
from ..utils import BaseProcessor


class DimParadaOpcionalProcessor(BaseProcessor):
    @property
    def query_parada(self) -> str:
        return """
        CREATE TABLE dim_parada AS
        SELECT
            stop_id  AS id_parada,
            name     AS nome,
            lat      AS latitude,
            lng      AS longitude
        FROM stg_paradas
        ORDER BY stop_id
        """

    @property
    def query_parada_rota(self) -> str:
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
        if not self._tabela_existe("stg_paradas"):
            print("  dim_parada / dim_parada_rota: stg_paradas ausente, pulando")
            return

        self._con.execute(text(self.query_parada))
        self._registrar("dim_parada")

        if self._tabela_existe("stg_paradas_rotas"):
            self._con.execute(text(self.query_parada_rota))
            self._registrar("dim_parada_rota")
