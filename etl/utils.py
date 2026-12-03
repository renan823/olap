import duckdb


class BaseProcessor:
    def __init__(self, con: duckdb.DuckDBPyConnection):
        self._con = con

    def _registrar(self, tabela: str) -> None:
        n = self._con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]
        print(f"  {tabela:<30} {n:>6} linhas")

    def _tabela_existe(self, tabela: str) -> bool:
        return self._con.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?",
            [tabela],
        ).fetchone()[0] > 0


_STAGING = [
    "stg_posicao", "stg_clima_horaria", "stg_setor_censitario",
    "stg_rotas", "stg_paradas", "stg_paradas_rotas", "stg_horarios", "stg_formas",
    "_setores",
]

def limpar_tabelas(con: duckdb.DuckDBPyConnection) -> None:
    for tabela in [
        # nomes atuais
        "fato_clima_horario", "fato_parada_itinerario", "fato_partida_programada",
        "fato_posicao_veiculo",
        # nomes legados (migração de schema anterior)
        "fact_clima_horario", "fact_parada_itinerario", "fact_partida_programada",
        "fact_posicao_veiculo",
        "dim_bucket_15min", "dim_veiculo",
        # dimensões
        "dim_situacao_operacional", "dim_condicao_clima",
        "dim_programacao", "dim_formato_rota", "dim_parada_rota", "dim_parada", "dim_rota",
        "dim_setor_censitario", "dim_regiao_cidade",
        "dim_hora_minuto", "dim_intervalo_15min", "dim_dia_mes_ano",
    ]:
        con.execute(f"DROP TABLE IF EXISTS {tabela}")


def limpar_staging(con: duckdb.DuckDBPyConnection) -> None:
    for tabela in _STAGING:
        con.execute(f"DROP TABLE IF EXISTS {tabela}")


def resumo(con: duckdb.DuckDBPyConnection) -> None:
    tabelas = [
        "dim_dia_mes_ano", "dim_intervalo_15min", "dim_hora_minuto",
        "dim_regiao_cidade", "dim_setor_censitario",
        "dim_situacao_operacional", "dim_condicao_clima",
        "dim_rota", "dim_parada", "dim_parada_rota", "dim_programacao", "dim_formato_rota",
        "fato_posicao_veiculo",
        "fato_partida_programada", "fato_parada_itinerario", "fato_clima_horario",
    ]
    print(f"\n  {'Tabela':<30} {'Linhas':>8}")
    print(f"  {'-'*30} {'-'*8}")
    total = 0
    for t in tabelas:
        existe = con.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?",
            [t],
        ).fetchone()[0] > 0
        if not existe:
            continue
        n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        total += n
        print(f"  {t:<30} {n:>8}")
    print(f"  {'TOTAL':<30} {total:>8}")
