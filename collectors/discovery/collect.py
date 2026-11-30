#!/usr/bin/env python3
"""
Descoberta dinâmica de trip_ids via API de timetable da Mobilibus.
Atualiza targets.json com os IDs válidos para o tipo de dia atual
(dia útil, sábado, domingo/feriado têm faixas de trip_id distintas).
"""

import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("discovery")

TIMETABLE_INTERVAL = int(os.environ.get("TIMETABLE_INTERVAL", 3600))

ROUTES_PATH = Path("/app/data/routes.json")
TARGETS_PATH = Path("/app/data/targets.json")


def fetch_trips(route_id: str, session: requests.Session) -> list[dict]:
    url = (
        f"https://mobilibus.com/api/timetable"
        f"?origin=web&v=2&project_id=317&route_id={route_id}"
    )
    try:
        resp = session.get(url, timeout=10)
        resp.raise_for_status()
        trips = resp.json().get("timetable", {}).get("trips", [])
        result = [{"RouteID": route_id, "TripID": str(t["tripId"])} for t in trips]
        log.info("  rota %s → %d trips", route_id, len(result))
        return result
    except Exception as exc:
        log.warning("Falha ao buscar timetable rota %s: %s", route_id, exc)
        return []


def descobrir():
    with open(ROUTES_PATH, encoding="utf-8") as f:
        routes = json.load(f)

    route_ids = [r["RouteID"] for r in routes]
    log.info("Descobrindo trip_ids para %d rotas...", len(route_ids))

    targets = []
    with requests.Session() as session:
        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = {executor.submit(fetch_trips, rid, session): rid for rid in route_ids}
            for future in as_completed(futures):
                targets.extend(future.result())

    if not targets:
        log.error("Nenhum trip_id descoberto — targets.json não atualizado")
        return

    if TARGETS_PATH.exists():
        try:
            existing = json.loads(TARGETS_PATH.read_text(encoding="utf-8"))
            if len(targets) < len(existing) * 0.5:
                log.error(
                    "Resultado suspeito: %d targets vs %d existentes — targets.json não atualizado",
                    len(targets), len(existing),
                )
                return
        except Exception:
            pass

    # Escrita atômica: evita que o pipeline leia um arquivo parcialmente escrito
    tmp = TARGETS_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(targets, f)
    tmp.rename(TARGETS_PATH)

    log.info("targets.json atualizado: %d pares (route_id, trip_id)", len(targets))


if __name__ == "__main__":
    while True:
        try:
            descobrir()
        except Exception as exc:
            log.error("Erro na descoberta: %s", exc)
        log.info("Próxima descoberta em %ds", TIMETABLE_INTERVAL)
        time.sleep(TIMETABLE_INTERVAL)
