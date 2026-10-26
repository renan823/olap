import json

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from pandas.io.parquet import os
from scipy.spatial import Voronoi
from shapely.geometry import Polygon
from sqlalchemy import create_engine, text

load_dotenv()

db_url = (
    os.environ["DATABASE_URL"]
    .replace("postgresql://", "postgresql+psycopg2://", 1)
    .replace("postgres://", "postgresql+psycopg2://", 1)
)
engine = create_engine(db_url)

with engine.connect() as con:
    b = pd.read_sql(
        text("""
        SELECT bairro_sk, nome, tipo_osm, latitude, longitude
        FROM dim_bairro WHERE latitude IS NOT NULL ORDER BY nome"""),
        con,
    )

BBOX = Polygon([(-48.10, -22.20), (-47.60, -22.20), (-47.60, -21.80), (-48.10, -21.80)])
pts = b[["longitude", "latitude"]].values
m = 0.5
ghosts = np.array(
    [
        [pts[:, 0].min() - m, pts[:, 1].mean()],
        [pts[:, 0].max() + m, pts[:, 1].mean()],
        [pts[:, 0].mean(), pts[:, 1].min() - m],
        [pts[:, 0].mean(), pts[:, 1].max() + m],
    ]
)
vor = Voronoi(np.vstack([pts, ghosts]))

rows = []
for i, r in enumerate(b.itertuples()):
    idx = vor.regions[vor.point_region[i]]
    if not idx or -1 in idx:
        continue
    geom = Polygon(vor.vertices[idx]).intersection(BBOX)
    parts = (
        [geom]
        if geom.geom_type == "Polygon"
        else [g for g in geom.geoms if g.geom_type == "Polygon"]
    )
    for k, p in enumerate(parts):
        rows.append(
            {
                "bairro_sk": r.bairro_sk,
                "parte": k,
                "nome": r.nome,
                "tipo_osm": r.tipo_osm,
                "poligono": json.dumps(
                    [[round(x, 6), round(y, 6)] for x, y in p.exterior.coords]
                ),
            }
        )

pd.DataFrame(rows).to_sql(
    "dim_bairro_voronoi", engine, if_exists="replace", index=False
)
print(len(rows), "polígonos gravados")
