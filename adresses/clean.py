#!/usr/bin/env python3
"""
Limpeza e deduplicação dos dados geográficos coletados de São Carlos.
Entrada : adresses/data/neighborhoods.parquet  (bruto do OSM)
Saída   : adresses/data/neighborhoods_clean.parquet
"""

import duckdb
from pathlib import Path

DATA = Path(__file__).parent / "data"

# Bounding box aproximada de São Carlos, SP
LAT_MIN, LAT_MAX = -22.20, -21.80
LNG_MIN, LNG_MAX = -48.10, -47.60


def clean():
    con = duckdb.connect()

    raw = con.execute(f"""
    SELECT * FROM read_parquet('{DATA}/neighborhoods.parquet')
    """).fetchdf()

    print(f"Bruto:        {len(raw)} registros")

    # 1. Remove coordenadas fora do bounding box de São Carlos
    in_bbox = raw[
        raw.latitude.between(LAT_MIN, LAT_MAX) &
        raw.longitude.between(LNG_MIN, LNG_MAX)
    ].copy()
    print(f"Após bbox:    {len(in_bbox)} registros (-{len(raw) - len(in_bbox)} fora da cidade)")

    # 2. Exclui micro-parcelamentos: condomínios, chácaras, loteamentos,
    #    residenciais, quadras e prolongamentos.
    #    Mantém: Jardim X, Vila X, Parque X, bairros reconhecíveis.
    EXCLUIR = (
        r"^(Condomínio|Chácara|Chácaras|Estância|Aracê|Balneário"
        r"|Quadra|Prolongamento|Loteamento|Residencial|N[úu]cleo|[AÁ]rea)"
    )
    filtered = in_bbox[~in_bbox["nome"].str.match(EXCLUIR, na=False)].copy()
    print(f"Após filtro:  {len(filtered)} registros (-{len(in_bbox) - len(filtered)} micro-parcelamentos)")

    # 3. Deduplicação por nome — prioridade: neighbourhood > suburb
    type_priority = {"neighbourhood": 0, "suburb": 1, "quarter": 2}
    filtered["_priority"] = filtered["tipo_osm"].map(type_priority).fillna(9)
    deduped = (
        filtered
        .sort_values("_priority")
        .drop_duplicates(subset="nome", keep="first")
        .drop(columns="_priority")
        .reset_index(drop=True)
    )
    deduped["bairro_sk"] = range(1, len(deduped) + 1)
    print(f"Após dedup:   {len(deduped)} registros (-{len(filtered) - len(deduped)} duplicatas)")

    # 3. Salva Parquet limpo
    out = str(DATA / "neighborhoods_clean.parquet")
    con.execute("CREATE TABLE clean AS SELECT * FROM deduped")
    con.execute(f"COPY clean TO '{out}' (FORMAT PARQUET)")
    print(f"\nSalvo em: adresses/data/neighborhoods_clean.parquet")

    # 4. Resumo por tipo
    summary = deduped.groupby("tipo_osm").size().reset_index(name="quantidade")
    print("\nDistribuição por tipo OSM:")
    for _, row in summary.iterrows():
        print(f"  {row['tipo_osm']:<20} {row['quantidade']:>4}")

    print(f"\n{'Nome':<45} {'Tipo':<15} {'Lat':>10}  {'Lng':>11}")
    print("-" * 85)
    for _, r in deduped.head(20).iterrows():
        print(f"  {r['nome']:<43} {r['tipo_osm']:<15} {r['latitude']:10.6f}  {r['longitude']:11.6f}")

    con.close()
    return deduped


if __name__ == "__main__":
    clean()
