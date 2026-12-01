#!/usr/bin/env python3
"""
Mapa interativo de todas as linhas de ônibus com shapes da API Mobilibus.
Lê shapes.parquet e routes.parquet de sources/data/raw/bus_routes/ (gerados por collect.py).

Uso: uv run sources/bus_routes/routes_map.py
"""

import http.server
import os
import threading
import webbrowser
from pathlib import Path

import folium
import pandas as pd

DATA_DIR = Path(__file__).parent.parent / "data" / "raw" / "bus_routes"
OUT = Path(__file__).parent / "routes_map.html"
PORT = 8767

CORES_LINHA = {
    "01": "#e74c3c",
    "04": "#3498db",
    "06": "#2ecc71",
    "08": "#f39c12",
    "13": "#9b59b6",
    "18": "#1abc9c",
    "20": "#e67e22",
    "27": "#c0392b",
}
COR_PADRAO = "#7f8c8d"


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    coords = []
    index = lat = lng = 0
    while index < len(encoded):
        for is_lng in (False, True):
            result = shift = 0
            while True:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lng:
                lng += delta
            else:
                lat += delta
        coords.append((lat / 1e5, lng / 1e5))
    return coords


def build_map() -> None:
    shapes_path = DATA_DIR / "shapes.parquet"
    routes_path = DATA_DIR / "routes.parquet"

    for p in (shapes_path, routes_path):
        if not p.exists():
            raise FileNotFoundError(
                f"{p} não encontrado — execute primeiro: uv run tools/bus/collect.py"
            )

    shapes_df = pd.read_parquet(shapes_path)
    routes_df = pd.read_parquet(routes_path)

    # Um shape representativo por (short_name, direction_id)
    merged = routes_df.merge(shapes_df, on="trip_id", how="inner")
    representative = (
        merged
        .sort_values("trip_id")
        .drop_duplicates(subset=["short_name", "direction_id"])
    )
    print(f"Shapes carregados: {len(representative)} (linhas × direções)")

    m = folium.Map(location=[-22.0175, -47.8908], zoom_start=13, tiles="OpenStreetMap")

    route_layers: dict[str, folium.FeatureGroup] = {}

    for _, row in representative.iterrows():
        short_name   = row["short_name"]
        direction_id = int(row["direction_id"])
        trip_desc    = row.get("trip_desc", "")
        long_name    = row.get("long_name", "")
        encoded      = row["shape_encoded"]

        coords = decode_polyline(encoded)
        if not coords:
            continue

        cor       = CORES_LINHA.get(short_name, COR_PADRAO)
        dir_label = "ida" if direction_id == 0 else "volta"

        if short_name not in route_layers:
            route_layers[short_name] = folium.FeatureGroup(
                name=f"Linha {short_name}", show=True
            )

        folium.PolyLine(
            locations=coords,
            color=cor,
            weight=4 if direction_id == 0 else 3,
            opacity=0.85 if direction_id == 0 else 0.55,
            dash_array=None if direction_id == 0 else "8 4",
            tooltip=(
                f"<b>Linha {short_name}</b> — {dir_label}<br>"
                f"{trip_desc}<br>{long_name}"
            ),
        ).add_to(route_layers[short_name])

    for layer in route_layers.values():
        layer.add_to(m)

    print(f"Linhas desenhadas: {len(route_layers)}")

    # Legenda
    itens = "".join(
        f'<span style="color:{cor}">■</span> Linha {num}&nbsp;&nbsp;'
        for num, cor in CORES_LINHA.items()
        if any(r["short_name"] == num for _, r in representative.iterrows())
    )
    legenda = f"""
<div style="position:fixed;bottom:30px;left:30px;z-index:1000;
     background:white;padding:10px 16px;border-radius:8px;
     box-shadow:0 2px 8px rgba(0,0,0,.25);font-size:13px;line-height:2">
  <b>Linhas</b><br>{itens}<br>
  <span style="opacity:.6">━━</span> ida &nbsp;
  <span style="opacity:.6">╌╌</span> volta
</div>
"""
    m.get_root().html.add_child(folium.Element(legenda))
    folium.LayerControl(collapsed=False).add_to(m)

    m.save(str(OUT))
    print(f"Mapa salvo em: {OUT}")


def serve_and_open() -> None:
    os.chdir(Path(__file__).parent)

    class _Silent(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_): pass

    server = http.server.HTTPServer(("", PORT), _Silent)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://localhost:{PORT}/routes_map.html"
    print(f"Abrindo: {url}  (Ctrl+C para parar)")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Servidor encerrado.")


if __name__ == "__main__":
    build_map()
    serve_and_open()
