from sqlalchemy import text
from ..utils import BaseProcessor


class DimRotaOpcionalProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_rota AS
        SELECT
            ROW_NUMBER() OVER (ORDER BY route_id, direction_id, trip_id) AS rota_sk,
            route_id     AS id_rota,
            short_name   AS nome_curto,
            long_name    AS nome_rota,
            trip_id      AS id_viagem,
            trip_desc    AS descricao_viagem,
            direction_id AS id_direcao,
            CASE direction_id WHEN 0 THEN 'Ida' ELSE 'Volta' END AS descricao_direcao,
            ac           AS ar_condicionado
        FROM stg_rotas
        """

    def execute(self) -> None:
        if not self._tabela_existe("stg_rotas"):
            print("  dim_rota: stg_rotas ausente, pulando")
            return
        self._con.execute(text(self.query))
        self._registrar("dim_rota")
