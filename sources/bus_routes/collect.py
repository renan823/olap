#!/usr/bin/env python3
"""
Coleta dados estáticos da API Mobilibus e salva em sources/data/raw/bus_routes/:
  routes.parquet, schedules.parquet, stops.parquet,
  route_stops.parquet, shapes.parquet

Uso: uv run sources/bus_routes/collect.py
"""

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import requests

DATA_DIR = Path(__file__).parent.parent / "data" / "raw" / "bus_routes"
ROUTES_PATH = (
    Path(__file__).parent.parent.parent
    / "sources" / "collectors" / "vehicles" / "config" / "routes.json"
)
BASE_URL = "https://mobilibus.com/api"
PROJECT_ID = 317
MAX_WORKERS = 10


def _fetch_timetable(route_id: str, session: requests.Session) -> dict:
    url = f"{BASE_URL}/timetable?origin=web&v=2&project_id={PROJECT_ID}&route_id={route_id}"
    r = session.get(url, timeout=10)
    r.raise_for_status()
    return r.json()


def _fetch_trip_details(trip_id: int, session: requests.Session) -> dict:
    url = f"{BASE_URL}/trip-details?origin=web&v=2&trip_id={trip_id}"
    r = session.get(url, timeout=10)
    r.raise_for_status()
    return r.json()


def collect() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with open(ROUTES_PATH, encoding="utf-8") as f:
        route_ids = [r["RouteID"] for r in json.load(f)]

    print(f"Coletando timetables para {len(route_ids)} rotas...")

    timetables: dict[str, dict] = {}
    with requests.Session() as session:
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            futures = {ex.submit(_fetch_timetable, rid, session): rid for rid in route_ids}
            for future in as_completed(futures):
                rid = futures[future]
                try:
                    timetables[rid] = future.result()
                except Exception as exc:
                    print(f"  WARN rota {rid}: {exc}")

    routes = []
    schedules = []
    all_trips: list[tuple[str, int]] = []

    for rid, tt in timetables.items():
        for t in tt.get("timetable", {}).get("trips", []):
            routes.append({
                "route_id":    str(tt["routeId"]),
                "short_name":  tt.get("shortName", ""),
                "long_name":   tt.get("longName", ""),
                "trip_id":     str(t["tripId"]),
                "trip_desc":   t.get("tripDesc", ""),
                "direction_id": t.get("directionId", 0),
                "ac":          tt.get("ac", False),
            })
            all_trips.append((rid, int(t["tripId"])))

        for direction in tt.get("timetable", {}).get("directions", []):
            for svc in direction.get("services", []):
                days = svc.get("days", [False] * 7)
                for dep in svc.get("departures", []):
                    schedules.append({
                        "route_id":    str(tt["routeId"]),
                        "direction_id": direction["directionId"],
                        "service_id":  svc["serviceId"],
                        "service_desc": svc.get("desc", ""),
                        "valid_from":  svc.get("start", ""),
                        "valid_to":    svc.get("end", ""),
                        "sun": days[0] if len(days) > 0 else False,
                        "mon": days[1] if len(days) > 1 else False,
                        "tue": days[2] if len(days) > 2 else False,
                        "wed": days[3] if len(days) > 3 else False,
                        "thu": days[4] if len(days) > 4 else False,
                        "fri": days[5] if len(days) > 5 else False,
                        "sat": days[6] if len(days) > 6 else False,
                        "dep_time": dep.get("dep", ""),
                        "arr_time": dep.get("arr", ""),
                        "extra":    dep.get("extra", False),
                    })

    print(f"  {len(routes)} registros de rota×trip, {len(schedules)} horários programados")

    print(f"\nBuscando detalhes de {len(all_trips)} trips (paradas + shapes)...")

    stops_seen: dict[int, bool] = {}
    stops: list[dict] = []
    route_stops: list[dict] = []
    shapes: list[dict] = []

    with requests.Session() as session:
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            futures = {
                ex.submit(_fetch_trip_details, trip_id, session): (rid, trip_id)
                for rid, trip_id in all_trips
            }
            done = 0
            for future in as_completed(futures):
                rid, trip_id = futures[future]
                done += 1
                try:
                    details = future.result()
                except Exception as exc:
                    print(f"  WARN trip {trip_id}: {exc}")
                    continue

                if done % 50 == 0:
                    print(f"  {done}/{len(all_trips)} trips processadas")

                shape = details.get("shape", "")
                if shape:
                    shapes.append({"trip_id": str(trip_id), "shape_encoded": shape})

                for pos, s in enumerate(details.get("stops", [])):
                    sid = s["stopId"]
                    if sid not in stops_seen:
                        stops_seen[sid] = True
                        stops.append({
                            "stop_id": sid,
                            "name":    s.get("name", ""),
                            "lat":     s.get("lat", 0.0),
                            "lng":     s.get("lng", 0.0),
                        })
                    route_stops.append({
                        "route_id":     rid,
                        "trip_id":      str(trip_id),
                        "stop_id":      sid,
                        "position":     pos,
                        "int_seconds":  s.get("int", 0),
                        "wait_seconds": s.get("wait", 0),
                    })

    print(
        f"  {len(stops)} paradas únicas, "
        f"{len(route_stops)} registros rota×parada, "
        f"{len(shapes)} shapes"
    )

    for name, data in [
        ("routes",      routes),
        ("schedules",   schedules),
        ("stops",       stops),
        ("route_stops", route_stops),
        ("shapes",      shapes),
    ]:
        path = DATA_DIR / f"{name}.parquet"
        pd.DataFrame(data).to_parquet(path, index=False)
        print(f"  → {path.relative_to(Path.cwd())}  ({len(data)} registros)")

    print("\nColeta concluída.")


if __name__ == "__main__":
    collect()
