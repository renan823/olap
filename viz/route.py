#!/usr/bin/env python3
"""
Mapa de rota de um ônibus ao longo do tempo, com trajeto encaixado nas ruas (OSRM).
Uso: python3 viz/route.py [vehicle_id]
     Se omitido, usa o veículo com mais posições.
"""

import sys
import os
from pathlib import Path
import numpy as np
import requests
import folium
import pandas as pd
from sqlalchemy import text
import http.server, threading, webbrowser

from utils import decode_polyline, make_engine

OUT = Path(__file__).parent / "route.html"

OSRM_ROUTE = "https://router.project-osrm.org/route/v1/driving"
MAX_WAYPOINTS = 100


def snap_to_roads(lats, lngs):
    """Roteia entre waypoints subamostrados via OSRM, seguindo as ruas."""
    # Remove pontos consecutivos idênticos (ônibus parado)
    pairs = list(dict.fromkeys(zip(lats, lngs)))   # preserva ordem, remove dups consecutivos
    dedup = [pairs[0]]
    for p in pairs[1:]:
        if p != dedup[-1]:
            dedup.append(p)
    print(f"  Após dedup: {len(dedup)} pontos únicos")

    # Subsampla para MAX_WAYPOINTS igualmente espaçados
    if len(dedup) > MAX_WAYPOINTS:
        idx = np.linspace(0, len(dedup) - 1, MAX_WAYPOINTS, dtype=int)
        dedup = [dedup[i] for i in idx]
        print(f"  Subamostrado para {len(dedup)} waypoints")

    coord_str = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in dedup)
    print("  OSRM route...", end=" ", flush=True)
    r = requests.get(
        f"{OSRM_ROUTE}/{coord_str}",
        params={"geometries": "geojson", "overview": "full"},
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()

    if data.get("code") != "Ok":
        print(f"falhou ({data.get('code')}), usando linha reta")
        return [[lat, lng] for lat, lng in dedup]

    coords = data["routes"][0]["geometry"]["coordinates"]
    print(f"ok ({len(coords)} pts na rua)")
    return [[lat, lng] for lng, lat in coords]


# ── carrega dados ──────────────────────────────────────────────────────────
engine = make_engine()

vehicle_id = sys.argv[1] if len(sys.argv) > 1 else None
with engine.connect() as con:
    if vehicle_id is None:
        row = con.execute(text("""
            SELECT v.vehicle_id
            FROM fact_posicao_veiculo f
            JOIN dim_veiculo v ON v.veiculo_sk = f.veiculo_sk
            GROUP BY v.vehicle_id
            ORDER BY COUNT(*) DESC
            LIMIT 1
        """)).fetchone()
        vehicle_id = str(row[0])

    print(f"Veículo: {vehicle_id}")

    df = pd.read_sql(text("""
        SELECT f.snapshot_ts AS position_time, f.lat, f.lng,
               f.perc_travelled, f.heading, f.delay_seg AS delay, f.start_time
        FROM fact_posicao_veiculo f
        JOIN dim_veiculo v ON v.veiculo_sk = f.veiculo_sk
        WHERE v.vehicle_id = :vid
        ORDER BY f.snapshot_ts
    """), con, params={"vid": vehicle_id})

if df.empty:
    print(f"Veículo {vehicle_id} não encontrado.")
    sys.exit(1)

print(f"  {len(df)} posições  |  {df.position_time.iloc[0]} → {df.position_time.iloc[-1]}")

# ── shape da API ou OSRM como fallback ────────────────────────────────────
matched_coords = None
try:
    with engine.connect() as con:
        row = con.execute(text("""
            SELECT s.shape_encoded
            FROM fact_posicao_veiculo f
            JOIN dim_veiculo v ON v.veiculo_sk = f.veiculo_sk
            JOIN dim_shape s ON s.trip_id = f.trip_id
            WHERE v.vehicle_id = :vid AND f.trip_id IS NOT NULL
            LIMIT 1
        """), {"vid": vehicle_id}).fetchone()
        if row:
            matched_coords = [[lat, lng] for lat, lng in decode_polyline(row[0])]
            print(f"Shape da API Mobilibus: {len(matched_coords)} pontos")
except Exception:
    pass  # dados sem trip_id — usa OSRM

if matched_coords is None:
    print("Encaixando rota nas ruas (OSRM)...")
    matched_coords = snap_to_roads(list(df.lat), list(df.lng))

# ── mapa ───────────────────────────────────────────────────────────────────
centro = [df.lat.mean(), df.lng.mean()]
m = folium.Map(location=centro, zoom_start=14, tiles="OpenStreetMap")

# Rota encaixada nas ruas
folium.PolyLine(
    locations=matched_coords,
    color="#2980b9",
    weight=5,
    opacity=0.85,
    tooltip=f"Veículo {vehicle_id}",
).add_to(m)

# Ponto de início e fim
raw_coords = list(zip(df.lat, df.lng))
folium.Marker(
    location=raw_coords[0],
    icon=folium.Icon(color="green", icon="play", prefix="fa"),
    tooltip=f"Início: {df.position_time.iloc[0]}",
).add_to(m)
folium.Marker(
    location=raw_coords[-1],
    icon=folium.Icon(color="red", icon="stop", prefix="fa"),
    tooltip=f"Fim: {df.position_time.iloc[-1]}",
).add_to(m)

# Amostras ao longo do trajeto com info de atraso
step = max(1, len(df) // 20)
for _, r in df.iloc[1:-1:step].iterrows():
    delay_min = round(r.delay / 60, 1)
    cor = "green" if delay_min <= 1 else "orange" if delay_min <= 3 else "red"
    folium.CircleMarker(
        location=[r.lat, r.lng],
        radius=5,
        color=cor,
        fill=True,
        fill_color=cor,
        fill_opacity=0.9,
        tooltip=(
            f"{r.position_time}  |  "
            f"atraso: {delay_min} min  |  "
            f"progresso: {r.perc_travelled}%  |  "
            f"heading: {r.heading}°"
        ),
    ).add_to(m)

title = f"""
<div style="position:fixed;top:16px;left:50%;transform:translateX(-50%);
     z-index:1000;background:white;padding:8px 18px;border-radius:8px;
     box-shadow:0 2px 8px rgba(0,0,0,.25);font-size:14px;font-weight:bold">
  Veículo {vehicle_id} &nbsp;·&nbsp;
  {df.position_time.iloc[0]} → {df.position_time.iloc[-1]} &nbsp;·&nbsp;
  {len(df)} posições
</div>
"""
m.get_root().html.add_child(folium.Element(title))

legenda = """
<div style="position:fixed;bottom:30px;left:30px;z-index:1000;
     background:white;padding:10px 14px;border-radius:8px;
     box-shadow:0 2px 8px rgba(0,0,0,.25);font-size:13px;line-height:1.8">
  <b>Atraso</b><br>
  <span style="color:green">●</span> ≤ 1 min<br>
  <span style="color:orange">●</span> 1–3 min<br>
  <span style="color:red">●</span> > 3 min
</div>
"""
m.get_root().html.add_child(folium.Element(legenda))

m.save(str(OUT))
print(f"Mapa salvo em: {OUT}")

# ── servidor HTTP ──────────────────────────────────────────────────────────
PORT = 8766
os.chdir(Path(__file__).parent)

class _Silent(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_): pass

server = http.server.HTTPServer(("", PORT), _Silent)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://localhost:{PORT}/route.html"
print(f"Abrindo: {url}  (Ctrl+C para parar)")
webbrowser.open(url)
try:
    server.serve_forever()
except KeyboardInterrupt:
    print("Servidor encerrado.")
