#!/usr/bin/env python3
"""Monitor de coleta — envia alertas no Telegram quando algo dá errado."""

import datetime
import json
import logging
import os
import time
from pathlib import Path

import docker
import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("monitor")

BOT_TOKEN       = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID         = os.environ["TELEGRAM_CHAT_ID"]
DATA_DIR        = Path(os.environ.get("DATA_DIR", "/data"))
TARGETS_PATH    = Path(os.environ.get("TARGETS_PATH", "/app/targets/targets.json"))
VEHICLES_CONTAINER = os.environ.get("VEHICLES_CONTAINER", "redpanda_vehicles_worker")
CHECK_INTERVAL  = int(os.environ.get("CHECK_INTERVAL", 300))   # 5 min
ALERT_COOLDOWN  = int(os.environ.get("ALERT_COOLDOWN", 1800))  # 30 min sem repetir
RESTART_COOLDOWN = int(os.environ.get("RESTART_COOLDOWN", 3600))  # 1h entre restarts automáticos

STATE_FILE = Path("/tmp/monitor_state.json")
BRT = datetime.timezone(datetime.timedelta(hours=-3))


def now_brt():
    return datetime.datetime.now(BRT)


def vehicles_path(dt=None):
    dt = dt or now_brt()
    return DATA_DIR / f"raw/vehicles/year={dt:%Y}/month={dt:%m}/day={dt:%d}/vehicles.jsonl"


def send(text):
    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"},
            timeout=10,
        ).raise_for_status()
    except Exception as exc:
        log.warning("Falha ao enviar Telegram: %s", exc)


def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state))


def can_alert(state, key):
    return time.time() - state.get(f"alerted_at_{key}", 0) > ALERT_COOLDOWN


def mark_alerted(state, key):
    state[f"alerted_at_{key}"] = time.time()
    state[f"firing_{key}"] = True


def resolve(state, key, msg):
    if state.pop(f"firing_{key}", False):
        state.pop(f"alerted_at_{key}", None)
        send(f"✅ {msg}")


def targets_fresh():
    """Retorna True se targets.json foi atualizado no último ciclo esperado."""
    if not TARGETS_PATH.exists():
        return False
    return time.time() - TARGETS_PATH.stat().st_mtime < 7200


def api_has_active_vehicles():
    """
    Testa algumas rotas aleatórias da API.
    Retorna True se qualquer uma retornar veículos ativos (HTTP 200 com body).
    Retorna False se todas forem 404 (sem ônibus no momento).
    Lança exceção se a API estiver fora do ar.
    """
    import random
    targets = json.loads(TARGETS_PATH.read_text())
    sample = random.sample(targets, min(5, len(targets)))
    for t in sample:
        resp = requests.get(
            "https://mobilibus.com/api/vehicles",
            params={"origin": "web", "trip_id": t["TripID"], "route_id": t["RouteID"]},
            timeout=10,
        )
        if resp.status_code == 200 and resp.text.strip():
            return True
    return False  # todas 404 — sem ônibus no momento


def restart_vehicles(state):
    """Reinicia o container de veículos. Respeita cooldown para não entrar em loop."""
    last_restart = state.get("last_restart", 0)
    if time.time() - last_restart < RESTART_COOLDOWN:
        log.info("Restart em cooldown — último foi há %.0f min.", (time.time() - last_restart) / 60)
        return False
    try:
        client = docker.from_env()
        container = client.containers.get(VEHICLES_CONTAINER)
        container.restart()
        state["last_restart"] = time.time()
        log.info("Container %s reiniciado com sucesso.", VEHICLES_CONTAINER)
        return True
    except Exception as exc:
        log.error("Falha ao reiniciar container: %s", exc)
        send(f"⚠️ Tentei reiniciar <code>{VEHICLES_CONTAINER}</code> mas falhou: {exc}")
        return False


def check(state):
    now = now_brt()
    ts  = time.time()

    # --- 1. vehicles.jsonl do dia existe? ---
    vpath = vehicles_path(now)
    if not vpath.exists():
        if can_alert(state, "missing"):
            send(f"⚠️ <b>vehicles</b>: arquivo do dia {now:%d/%m} não existe\n<code>{vpath}</code>")
            mark_alerted(state, "missing")
        return

    resolve(state, "missing", f"vehicles do dia {now:%d/%m} criado.")

    # --- 2. vehicles está crescendo? ---
    size = vpath.stat().st_size
    last_size  = state.get("last_size", 0)
    last_check = state.get("last_check", 0)

    if last_check > 0 and ts - last_check >= CHECK_INTERVAL * 0.9:
        if size <= last_size:
            if can_alert(state, "frozen"):
                # Antes de alertar: verifica se é simplesmente horário sem ônibus
                if not targets_fresh():
                    # discovery está parado — esse alerta é do check 3, não aqui
                    pass
                else:
                    try:
                        has_buses = api_has_active_vehicles()
                    except Exception as exc:
                        send(f"🚨 <b>API Mobilibus fora do ar</b>: {exc}")
                        mark_alerted(state, "frozen")
                        has_buses = None

                    if has_buses is True:
                        # API tem ônibus mas o pipeline não está escrevendo — tenta restart
                        mins = CHECK_INTERVAL // 60
                        restarted = restart_vehicles(state)
                        msg = (
                            f"🚨 <b>vehicles parado</b>: API tem ônibus ativos mas nada foi gravado há ~{mins} min\n"
                            f"Tamanho atual: {size:,} bytes"
                        )
                        msg += "\n🔄 Restart automático executado." if restarted else "\n⏳ Restart em cooldown — verifique manualmente."
                        send(msg)
                        mark_alerted(state, "frozen")
                    elif has_buses is False:
                        log.info("Sem ônibus ativos no momento — silenciando alerta de frozen.")
        else:
            resolve(state, "frozen", f"vehicles voltou a crescer ({size:,} bytes).")

    state["last_size"]  = size
    state["last_check"] = ts

    # --- 3. targets.json foi atualizado recentemente? ---
    if TARGETS_PATH.exists():
        age = ts - TARGETS_PATH.stat().st_mtime
        if age > 7200:
            if can_alert(state, "targets"):
                send(f"⚠️ <b>discovery parado</b>: targets.json não atualizado há {age/3600:.1f}h")
                mark_alerted(state, "targets")
        else:
            resolve(state, "targets", "discovery voltou a atualizar targets.json.")


def run():
    state = load_state()
    send("🟢 <b>Monitor de coleta iniciado.</b>")
    log.info("Monitor iniciado. Intervalo: %ds", CHECK_INTERVAL)

    while True:
        try:
            state = load_state()
            check(state)
            save_state(state)
        except Exception as exc:
            log.error("Erro no monitor: %s", exc)
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    run()
