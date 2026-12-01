from services.duckdb import run_query


class QueryRouteByName:
    @staticmethod
    def execute(name: str) -> list[dict[str, str]]:
        res = run_query("""
            SELECT DISTINCT
                id_rota,
                id_viagem,
                nome_rota,
                descricao_direcao
            FROM dim_rota
            WHERE strip_accents(nome_rota) ILIKE '%' || strip_accents(?) || '%' ESCAPE '\\'
            ORDER BY nome_rota
            LIMIT 5
        """, [name])

        return res.to_dict("records")
