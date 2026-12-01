from sqlalchemy import text
from ..utils import BaseProcessor


class DimRotaOpcionalProcessor(BaseProcessor):
    @property
    def query_rota(self) -> str:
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

    @property
    def query_programacao(self) -> str:
        return """
        CREATE TABLE dim_programacao AS
        SELECT
            ROW_NUMBER() OVER (ORDER BY route_id, direction_id, service_id, dep_time) AS programacao_sk,
            route_id     AS id_rota,
            direction_id AS id_direcao,
            service_id   AS id_servico,
            service_desc AS descricao_servico,
            valid_from::DATE AS vigente_de,
            valid_to::DATE   AS vigente_ate,
            sun AS domingo, mon AS segunda, tue AS terca,
            wed AS quarta,  thu AS quinta,  fri AS sexta, sat AS sabado,
            dep_time AS horario_partida,
            arr_time AS horario_chegada,
            extra    AS viagem_extra
        FROM stg_horarios
        """

    @property
    def query_formato_rota(self) -> str:
        return """
        CREATE TABLE dim_formato_rota AS
        SELECT trip_id AS id_viagem, shape_encoded AS geometria_codificada
        FROM stg_formas
        """

    def execute(self) -> None:
        if not self._tabela_existe("stg_rotas"):
            print("  dim_rota / dim_programacao / dim_formato_rota: stg_rotas ausente, pulando")
            return

        self._con.execute(text(self.query_rota))
        self._registrar("dim_rota")

        if self._tabela_existe("stg_horarios"):
            self._con.execute(text(self.query_programacao))
            self._registrar("dim_programacao")

        if self._tabela_existe("stg_formas"):
            self._con.execute(text(self.query_formato_rota))
            self._registrar("dim_formato_rota")
