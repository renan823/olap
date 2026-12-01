from services.duckdb import run_query
from utils.format import fmt_num


class QueryPositionKPIs:
    @staticmethod
    def execute() -> dict[str, str]:
        res = run_query("""
            SELECT
                COUNT(*) AS capturas,
                COUNT(DISTINCT f.veiculo_sk) AS veiculos,
                COUNT(DISTINCT f.id_viagem) AS itinerarios,
                AVG(f.atraso_seg) / 60.0 AS atraso_medio,
                AVG(CASE WHEN fl.categoria_atraso = 'No horário' THEN 1 ELSE 0 END) AS pct_horario
            FROM fact_posicao_veiculo f
            JOIN dim_situacao_operacional fl USING (situacao_sk)
        """)

        return {
            "capturas": fmt_num(res["capturas"][0]),
            "veiculos": fmt_num(res["veiculos"][0]),
            "itinerarios": fmt_num(res["itinerarios"][0]),
            "atraso_medio": fmt_num(res["atraso_medio"][0], "{:.2f} min"),
            "pct_horario": fmt_num(100 * res["pct_horario"][0], "{:.1f}%"),
        }


class QueryVehicleKPIs:
    @staticmethod
    def execute() -> dict[str, str]:
        res = run_query("""
            SELECT
                COUNT(*) AS viagens,
                AVG(atraso_final_seg) / 60.0 AS atraso_final
            FROM fact_viagem f
        """)

        return {
            "viagens": fmt_num(res["viagens"][0]),
            "atraso_final": fmt_num(res["atraso_final"][0], "{:.2f} min"),
        }
