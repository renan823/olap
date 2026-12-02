from ..utils import BaseProcessor


class DimRotaOpcionalProcessor(BaseProcessor):
    @property
    def query(self) -> str:
        return """
        CREATE TABLE dim_rota AS
        WITH rotas_cadastradas AS (
            SELECT
                CAST(route_id AS VARCHAR) AS route_id,
                short_name,
                long_name,
                trip_id,
                trip_desc,
                direction_id
            FROM stg_rotas
        ),
        rotas_observadas_sem_cadastro AS (
            SELECT DISTINCT
                CAST(p.id_rota AS VARCHAR) AS route_id,
                CAST(NULL AS VARCHAR) AS short_name,
                CAST(NULL AS VARCHAR) AS long_name,
                CAST(NULL AS VARCHAR) AS trip_id,
                CAST(NULL AS VARCHAR) AS trip_desc,
                CAST(NULL AS BIGINT) AS direction_id
            FROM stg_posicao p
            WHERE p.id_rota IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM rotas_cadastradas r
                  WHERE r.route_id = CAST(p.id_rota AS VARCHAR)
              )
        ),
        todas_rotas AS (
            SELECT * FROM rotas_cadastradas
            UNION ALL
            SELECT * FROM rotas_observadas_sem_cadastro
        )
        SELECT
            ROW_NUMBER() OVER (ORDER BY route_id, direction_id, trip_id) AS rota_sk,
            route_id     AS id_rota,
            short_name   AS nome_curto,
            long_name    AS nome_rota,
            trip_id      AS id_viagem,
            trip_desc    AS descricao_viagem,
            direction_id AS id_direcao,
            CASE direction_id WHEN 0 THEN 'Ida' WHEN 1 THEN 'Volta' END AS descricao_direcao
        FROM todas_rotas
        """

    def execute(self) -> None:
        if not self._tabela_existe("stg_rotas"):
            print("  dim_rota: stg_rotas ausente, pulando")
            return
        self._con.execute(self.query)
        self._registrar("dim_rota")
