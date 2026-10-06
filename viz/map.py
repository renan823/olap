#!/usr/bin/env python3
"""
Mapa de Voronoi dos bairros de São Carlos.
Gera viz/sao_carlos.html (abrir no navegador).
"""

from pathlib import Path
import os
import numpy as np
import folium
import pandas as pd
from scipy.spatial import Voronoi
from shapely.geometry import Polygon
from sqlalchemy import create_engine, text
import http.server, threading, webbrowser

OUT = Path(__file__).parent / "map.html"

def _engine():
    url = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg2://biel@/olap?host=/var/run/postgresql",
    )
    return create_engine(
        url.replace("postgresql://", "postgresql+psycopg2://", 1)
           .replace("postgres://", "postgresql+psycopg2://", 1)
    )

engine = _engine()
with engine.connect() as con:
    bairros = pd.read_sql(text("""
        SELECT nome, tipo_osm, latitude, longitude
        FROM dim_bairro
        WHERE latitude IS NOT NULL
        ORDER BY nome
    """), con)

# ── Voronoi ────────────────────────────────────────────────────────────────
# Bounding box de São Carlos com margem
BBOX = Polygon([
    (-48.10, -22.20), (-47.60, -22.20),
    (-47.60, -21.80), (-48.10, -21.80),
])

points = bairros[["longitude", "latitude"]].values

# Adiciona pontos-fantasma nas bordas para fechar as regiões infinitas
margin = 0.5
ghosts = np.array([
    [points[:, 0].min() - margin, points[:, 1].mean()],
    [points[:, 0].max() + margin, points[:, 1].mean()],
    [points[:, 0].mean(), points[:, 1].min() - margin],
    [points[:, 0].mean(), points[:, 1].max() + margin],
])
all_points = np.vstack([points, ghosts])

vor = Voronoi(all_points)

# Mapeia cada região original (sem os fantasmas) para seu polígono
regions = []
for i in range(len(points)):
    region_idx = vor.point_region[i]
    vertices_idx = vor.regions[region_idx]
    if -1 in vertices_idx or len(vertices_idx) == 0:
        regions.append(None)
        continue
    poly = Polygon(vor.vertices[vertices_idx]).intersection(BBOX)
    regions.append(poly)

# ── mapa ───────────────────────────────────────────────────────────────────
m = folium.Map(location=[-21.994, -47.893], zoom_start=13, tiles="OpenStreetMap")

COR = {"neighbourhood": "#e74c3c", "suburb": "#3498db"}

for idx, (_, r) in enumerate(bairros.iterrows()):
    poly = regions[idx]
    if poly is None or poly.is_empty:
        continue

    cor = COR.get(r.tipo_osm, "#95a5a6")

    # Shapely usa (lng, lat) → folium usa [lat, lng]
    if isinstance(poly, Polygon):
        polys = [poly]
    else:
        polys = list(poly.geoms)

    for p in polys:
        coords = [[lat, lng] for lng, lat in p.exterior.coords]
        folium.Polygon(
            locations=coords,
            color=cor,
            weight=1.5,
            fill=True,
            fill_color=cor,
            fill_opacity=0.35,
            tooltip=f"{r.nome} ({r.tipo_osm})",
        ).add_to(m)

    # Marcador do centroide
    folium.CircleMarker(
        location=[r.latitude, r.longitude],
        radius=3,
        color=cor,
        fill=True,
        fill_color=cor,
        fill_opacity=1.0,
        tooltip=r.nome,
    ).add_to(m)

legenda = """
<div style="position:fixed;bottom:30px;left:30px;z-index:1000;
     background:white;padding:10px 14px;border-radius:8px;
     box-shadow:0 2px 8px rgba(0,0,0,.25);font-size:13px;line-height:1.8">
  <b>Voronoi dos bairros</b><br>
  <span style="color:#e74c3c">●</span> neighbourhood<br>
  <span style="color:#3498db">●</span> suburb
</div>
"""
m.get_root().html.add_child(folium.Element(legenda))
m.save(str(OUT))
print(f"{len(bairros)} bairros → {OUT}")

# ── servidor HTTP local (evita bloqueio de tiles via file://) ──────────────
PORT = 8765
os.chdir(Path(__file__).parent)

class _Silent(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_): pass

server = http.server.HTTPServer(("", PORT), _Silent)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://localhost:{PORT}/map.html"
print(f"Abrindo: {url}  (Ctrl+C para parar)")
webbrowser.open(url)
try:
    server.serve_forever()
except KeyboardInterrupt:
    print("Servidor encerrado.")
