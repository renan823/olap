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


_STAGING = [
    "stg_posicao", "stg_clima_horaria", "stg_setor_censitario",
    "stg_rotas", "stg_paradas", "stg_paradas_rotas", "stg_horarios", "stg_formas",
]

def limpar_tabelas(con) -> None:
    for tabela in [
        "fact_clima_horario", "fact_parada_itinerario", "fact_partida_programada",
        "fact_posicao_veiculo",
        "dim_situacao_operacional", "dim_condicao_clima",
        "dim_programacao", "dim_formato_rota", "dim_parada_rota", "dim_parada", "dim_rota",
        "dim_veiculo", "dim_setor_censitario", "dim_regiao_cidade",
        "dim_hora_minuto", "dim_dia_mes_ano",
    ]:
        con.execute(text(f"DROP TABLE IF EXISTS {tabela} CASCADE"))


def limpar_staging(con) -> None:
    for tabela in _STAGING:
        con.execute(text(f"DROP TABLE IF EXISTS {tabela} CASCADE"))


def resumo(con) -> None:
    tabelas = [
        "dim_dia_mes_ano", "dim_hora_minuto",
        "dim_veiculo", "dim_regiao_cidade", "dim_setor_censitario",
        "dim_situacao_operacional", "dim_condicao_clima",
        "dim_rota", "dim_parada", "dim_parada_rota", "dim_programacao", "dim_formato_rota",
        "fact_posicao_veiculo",
        "fact_partida_programada", "fact_parada_itinerario", "fact_clima_horario",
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
