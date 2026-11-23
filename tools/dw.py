"""
Acesso ao data warehouse gerado por etl/build.py, usado pelo dashboard (tools/dashboard.py).

Constelação de fatos do ETL:
  fact_posicao_veiculo → dim_tempo, dim_veiculo, dim_flags_veiculo, dim_setor_censitario, dim_bairro, dim_regiao_clima
  fact_viagem          → dim_tempo, dim_veiculo (agregação de fact_posicao_veiculo)
  fact_clima_horario   → dim_tempo, dim_regiao_clima, dim_condicao_clima
Dimensões estáticas opcionais (tools/bus): dim_rota, dim_horario, dim_parada, dim_parada_rota, dim_forma

Hierarquia geográfica: posição GPS → setor censitário → bairro → região climática.
fact_posicao_veiculo e fact_clima_horario se cruzam (drill-across) por tempo_sk truncado na hora + regiao_sk.

Fonte dos dados (variável DW_FONTE, padrão "auto"):
  postgres  copia para memória as tabelas do PostgreSQL de DATABASE_URL (somente leitura)
  parquet   lê <DW_PARQUET_DIR>/<tabela>.parquet (padrão: tools/dw_parquet/)
  exemplo   gera dados sintéticos no formato do ETL (bairros e setores reais de geo/data)
  auto      tenta postgres → parquet → exemplo

Visões auxiliares criadas no DuckDB (o warehouse não é alterado):
  vw_clima_hora     fact_clima_horario sem duplicatas (1 leitura por região e hora, a mais recente)
  vw_rota_viagem    id_viagem → rota (requer dim_rota)
  vw_viagem_contexto viagem_sk → id_viagem e região da primeira captura da viagem
"""

from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

DIRETORIO_BASE = Path(__file__).resolve().parent.parent
CAMINHO_BAIRROS = DIRETORIO_BASE / "geo" / "data" / "bairros_limpos.parquet"
if not CAMINHO_BAIRROS.exists():
    CAMINHO_BAIRROS = DIRETORIO_BASE / "geo" / "data" / "neighborhoods_clean.parquet"
CAMINHO_SETORES = DIRETORIO_BASE / "geo" / "data" / "setores_sao_carlos.parquet"

OBRIGATORIAS = [
    "dim_tempo", "dim_veiculo", "dim_regiao_clima", "dim_bairro", "dim_setor_censitario",
    "dim_flags_veiculo", "dim_condicao_clima",
    "fact_posicao_veiculo", "fact_viagem", "fact_clima_horario",
]
OPCIONAIS = ["dim_rota", "dim_horario", "dim_parada", "dim_parada_rota", "dim_forma"]
TABELAS = OBRIGATORIAS + OPCIONAIS

REGIOES = [
    (1, "Centro", "Região Central (Catedral / Centro Comercial)", -22.0175, -47.8908),
    (2, "Norte", "Região Norte (UFSCar / Jardim Santa Felícia)", -21.9840, -47.8810),
    (3, "Sul", "Região Sul (Cidade Aracy / CDHU)", -22.0620, -47.9150),
    (4, "Leste", "Região Leste (Vila Nery / Jockey Club)", -22.0080, -47.8650),
    (5, "Oeste", "Região Oeste (Vila Prado / Redenção / Boa Vista)", -22.0284, -47.9150),
]

DESCRICOES_WMO: dict[int, str] = {
    0: "Céu limpo", 1: "Principalmente limpo", 2: "Parcialmente nublado", 3: "Nublado",
    45: "Neblina", 48: "Neblina com geada",
    51: "Garoa leve", 53: "Garoa moderada", 55: "Garoa densa",
    61: "Chuva leve", 63: "Chuva moderada", 65: "Chuva forte",
    71: "Neve leve", 73: "Neve moderada", 75: "Neve forte", 77: "Grãos de neve",
    80: "Chuva passageira leve", 81: "Chuva passageira moderada", 82: "Chuva passageira forte",
    85: "Neve passageira leve", 86: "Neve passageira forte",
    95: "Trovoada", 96: "Trovoada com granizo leve", 99: "Trovoada com granizo forte",
}


def _carregar_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(DIRETORIO_BASE / ".env")
    load_dotenv(DIRETORIO_BASE / "collectors" / ".env", override=False)


def conectar(fonte: str | None = None) -> tuple[duckdb.DuckDBPyConnection, str]:
    """Retorna uma conexão DuckDB com as tabelas do warehouse e a descrição da fonte usada."""
    _carregar_dotenv()
    fonte = (fonte or os.environ.get("DW_FONTE", "auto")).lower()
    erros: list[str] = []
    con = None

    if fonte in ("auto", "postgres"):
        url = os.environ.get("DATABASE_URL")
        if url:
            try:
                con, descricao = _conectar_postgres(url), "PostgreSQL (DATABASE_URL)"
            except Exception as exc:
                erros.append(f"postgres: {exc}")
        else:
            erros.append("postgres: DATABASE_URL não definida")
        if con is None and fonte == "postgres":
            raise RuntimeError("; ".join(erros))

    if con is None and fonte in ("auto", "parquet"):
        pasta = Path(os.environ.get("DW_PARQUET_DIR", DIRETORIO_BASE / "tools" / "dw_parquet"))
        try:
            con, descricao = _conectar_parquet(pasta), f"Parquet ({pasta})"
        except Exception as exc:
            erros.append(f"parquet: {exc}")
        if con is None and fonte == "parquet":
            raise RuntimeError("; ".join(erros))

    if con is None:
        con = duckdb.connect(":memory:")
        gerar_exemplo(con)
        descricao = "Dados de exemplo (sintéticos)" + (f" — {'; '.join(erros)}" if erros else "")

    _criar_visoes(con)
    return con, descricao


def tabelas_disponiveis(con: duckdb.DuckDBPyConnection) -> set[str]:
    """Tabelas/visões presentes e com pelo menos uma linha."""
    nomes = {r[0] for r in con.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_catalog = current_database()"
    ).fetchall()}
    return {n for n in nomes if con.execute(f"SELECT EXISTS (SELECT 1 FROM {n})").fetchone()[0]}


def _verificar(existentes: set[str]) -> None:
    faltando = [t for t in OBRIGATORIAS if t not in existentes]
    if faltando:
        raise RuntimeError(f"tabelas ausentes: {', '.join(faltando)} (rode `make etl`)")


def _conectar_postgres(url: str) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute("INSTALL postgres")
    con.execute("LOAD postgres")
    url = url.replace("postgresql+psycopg2://", "postgresql://", 1)
    schema = os.environ.get("DW_SCHEMA", "public")
    con.execute(f"ATTACH '{url}' AS dw (TYPE postgres, READ_ONLY)")
    existentes = {
        r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_catalog = 'dw' AND table_schema = ?",
            [schema],
        ).fetchall()
    }
    _verificar(existentes)
    # Cópia local: o dashboard faz dezenas de consultas a cada mudança de filtro
    for t in TABELAS:
        if t in existentes:
            con.execute(f'CREATE TABLE {t} AS SELECT * FROM dw."{schema}"."{t}"')
    con.execute("DETACH dw")
    return con


def _conectar_parquet(pasta: Path) -> duckdb.DuckDBPyConnection:
    if not pasta.is_dir():
        raise RuntimeError(f"pasta {pasta} não existe")
    existentes = {t for t in TABELAS if (pasta / f"{t}.parquet").exists()}
    _verificar(existentes)
    con = duckdb.connect(":memory:")
    for t in existentes:
        con.execute(f"CREATE VIEW {t} AS SELECT * FROM read_parquet('{(pasta / f'{t}.parquet').as_posix()}')")
    return con


def _criar_visoes(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("""
        CREATE OR REPLACE VIEW vw_clima_hora AS
        SELECT * FROM fact_clima_horario
        QUALIFY ROW_NUMBER() OVER (PARTITION BY tempo_sk, regiao_sk ORDER BY coletado_em DESC) = 1
    """)
    con.execute("""
        CREATE OR REPLACE VIEW vw_viagem_contexto AS
        SELECT v.viagem_sk, p.id_viagem, p.regiao_sk
        FROM fact_viagem v
        JOIN (
            SELECT veiculo_sk, horario_inicio, tempo_sk,
                   CAST(ANY_VALUE(id_viagem) AS VARCHAR) AS id_viagem, ANY_VALUE(regiao_sk) AS regiao_sk
            FROM fact_posicao_veiculo GROUP BY ALL
        ) p USING (veiculo_sk, horario_inicio, tempo_sk)
    """)
    tem_rota = con.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'dim_rota'"
    ).fetchone()[0]
    if tem_rota:
        con.execute("""
            CREATE OR REPLACE VIEW vw_rota_viagem AS
            SELECT CAST(id_viagem AS VARCHAR) AS id_viagem, CAST(id_rota AS VARCHAR) AS id_rota,
                   COALESCE(CAST(nome_curto AS VARCHAR), CAST(id_rota AS VARCHAR)) AS rota,
                   nome_rota, id_direcao, descricao_direcao, descricao_viagem
            FROM dim_rota
        """)


def exportar_parquet(con: duckdb.DuckDBPyConnection, pasta: Path) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    existentes = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    for t in TABELAS:
        if t in existentes:
            con.execute(f"COPY {t} TO '{(pasta / f'{t}.parquet').as_posix()}' (FORMAT parquet)")


# ---------------------------------------------------------------------------
# Dados de exemplo (mesmo formato do etl/build.py)
# ---------------------------------------------------------------------------


def _categoria_atraso(seg: np.ndarray) -> np.ndarray:
    return np.select(
        [seg <= 60, seg <= 180, seg <= 300],
        ["No horário", "Atraso leve", "Atraso moderado"],
        "Atraso severo",
    )


def _cardinal(graus: np.ndarray) -> np.ndarray:
    limites = [23, 68, 113, 158, 203, 248, 293, 338]
    nomes = np.array(["N", "NE", "L", "SE", "S", "SO", "O", "NO", "N"])
    return nomes[np.searchsorted(limites, graus, side="right")]


def _haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(a))


def _mais_proximo(lat, lon, ref_lat, ref_lon) -> np.ndarray:
    from scipy.spatial import cKDTree

    arvore = cKDTree(np.column_stack([ref_lat, ref_lon * np.cos(np.radians(-22.0))]))
    return arvore.query(np.column_stack([lat, lon * np.cos(np.radians(-22.0))]))[1]


def _dimensoes_geo() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    regiao = pd.DataFrame(REGIOES, columns=["regiao_sk", "nome_regiao", "descricao", "latitude", "longitude"])
    if CAMINHO_BAIRROS.exists():
        bairro = pd.read_parquet(CAMINHO_BAIRROS)[["bairro_sk", "nome", "tipo_osm", "latitude", "longitude", "osm_id"]]
        bairro = bairro.dropna(subset=["latitude", "longitude"]).reset_index(drop=True)
    else:
        rng = np.random.default_rng(0)
        n = 60
        bairro = pd.DataFrame({
            "bairro_sk": np.arange(1, n + 1), "nome": [f"Bairro {i}" for i in range(1, n + 1)],
            "tipo_osm": "suburb", "latitude": -22.017 + rng.normal(0, 0.02, n),
            "longitude": -47.891 + rng.normal(0, 0.02, n), "osm_id": np.arange(1, n + 1),
        })
    bairro["cidade"], bairro["estado"] = "São Carlos", "SP"
    idx = _mais_proximo(bairro["latitude"].to_numpy(), bairro["longitude"].to_numpy(),
                        regiao["latitude"].to_numpy(), regiao["longitude"].to_numpy())
    bairro["regiao_sk"] = regiao["regiao_sk"].to_numpy()[idx]

    colunas_setor = [
        "setor_sk", "cd_setor", "cd_mun", "nome_municipio", "cd_dist", "nome_distrito", "cd_subdist",
        "nome_subdist", "bairro_sk", "nome_bairro", "regiao_sk", "latitude_centroide", "longitude_centroide",
        "geometria_wkt",
    ]
    if CAMINHO_SETORES.exists():
        setor = pd.read_parquet(CAMINHO_SETORES)
        setor = setor[setor["bairro_sk"].isin(bairro["bairro_sk"])]
        setor = setor.merge(bairro[["bairro_sk", "regiao_sk"]], on="bairro_sk", how="left")[colunas_setor]
    else:
        setor = pd.DataFrame(columns=colunas_setor)
    return regiao, bairro, setor.reset_index(drop=True)


def gerar_exemplo(con: duckdb.DuckDBPyConnection, dias: int = 14, n_rotas: int = 12, semente: int = 42) -> None:
    rng = np.random.default_rng(semente)
    datas = [date.today() - timedelta(days=dias - i) for i in range(dias)]
    nomes_semana = ["Domingo", "Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado"]

    # --- dim_tempo (grão de 1 minuto) ---------------------------------------
    minuto_dia = np.arange(24 * 60)
    tempo = pd.DataFrame({
        "data_completa": np.repeat(pd.to_datetime(datas), len(minuto_dia)),
        "hora": np.tile(minuto_dia // 60, dias),
        "minuto": np.tile(minuto_dia % 60, dias),
    })
    dt = tempo["data_completa"].dt
    tempo["ano"], tempo["mes"], tempo["dia"] = dt.year, dt.month, dt.day
    tempo["dia_semana_num"] = (dt.dayofweek + 1) % 7
    tempo["dia_semana_nome"] = np.array(nomes_semana)[tempo["dia_semana_num"]]
    tempo["eh_fim_semana"] = tempo["dia_semana_num"].isin([0, 6])
    tempo["tempo_sk"] = pd.to_datetime(tempo["data_completa"]).dt.strftime("%Y%m%d").astype("int64") * 10000 \
        + tempo["hora"] * 100 + tempo["minuto"]
    tempo["bucket_15min_id"] = tempo["hora"] * 4 + tempo["minuto"] // 15
    tempo["bucket_15min_rotulo"] = (tempo["hora"].astype(str).str.zfill(2) + ":"
                                    + ((tempo["minuto"] // 15) * 15).astype(str).str.zfill(2))
    tempo["periodo_dia"] = np.select(
        [tempo["hora"] < 6, tempo["hora"] < 12, tempo["hora"] < 18], ["Madrugada", "Manhã", "Tarde"], "Noite"
    )
    tempo["data_completa"] = tempo["data_completa"].dt.date
    dim_tempo = tempo[["tempo_sk", "data_completa", "ano", "mes", "dia", "dia_semana_num", "dia_semana_nome",
                       "eh_fim_semana", "hora", "minuto", "bucket_15min_id", "bucket_15min_rotulo", "periodo_dia"]]

    # --- dimensões geográficas, junk e clima --------------------------------
    dim_regiao, dim_bairro, dim_setor = _dimensoes_geo()
    dim_flags = pd.DataFrame(
        [(c, h, d) for c in ["No horário", "Atraso leve", "Atraso moderado", "Atraso severo"]
         for h in [True, False] for d in ["N", "NE", "L", "SE", "S", "SO", "O", "NO"]],
        columns=["categoria_atraso", "eh_chegando", "direcao_cardinal"],
    )
    dim_flags.insert(0, "flags_sk", np.arange(1, len(dim_flags) + 1))
    flags_idx = {tuple(r[1:]): r[0] for r in dim_flags.itertuples(index=False)}
    dim_cond = pd.DataFrame(
        [(0, None, "Não informado")] + [(c + 1, c, d) for c, d in DESCRICOES_WMO.items()],
        columns=["condicao_sk", "codigo_wmo", "descricao"],
    )

    # --- rotas, viagens (ida/volta), paradas e horários (tools/bus) ---------
    centro = np.array([dim_bairro["latitude"].mean(), dim_bairro["longitude"].mean()])
    servicos = [  # id, descrição, dias (dom..sáb), fator de intervalo
        (1, "Dias úteis", [False, True, True, True, True, True, False], 1.0),
        (2, "Sábados", [False, False, False, False, False, False, True], 1.5),
        (3, "Domingos e feriados", [True, False, False, False, False, False, False], 2.0),
    ]
    rotas, paradas, paradas_rota, horarios, viagens_info = [], [], [], [], []
    id_parada = 28320000
    for r in range(n_rotas):
        ang = rng.uniform(0, 2 * np.pi)
        raio = rng.uniform(0.025, 0.05)
        ini = centro + raio * np.array([np.sin(ang), np.cos(ang)])
        fim = centro - raio * rng.uniform(0.5, 1.0) * np.array([np.sin(ang + rng.normal(0, 0.6)),
                                                               np.cos(ang + rng.normal(0, 0.6))])
        n_par = int(rng.integers(14, 26))
        t = np.linspace(0, 1, n_par)
        pts = ini + (fim - ini) * t[:, None] + np.sin(np.pi * t)[:, None] * rng.normal(0, 0.008, 2) \
            + rng.normal(0, 0.0012, (n_par, 2))
        ids = np.arange(id_parada, id_parada + n_par)
        id_parada += n_par
        paradas += [{"id_parada": int(i), "nome": f"Parada {i}", "latitude": la, "longitude": lo}
                    for i, (la, lo) in zip(ids, pts)]
        id_rota = 942420 + r
        curto = f"{r + 1:02d}"
        nome = f"Bairro {chr(65 + r)} x Terminal Central"
        duracao = int(rng.integers(35, 70))
        intervalo = int(rng.choice([10, 15, 20, 30]))
        for direcao in (0, 1):
            id_viagem = 5400000 + r * 10 + direcao
            seq = ids if direcao == 0 else ids[::-1]
            p = pts if direcao == 0 else pts[::-1]
            rotas.append({
                "id_rota": id_rota, "nome_curto": curto, "nome_rota": nome, "id_viagem": id_viagem,
                "descricao_viagem": nome.split(" x ")[direcao], "id_direcao": direcao,
                "descricao_direcao": "Ida" if direcao == 0 else "Volta", "ar_condicionado": bool(r % 3 == 0),
            })
            interv = rng.uniform(0.8, 1.2, n_par - 1)
            interv = np.round(interv / interv.sum() * duracao * 60).astype(int)
            paradas_rota += [{"id_rota": id_rota, "id_viagem": id_viagem, "id_parada": int(s), "posicao": k,
                              "segundos_intervalo": int(0 if k == 0 else interv[k - 1]), "segundos_espera": 0}
                             for k, s in enumerate(seq)]
            viagens_info.append({"id_rota": id_rota, "id_viagem": id_viagem, "duracao": duracao,
                                 "t_parada": np.concatenate([[0], np.cumsum(interv)]) / 60,
                                 "lat": p[:, 0], "lon": p[:, 1]})
            for id_serv, desc, dias_serv, fator in servicos:
                passo = int(intervalo * fator)
                for s in range(5 * 60 + direcao * passo // 2, 23 * 60, passo):
                    extra = id_serv == 1 and s // 60 in (6, 7, 17, 18) and rng.random() < 0.1
                    chegada = s + duracao
                    horarios.append({
                        "id_rota": id_rota, "id_direcao": direcao, "id_servico": 394800 + id_serv,
                        "descricao_servico": desc, "vigente_de": datas[0] - timedelta(days=60),
                        "vigente_ate": datas[-1] + timedelta(days=60),
                        **dict(zip(["domingo", "segunda", "terca", "quarta", "quinta", "sexta", "sabado"], dias_serv)),
                        "horario_partida": f"{s // 60:02d}:{s % 60:02d}",
                        "horario_chegada": f"{chegada // 60 % 24:02d}:{chegada % 60:02d}",
                        "viagem_extra": bool(extra), "_minuto": s,
                    })
    dim_rota = pd.DataFrame(rotas)
    dim_rota.insert(0, "rota_sk", np.arange(1, len(dim_rota) + 1))
    dim_parada = pd.DataFrame(paradas)
    dim_parada_rota = pd.DataFrame(paradas_rota)
    horarios_df = pd.DataFrame(horarios)
    dim_horario = horarios_df.drop(columns="_minuto")
    dim_horario.insert(0, "horario_sk", np.arange(1, len(dim_horario) + 1))

    # --- clima horário por macrorregião --------------------------------------
    n_h, n_r = dias * 24, len(dim_regiao)
    hora_do_dia = np.arange(n_h) % 24
    temp_cidade = 22 + 6 * np.sin((hora_do_dia - 9) / 24 * 2 * np.pi) + np.repeat(rng.normal(0, 2, dias), 24)
    chuva_cidade = np.zeros(n_h)
    for d in range(dias):
        if rng.random() < 0.45:
            ini_h = d * 24 + int(rng.integers(13, 20))
            dur = int(rng.integers(1, 5))
            chuva_cidade[ini_h:ini_h + dur] = rng.gamma(1.5, 2.5, dur)
    chuva = np.clip(chuva_cidade[:, None] * rng.uniform(0.3, 1.7, (n_h, n_r)) + rng.normal(0, 0.1, (n_h, n_r)), 0, None)
    chuva[chuva < 0.15] = 0
    temp = temp_cidade[:, None] + rng.normal(0, 0.6, (n_h, n_r)) - 0.3 * chuva
    umid = np.clip(65 - 2.2 * (temp - 22) + 4 * chuva + rng.normal(0, 4, (n_h, n_r)), 20, 100)
    nuvens = np.clip(np.where(chuva > 0, 85, 30) + rng.normal(0, 18, (n_h, n_r)), 0, 100)
    wmo = np.select([chuva >= 7.6, chuva >= 2.5, chuva > 0, nuvens > 85, nuvens > 55, nuvens > 20],
                    [65, 63, 61, 3, 2, 1], 0)
    wmo = np.where((chuva >= 7.6) & (rng.random((n_h, n_r)) < 0.4), 95, wmo)
    ts = pd.Timestamp(datas[0]) + pd.to_timedelta(np.arange(n_h), unit="h")
    fact_clima = pd.DataFrame({
        "tempo_sk": np.repeat(ts.strftime("%Y%m%d%H").astype("int64") * 100, n_r),
        "regiao_sk": np.tile(dim_regiao["regiao_sk"].to_numpy(), n_h),
        "condicao_sk": (wmo + 1).ravel(),
        "valido_em_ts": np.repeat(ts.tz_localize("America/Sao_Paulo"), n_r),
        "coletado_em": np.repeat((ts + pd.Timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ"), n_r),
        "temperatura_2m": temp.ravel().round(1),
        "umidade_relativa_pct": umid.ravel().round(0),
        "temperatura_aparente": (temp + 0.08 * (umid - 50) / 10).ravel().round(1),
        "precipitacao_mm": chuva.ravel().round(1),
        "chuva_mm": chuva.ravel().round(1),
        "codigo_wmo": wmo.ravel(),
        "velocidade_vento_kmh": np.clip(rng.gamma(2.5, 3.5, (n_h, n_r)) + 2 * chuva, 0, None).ravel().round(1),
        "direcao_vento_graus": rng.uniform(0, 360, n_h * n_r).round(0),
    })
    fact_clima.insert(0, "clima_sk", np.arange(1, len(fact_clima) + 1))

    # --- posições (coleta a cada 2 min por veículo em operação) -------------
    reg_lat, reg_lon = dim_regiao["latitude"].to_numpy(), dim_regiao["longitude"].to_numpy()
    pico = lambda h: 1 + 0.9 * np.exp(-((h - 7.5) ** 2) / 1.5) + 1.1 * np.exp(-((h - 17.8) ** 2) / 2)
    nomes_dias = ["domingo", "segunda", "terca", "quarta", "quinta", "sexta", "sabado"]
    posicoes = []
    for dia_idx, d in enumerate(datas):
        coluna_dia = nomes_dias[(d.weekday() + 1) % 7]
        do_dia = horarios_df[horarios_df[coluna_dia]]
        for v in viagens_info:
            regiao_idx = _mais_proximo(np.array([v["lat"].mean()]), np.array([v["lon"].mean()]), reg_lat, reg_lon)[0]
            saidas = do_dia[(do_dia["id_rota"] == v["id_rota"])
                            & (do_dia["id_direcao"] == v["id_viagem"] % 10)]["_minuto"].to_numpy()
            for k, s in enumerate(saidas):
                if rng.random() < 0.07:  # viagem sem rastreamento
                    continue
                dur = v["duracao"]
                h = s // 60
                minutos_v = np.arange(0, dur + 1, 2)
                frac = minutos_v / dur
                hora_abs = np.minimum(dia_idx * 24 + (s + minutos_v) // 60, n_h - 1)
                chuva_h = chuva[hora_abs, regiao_idx]
                atraso = (rng.normal(30, 60) + 220 * (pico(h) - 1) * frac + 110 * chuva_h * frac
                          + rng.normal(0, 30, len(minutos_v)))
                t_real = np.clip(minutos_v - atraso / 60, 0, dur)
                lat = np.interp(t_real, v["t_parada"], v["lat"]) + rng.normal(0, 0.0002, len(minutos_v))
                lon = np.interp(t_real, v["t_parada"], v["lon"]) + rng.normal(0, 0.0002, len(minutos_v))
                minuto_abs = s + minutos_v
                ok = minuto_abs < 24 * 60
                posicoes.append(pd.DataFrame({
                    "id_veiculo": str(2000 + (v["id_rota"] - 942420) * 4 + k % 4),
                    "data": d, "minuto_abs": minuto_abs, "segundo": rng.integers(0, 60, len(minutos_v)),
                    "horario_inicio": f"{h:02d}:{s % 60:02d}", "id_viagem": str(v["id_viagem"]),
                    "latitude": lat.round(6), "longitude": lon.round(6),
                    "atraso_seg": atraso.round().astype(int),
                    "perc_percorrido": (np.clip(t_real / dur, 0, 1) * 100).round().astype(int),
                    "sequencia": np.searchsorted(v["t_parada"], t_real, side="right"),
                })[ok])
    pos = pd.concat(posicoes, ignore_index=True)
    dim_veiculo = pd.DataFrame({"id_veiculo": sorted(pos["id_veiculo"].unique())})
    dim_veiculo.insert(0, "veiculo_sk", np.arange(1, len(dim_veiculo) + 1))
    pos = pos.merge(dim_veiculo, on="id_veiculo")
    pos["capturado_em"] = (pd.to_datetime(pos["data"]) + pd.to_timedelta(pos["minuto_abs"], unit="m")
                           + pd.to_timedelta(pos["segundo"], unit="s"))
    pos["tempo_sk"] = pos["capturado_em"].dt.strftime("%Y%m%d%H%M").astype("int64")
    pos = pos.sort_values(["veiculo_sk", "data", "horario_inicio", "capturado_em"]).reset_index(drop=True)
    grupos = pos.groupby(["veiculo_sk", "data", "horario_inicio"])
    dlat, dlon = grupos["latitude"].diff().bfill().fillna(0), grupos["longitude"].diff().bfill().fillna(0)
    pos["direcao_graus"] = (np.degrees(np.arctan2(dlon, dlat)) % 360).round().astype(int)

    lat, lon = pos["latitude"].to_numpy(), pos["longitude"].to_numpy()
    if len(dim_setor):
        i = _mais_proximo(lat, lon, dim_setor["latitude_centroide"].to_numpy(), dim_setor["longitude_centroide"].to_numpy())
        ref = dim_setor.iloc[i]
        pos["setor_sk"] = ref["setor_sk"].to_numpy()
        pos["bairro_sk"], pos["regiao_sk"] = ref["bairro_sk"].to_numpy(), ref["regiao_sk"].to_numpy()
        pos["dist_setor_km"] = _haversine_km(lat, lon, ref["latitude_centroide"].to_numpy(), ref["longitude_centroide"].to_numpy())
    else:
        i = _mais_proximo(lat, lon, dim_bairro["latitude"].to_numpy(), dim_bairro["longitude"].to_numpy())
        ref = dim_bairro.iloc[i]
        pos["setor_sk"] = pd.array([None] * len(pos), dtype="Int64")
        pos["bairro_sk"], pos["regiao_sk"] = ref["bairro_sk"].to_numpy(), ref["regiao_sk"].to_numpy()
        pos["dist_setor_km"] = _haversine_km(lat, lon, ref["latitude"].to_numpy(), ref["longitude"].to_numpy())
    pos["dist_setor_km"] = pos["dist_setor_km"].round(3)
    chaves = zip(_categoria_atraso(pos["atraso_seg"].to_numpy()), pos["perc_percorrido"].to_numpy() >= 90,
                 _cardinal(pos["direcao_graus"].to_numpy()))
    pos["flags_sk"] = [flags_idx[(c, bool(h), d)] for c, h, d in chaves]
    pos["atraso_min"] = (pos["atraso_seg"] / 60).round(2)
    fact_posicao = pos[[
        "tempo_sk", "veiculo_sk", "flags_sk", "setor_sk", "bairro_sk", "regiao_sk", "horario_inicio",
        "capturado_em", "latitude", "longitude", "direcao_graus", "id_viagem", "perc_percorrido",
        "atraso_seg", "atraso_min", "dist_setor_km", "sequencia",
    ]]

    tabelas = {
        "dim_tempo": dim_tempo, "dim_veiculo": dim_veiculo, "dim_regiao_clima": dim_regiao,
        "dim_bairro": dim_bairro, "dim_setor_censitario": dim_setor, "dim_flags_veiculo": dim_flags,
        "dim_condicao_clima": dim_cond, "dim_rota": dim_rota, "dim_horario": dim_horario,
        "dim_parada": dim_parada, "dim_parada_rota": dim_parada_rota,
        "fact_posicao_veiculo": fact_posicao, "fact_clima_horario": fact_clima,
    }
    for nome, df in tabelas.items():
        con.register("_tmp", df)
        con.execute(f"CREATE OR REPLACE TABLE {nome} AS SELECT * FROM _tmp")
        con.unregister("_tmp")

    # fact_viagem com a mesma agregação do ETL
    con.execute("""
        CREATE OR REPLACE TABLE fact_viagem AS
        WITH ultimo_atraso AS (
            SELECT p.veiculo_sk, t.data_completa, p.horario_inicio,
                   ARG_MAX(p.atraso_seg, p.capturado_em) AS atraso_final_seg
            FROM fact_posicao_veiculo p JOIN dim_tempo t USING (tempo_sk) GROUP BY ALL
        ),
        viagens AS (
            SELECT p.veiculo_sk, t.data_completa, p.horario_inicio,
                   MIN(p.tempo_sk) AS tempo_sk, COUNT(*) AS num_capturas,
                   ROUND(AVG(p.atraso_seg), 1) AS atraso_medio_seg,
                   MIN(p.atraso_seg) AS atraso_minimo_seg, MAX(p.atraso_seg) AS atraso_maximo_seg,
                   MIN(p.perc_percorrido) AS perc_inicio, MAX(p.perc_percorrido) AS perc_fim
            FROM fact_posicao_veiculo p JOIN dim_tempo t USING (tempo_sk) GROUP BY ALL
        )
        SELECT ROW_NUMBER() OVER (ORDER BY v.veiculo_sk, v.data_completa, v.horario_inicio) AS viagem_sk,
               v.veiculo_sk, v.tempo_sk, v.horario_inicio, v.data_completa, v.num_capturas,
               v.atraso_medio_seg, v.atraso_minimo_seg, v.atraso_maximo_seg, u.atraso_final_seg,
               ROUND(v.atraso_medio_seg / 60.0, 2) AS atraso_medio_min,
               ROUND(v.atraso_maximo_seg / 60.0, 2) AS atraso_maximo_min,
               v.perc_inicio, v.perc_fim
        FROM viagens v JOIN ultimo_atraso u USING (veiculo_sk, data_completa, horario_inicio)
    """)


if __name__ == "__main__":
    import sys

    destino = Path(sys.argv[1]) if len(sys.argv) > 1 else DIRETORIO_BASE / "tools" / "dw_parquet"
    conexao, origem = conectar(os.environ.get("DW_FONTE", "auto"))
    exportar_parquet(conexao, destino)
    print(f"{origem} → {destino}")
    for t in TABELAS:
        if t in tabelas_disponiveis(conexao):
            print(f"  {t:<26} {conexao.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:>8}")
