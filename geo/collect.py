#!/usr/bin/env python3
"""
Coleta de dados geográficos de São Carlos, SP
Fonte: OpenStreetMap via Overpass API → bairros, ruas
"""

import json
import time
from pathlib import Path

import requests

DATA = Path(__file__).parent / "data"
DATA.mkdir(exist_ok=True)

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "olap-scc0245/1.0 (academic project)"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get(url: str, **kwargs) -> dict | list:
    resp = SESSION.get(url, timeout=30, **kwargs)
    resp.raise_for_status()
    return resp.json()


def _overpass(query: str, timeout: int = 45) -> list[dict]:
    resp = SESSION.post(
        OVERPASS_URL,
        data={"data": query},
        timeout=timeout + 5,
    )
    resp.raise_for_status()
    return resp.json().get("elements", [])


def _sql_val(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, str):
        escaped = v.replace("'", "''")
        return f"'{escaped}'"
    return str(v)


def _save_json(name: str, data) -> Path:
    path = DATA / f"{name}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    return path


def _save_parquet(table: str, rows: list[tuple], columns: list[str]) -> Path:
    import duckdb

    path = DATA / f"{table}.parquet"
    vals = ",\n    ".join(
        "(" + ", ".join(_sql_val(v) for v in row) + ")"
        for row in rows
    )
    cols = ", ".join(columns)
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t AS SELECT * FROM (VALUES\n    {vals}\n) _({cols})")
    con.execute(f"COPY t TO '{path}' (FORMAT PARQUET)")
    con.close()
    return path


# ---------------------------------------------------------------------------
# Overpass: bairros
# ---------------------------------------------------------------------------

def fetch_neighborhoods() -> list[dict]:
    """
    Busca bairros de São Carlos no OpenStreetMap.
    Tags consideradas: neighbourhood, suburb, quarter.
    """
    query = """
[out:json][timeout:45];
area["name"="São Carlos"]["admin_level"="8"]->.sc;
(
  node(area.sc)["place"~"^(neighbourhood|suburb|quarter)$"];
  way(area.sc) ["place"~"^(neighbourhood|suburb|quarter)$"];
  relation(area.sc)["place"~"^(neighbourhood|suburb|quarter)$"];
);
out center tags;
"""
    print("  [Overpass] bairros...")
    elements = _overpass(query)

    results = []
    for el in elements:
        tags = el.get("tags", {})
        name = tags.get("name")
        if not name:
            continue

        center = el.get("center") or {}
        lat = el.get("lat") or center.get("lat")
        lng = el.get("lon") or center.get("lon")

        results.append({
            "osm_id":      el["id"],
            "osm_type":    el["type"],
            "nome":        name,
            "tipo_osm":    tags.get("place"),
            "latitude":    lat,
            "longitude":   lng,
        })

    results.sort(key=lambda r: r["nome"])
    print(f"     → {len(results)} bairros")
    return results


# ---------------------------------------------------------------------------
# Overpass: ruas
# ---------------------------------------------------------------------------

def fetch_streets() -> list[dict]:
    """
    Busca ruas classificadas de São Carlos no OSM.
    Retorna uma entrada por nome único de via.
    """
    query = """
[out:json][timeout:60];
area["name"="São Carlos"]["admin_level"="8"]->.sc;
way(area.sc)["highway"~"^(primary|secondary|tertiary|residential|living_street)$"]["name"];
out center tags;
"""
    print("  [Overpass] ruas...")
    elements = _overpass(query, timeout=65)

    seen: set[str] = set()
    results = []
    for el in elements:
        tags   = el.get("tags", {})
        name   = tags.get("name")
        if not name or name in seen:
            continue
        seen.add(name)

        center = el.get("center") or {}
        results.append({
            "osm_id":       el["id"],
            "nome":         name,
            "tipo_via":     tags.get("highway"),
            "vel_max_kmh":  tags.get("maxspeed"),
            "mao_unica":    tags.get("oneway") == "yes",
            "superficie":   tags.get("surface"),
            "lat_centro":   center.get("lat"),
            "lng_centro":   center.get("lon"),
        })

    results.sort(key=lambda r: r["nome"])
    print(f"     → {len(results)} ruas únicas")
    return results


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("=== Coleta geográfica — São Carlos SP ===\n")

    neighborhoods = fetch_neighborhoods()
    time.sleep(2)
    streets       = fetch_streets()

    # --- salva JSON bruto ---
    print("\n=== Salvando JSON ===")
    for name, data in [
        ("neighborhoods_osm", neighborhoods),
        ("streets_osm",       streets),
    ]:
        p = _save_json(name, data)
        print(f"  {p.relative_to(Path.cwd())}")

    # --- salva Parquet ---
    print("\n=== Salvando Parquet ===")
    try:
        import duckdb  # noqa: F401

        # neighborhoods.parquet
        nb_rows = [
            (
                i + 1,
                r["nome"],
                r["tipo_osm"],
                r["latitude"],
                r["longitude"],
                r["osm_id"],
            )
            for i, r in enumerate(neighborhoods)
        ]
        p = _save_parquet(
            "neighborhoods",
            nb_rows,
            ["bairro_sk", "nome", "tipo_osm", "latitude", "longitude", "osm_id"],
        )
        print(f"  {p.relative_to(Path.cwd())}")

        # streets.parquet
        st_rows = [
            (
                i + 1,
                r["nome"],
                r["tipo_via"],
                r["vel_max_kmh"],
                r["mao_unica"],
                r["superficie"],
                r["lat_centro"],
                r["lng_centro"],
                r["osm_id"],
            )
            for i, r in enumerate(streets)
        ]
        p = _save_parquet(
            "streets",
            st_rows,
            ["rua_sk", "nome", "tipo_via", "vel_max_kmh", "mao_unica",
             "superficie", "lat_centro", "lng_centro", "osm_id"],
        )
        print(f"  {p.relative_to(Path.cwd())}")

    except ImportError:
        print("  duckdb não encontrado — instale com: pip install duckdb")

    # --- resumo final ---
    print(f"\n{'='*40}")
    print(f"  Bairros OSM : {len(neighborhoods)}")
    print(f"  Ruas OSM    : {len(streets)}")
    print(f"{'='*40}")

    # --- imprime lista de bairros para referência ---
    if neighborhoods:
        print("\nBairros encontrados:")
        for nb in neighborhoods:
            print(f"  {nb['nome']:<35} {nb['tipo_osm']:<15}"
                  f"  lat={nb['latitude']}  lng={nb['longitude']}")
    else:
        print("\nNenhum bairro retornado pelo OSM.")
        print("Dica: São Carlos tem cobertura parcial — verifique em:")
        print("  https://overpass-turbo.eu  com a query acima")


if __name__ == "__main__":
    main()
