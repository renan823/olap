#!/usr/bin/env python3
"""
Limpeza e deduplicação dos dados geográficos coletados de São Carlos.
Entrada : geo/data/neighborhoods.parquet  (bruto do OSM)
Saída   : geo/data/bairros_limpos.parquet (e neighborhoods_clean.parquet)
"""

from pathlib import Path
import duckdb

DIRETORIO_DADOS = Path(__file__).parent / "data"

# Caixa delimitadora aproximada de São Carlos, SP
LATITUDE_MINIMA, LATITUDE_MAXIMA = -22.20, -21.80
LONGITUDE_MINIMA, LONGITUDE_MAXIMA = -48.10, -47.60


def limpar():
    con = duckdb.connect()

    caminho_bruto = DIRETORIO_DADOS / "neighborhoods.parquet"
    if not caminho_bruto.exists():
        caminho_bruto = DIRETORIO_DADOS / "bairros.parquet"

    dados_brutos = con.execute(f"""
    SELECT * FROM read_parquet('{caminho_bruto}')
    """).fetchdf()

    print(f"Bruto:        {len(dados_brutos)} registros")

    # 1. Remove coordenadas fora da caixa delimitadora de São Carlos
    em_caixa = dados_brutos[
        dados_brutos.latitude.between(LATITUDE_MINIMA, LATITUDE_MAXIMA)
        & dados_brutos.longitude.between(LONGITUDE_MINIMA, LONGITUDE_MAXIMA)
    ].copy()
    print(
        f"Após bbox:    {len(em_caixa)} registros (-{len(dados_brutos) - len(em_caixa)} fora da cidade)"
    )

    # 2. Exclui micro-parcelamentos: condomínios, chácaras, loteamentos,
    #    residenciais, quadras e prolongamentos.
    #    Mantém: Jardim X, Vila X, Parque X, bairros reconhecíveis.
    EXCLUIR = (
        r"^(Condomínio|Chácara|Chácaras|Estância|Aracê|Balneário"
        r"|Quadra|Prolongamento|Loteamento|Residencial|N[úu]cleo|[AÁ]rea)"
    )
    filtrados = em_caixa[~em_caixa["nome"].str.match(EXCLUIR, na=False)].copy()
    print(
        f"Após filtro:  {len(filtrados)} registros (-{len(em_caixa) - len(filtrados)} micro-parcelamentos)"
    )

    # 3. Deduplicação por nome — prioridade: neighbourhood > suburb
    prioridade_tipo = {"neighbourhood": 0, "suburb": 1, "quarter": 2}
    filtrados["_prioridade"] = filtrados["tipo_osm"].map(prioridade_tipo).fillna(9)
    deduplicados = (
        filtrados.sort_values("_prioridade")
        .drop_duplicates(subset="nome", keep="first")
        .drop(columns="_prioridade")
        .reset_index(drop=True)
    )
    deduplicados["bairro_sk"] = range(1, len(deduplicados) + 1)
    print(
        f"Após dedup:   {len(deduplicados)} registros (-{len(filtrados) - len(deduplicados)} duplicatas)"
    )

    # 4. Salva Parquet limpo (tanto no nome padronizado quanto no original para compatibilidade)
    saida_pt = str(DIRETORIO_DADOS / "bairros_limpos.parquet")
    saida_compat = str(DIRETORIO_DADOS / "neighborhoods_clean.parquet")

    con.execute("CREATE TABLE clean AS SELECT * FROM deduplicados")
    con.execute(f"COPY clean TO '{saida_pt}' (FORMAT PARQUET)")
    con.execute(f"COPY clean TO '{saida_compat}' (FORMAT PARQUET)")
    print(f"\nSalvo em: geo/data/bairros_limpos.parquet e neighborhoods_clean.parquet")

    # 5. Resumo por tipo
    resumo = deduplicados.groupby("tipo_osm").size().reset_index(name="quantidade")
    print("\nDistribuição por tipo OSM:")
    for _, linha in resumo.iterrows():
        print(f"  {linha['tipo_osm']:<20} {linha['quantidade']:>4}")

    print(f"\n{'Nome':<45} {'Tipo':<15} {'Lat':>10}  {'Lng':>11}")
    print("-" * 85)
    for _, r in deduplicados.head(20).iterrows():
        print(
            f"  {r['nome']:<43} {r['tipo_osm']:<15} {r['latitude']:10.6f}  {r['longitude']:11.6f}"
        )

    con.close()
    return deduplicados


clean = limpar

if __name__ == "__main__":
    limpar()
