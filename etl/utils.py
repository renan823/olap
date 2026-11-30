from sqlalchemy import text


class BaseProcessor:
    def __init__(self, con):
        self._con = con

    def _registrar(self, tabela: str) -> None:
        n = self._con.execute(text(f"SELECT COUNT(*) FROM {tabela}")).scalar()
        print(f"  {tabela:<30} {n:>6} linhas")

    def _tabela_existe(self, tabela: str) -> bool:
        return self._con.execute(text(
            "SELECT COUNT(*) FROM information_schema.tables"
            " WHERE table_schema = 'public' AND table_name = :t"
        ), {"t": tabela}).scalar() > 0


def limpar_tabelas(con) -> None:
    for view in ["vw_mobilidade_clima"]:
        con.execute(text(f"DROP VIEW IF EXISTS {view}"))
    for tabela in [
        "fact_clima_horario", "fact_viagem", "fact_posicao_veiculo",
        "dim_flags_veiculo", "dim_condicao_clima",
        "dim_horario", "dim_forma", "dim_shape", "dim_parada_rota", "dim_parada", "dim_rota",
        "dim_veiculo", "dim_setor_censitario", "dim_regiao_clima", "dim_tempo",
        # legado de execuções anteriores
        "fact_clima_atual", "fact_clima_diario", "dim_fonte_clima",
    ]:
        con.execute(text(f"DROP TABLE IF EXISTS {tabela} CASCADE"))


def resumo(con) -> None:
    tabelas = [
        "dim_tempo", "dim_veiculo", "dim_regiao_clima", "dim_setor_censitario",
        "dim_flags_veiculo", "dim_condicao_clima",
        "dim_rota", "dim_parada", "dim_parada_rota", "dim_horario", "dim_forma",
        "fact_posicao_veiculo", "fact_viagem", "fact_clima_horario",
    ]
    print(f"\n  {'Tabela':<30} {'Linhas':>8}")
    print(f"  {'-'*30} {'-'*8}")
    total = 0
    for t in tabelas:
        existe = con.execute(text(
            "SELECT COUNT(*) FROM information_schema.tables"
            " WHERE table_schema = 'public' AND table_name = :t"
        ), {"t": t}).scalar() > 0
        if not existe:
            continue
        n = con.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
        total += n
        print(f"  {t:<30} {n:>8}")
    print(f"  {'TOTAL':<30} {total:>8}")
