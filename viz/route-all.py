#!/usr/bin/env python3
"""
Mapa de todas as rotas com shapes da API Mobilibus e posições de veículos.
Uso: python3 viz/route-all.py
"""

import os
import http.server
import threading
import webbrowser
from pathlib import Path

import folium
from folium.plugins import MarkerCluster
from sqlalchemy import text

from utils import decode_polyline, make_engine

OUT = Path(__file__).parent / "route-all.html"
PORT = 8767

CORES = {
    "01": "#e74c3c",
    "04": "#3498db",
    "06": "#2ecc71",
    "08": "#f39c12",
    "13": "#9b59b6",
    "18": "#1abc9c",
    "20": "#e67e22",
    "27": "#c0392b",
}
DIR_STYLE = {0: "solid", 1: "dashed"}


engine = make_engine()

with engine.connect() as con:
    # Um shape representativo por (short_name, direction_id)
    shapes = con.execute(text("""
        SELECT DISTINCT ON (r.short_name, r.direction_id)
            r.short_name,
            r.direction_id,
            r.trip_desc,
            r.route_name,
            s.shape_encoded
        FROM dim_rota r
        JOIN dim_shape s ON s.trip_id = r.trip_id
        ORDER BY r.short_name, r.direction_id, r.trip_id
    """)).fetchall()
    print(f"Shapes carregados: {len(shapes)} (rotas × direções)")

    # Posição mais recente de cada veículo via warehouse
    positions = con.execute(text("""
        SELECT DISTINCT ON (v.vehicle_id)
            v.vehicle_id,
            f.lat,
            f.lng,
            r.route_id,
            f.perc_travelled,
            f.delay_seg,
            f.snapshot_ts
        FROM fact_posicao_veiculo f
        JOIN dim_veiculo v ON v.veiculo_sk = f.veiculo_sk
        LEFT JOIN dim_rota r ON r.trip_id = f.trip_id
        ORDER BY v.vehicle_id, f.snapshot_ts DESC
    """)).fetchall()
    print(f"Veículos: {len(positions)}")

    route_names = {
        str(r[0]): r[1]
        for r in con.execute(text(
            "SELECT DISTINCT route_id, short_name FROM dim_rota"
        )).fetchall()
    }

# Centro de São Carlos
m = folium.Map(location=[-22.0175, -47.8908], zoom_start=13, tiles="OpenStreetMap")

# ── shapes por rota ──────────────────────────────────────────────────────────
route_layers: dict[str, folium.FeatureGroup] = {}

for row in shapes:
    short_name, direction_id, trip_desc, route_name, encoded = row
    coords = decode_polyline(encoded)
    if not coords:
        continue

    cor = CORES.get(short_name, "#7f8c8d")
    dir_label = "ida" if direction_id == 0 else "volta"

    layer_key = short_name
    if layer_key not in route_layers:
        route_layers[layer_key] = folium.FeatureGroup(
            name=f"Linha {short_name}", show=True
        )

    folium.PolyLine(
        locations=coords,
        color=cor,
        weight=4 if direction_id == 0 else 3,
        opacity=0.85 if direction_id == 0 else 0.55,
        dash_array=None if direction_id == 0 else "8 4",
        tooltip=f"<b>Linha {short_name}</b> — {dir_label}<br>{trip_desc}<br>{route_name}",
    ).add_to(route_layers[layer_key])

for layer in route_layers.values():
    layer.add_to(m)

print(f"Linhas desenhadas: {len(route_layers)}")

# ── posições de veículos ─────────────────────────────────────────────────────
vehicle_layer = folium.FeatureGroup(name="Veículos", show=True)

for row in positions:
    vehicle_id, lat, lng, route_id, perc, delay, ptime = row
    short = route_names.get(str(route_id), "?") if route_id else "?"
    cor = CORES.get(short, "#7f8c8d")
    delay_min = round((delay or 0) / 60, 1)

    folium.CircleMarker(
        location=[lat, lng],
        radius=7,
        color="white",
        weight=1.5,
        fill=True,
        fill_color=cor,
        fill_opacity=0.9,
        tooltip=(
            f"<b>Veículo {vehicle_id}</b><br>"
            f"Linha: {short}<br>"
            f"Progresso: {perc}%<br>"
            f"Atraso: {delay_min} min<br>"
            f"{ptime}"
        ),
    ).add_to(vehicle_layer)

vehicle_layer.add_to(m)
print(f"Veículos plotados: {len(positions)}")

# ── legenda ──────────────────────────────────────────────────────────────────
itens = "".join(
    f'<span style="color:{cor}">■</span> Linha {num}&nbsp;&nbsp;'
    for num, cor in CORES.items()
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

# ── servidor HTTP ─────────────────────────────────────────────────────────────
os.chdir(Path(__file__).parent)


class _Silent(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_): pass


server = http.server.HTTPServer(("", PORT), _Silent)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://localhost:{PORT}/route-all.html"
print(f"Abrindo: {url}  (Ctrl+C para parar)")
webbrowser.open(url)
try:
    server.serve_forever()
except KeyboardInterrupt:
    print("Servidor encerrado.")
