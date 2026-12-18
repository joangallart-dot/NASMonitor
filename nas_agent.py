"""NAS Monitor v5.1 - agent per al QNAP TS-453 Pro de Joan.

Serveix el panell a / i les dades a /metrics, tot des del mateix port (9595).
Aixi no cal cap fitxer HTML separat ni endevinar el nom del NAS:
s'obre http://192.168.1.100:9595 i ja esta.

Nomes per a la xarxa de casa. No publicar-lo a internet (ni Funnel):
no te contrasenya, nomes mostra l'estat del NAS en lectura.
"""

import glob
import os
import platform
import time
from pathlib import Path

import psutil
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

VERSION = "5.1.0"
BASE_DIR = Path(__file__).resolve().parent
DASHBOARD = BASE_DIR / "dashboard.html"

app = FastAPI(title="NAS Monitor", version=VERSION)
# CORS obert nomes perque els panells antics (fitxer HTML local) encara
# puguin llegir /metrics. El panell nou va pel mateix origen i no el necessita.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

# Historial per interficie per calcular Mbps: iface -> (bytes_recv, bytes_sent)
_net_history = {}
_time_last = None

_EXCLUDE_PREFIXES = (
    "lo", "docker", "br-", "veth", "tun", "tap", "kube", "cni",
    "tailscale", "wg", "qvs", "virbr", "bond",
)
_PHYSICAL_PREFIXES = ("eth", "enp", "ens", "eno")  # sense bond: desmuntat per sempre


def _filtered_pernic():
    pernic = psutil.net_io_counters(pernic=True) or {}
    filtered = {
        name: stats
        for name, stats in pernic.items()
        if name.startswith(_PHYSICAL_PREFIXES)
        and not name.startswith(_EXCLUDE_PREFIXES)
    }
    if not filtered:  # fallback per a altres maquines: tot menys el virtual
        filtered = {
            name: stats
            for name, stats in pernic.items()
            if not name.startswith(_EXCLUDE_PREFIXES)
        }
    return filtered




def _disk_info(path):
    usage = psutil.disk_usage(path)
    return {
        "path": path,
        "percent": usage.percent,
        "used_gb": round(usage.used / 1024**3, 2),
        "free_gb": round(usage.free / 1024**3, 2),
        "total_gb": round(usage.total / 1024**3, 2),
    }


def _disks():
    """Capacitat real dels volums del NAS.

    El docker-compose munta /share en nomes lectura; sense aixo, el
    contenidor nomes veuria el seu propi disc (el fallo de la v4).
    Si hi ha volums QNAP (CACHEDEV*_DATA), son els unics que es mostren:
    /share tot sol es una particio petita del sistema i nomes fa nosa.
    """
    env_path = os.environ.get("NAS_DISK_PATH")
    if env_path:
        try:
            return [_disk_info(env_path)]
        except OSError:
            pass

    disks = []
    for path in sorted(glob.glob("/share/CACHEDEV*_DATA")):
        if os.path.isdir(path):
            try:
                disks.append(_disk_info(path))
            except OSError:
                continue
    if disks:
        return disks

    for path in ("/share", "/"):
        if os.path.isdir(path):
            try:
                return [_disk_info(path)]
            except OSError:
                continue
    return []


def _temperatures():
    temps = {}
    try:
        sensors = psutil.sensors_temperatures() or {}
    except (AttributeError, OSError):
        return temps
    for name, entries in sensors.items():
        for entry in entries:
            if entry.current:
                label = entry.label or name
                temps[label] = round(entry.current, 1)
    return temps


@app.get("/metrics")
def metrics():
    global _time_last
    now = time.time()

    cpu_per_core = psutil.cpu_percent(interval=0.25, percpu=True)
    cpu_total = (
        round(sum(cpu_per_core) / len(cpu_per_core), 1) if cpu_per_core else 0.0
    )

    ram = psutil.virtual_memory()
    ram_used_real = ram.total - ram.available

    disks = _disks()
    disk = disks[0] if disks else {"path": "/", "percent": 0, "used_gb": 0,
                                    "free_gb": 0, "total_gb": 0}

    pernic = _filtered_pernic()
    try:
        if_stats = psutil.net_if_stats()
    except OSError:
        if_stats = {}

    dt = max(now - _time_last, 0.1) if _time_last else 0.1
    interfaces = {}
    total_rx = total_tx = 0.0
    total_recv = total_sent = 0

    for iface, stats in sorted(pernic.items()):
        last = _net_history.get(iface)
        if last is None or _time_last is None:
            rx_mbps = tx_mbps = 0.0
        else:
            rx_mbps = max(stats.bytes_recv - last[0], 0) * 8 / dt / 1_000_000
            tx_mbps = max(stats.bytes_sent - last[1], 0) * 8 / dt / 1_000_000
        _net_history[iface] = (stats.bytes_recv, stats.bytes_sent)

        total_rx += rx_mbps
        total_tx += tx_mbps
        total_recv += stats.bytes_recv
        total_sent += stats.bytes_sent

        stat = if_stats.get(iface)
        interfaces[iface] = {
            "rx_mbps": round(rx_mbps, 2),
            "tx_mbps": round(tx_mbps, 2),
            "total_recv_gb": round(stats.bytes_recv / 1024**3, 2),
            "total_sent_gb": round(stats.bytes_sent / 1024**3, 2),
            "packets_recv": stats.packets_recv,
            "packets_sent": stats.packets_sent,
            "is_up": bool(stat.isup) if stat else None,
            "speed_mbps": stat.speed if stat else None,
        }

    _time_last = now

    try:
        load = [round(x, 2) for x in os.getloadavg()]
    except OSError:
        load = []

    return {
        "version": VERSION,
        "hostname": platform.node(),
        "cpu_percent": cpu_total,
        "cpu_per_core": [round(x, 1) for x in cpu_per_core],
        "load_avg": load,
        "ram_percent": ram.percent,
        "ram_used_gb": round(ram_used_real / 1024**3, 2),
        "ram_available_gb": round(ram.available / 1024**3, 2),
        "ram_total_gb": round(ram.total / 1024**3, 2),
        "disk_percent": disk["percent"],
        "disk_path": disk["path"],
        "disk_used_gb": disk["used_gb"],
        "disk_free_gb": disk["free_gb"],
        "disk_total_gb": disk["total_gb"],
        "disks": disks,
        "temperatures": _temperatures(),
        "net_rx_mbps": round(total_rx, 2),
        "net_tx_mbps": round(total_tx, 2),
        "net_total_recv_gb": round(total_recv / 1024**3, 2),
        "net_total_sent_gb": round(total_sent / 1024**3, 2),
        "net_interfaces": interfaces,
        "net_interfaces_list": sorted(pernic.keys()),
        "uptime_sec": int(time.time() - psutil.boot_time()),
    }


@app.get("/api/info")
def info():
    return {
        "status": f"NAS Monitor v{VERSION}",
        "endpoint": "/metrics",
        "port": os.environ.get("NAS_AGENT_PORT", "9595"),
        "note": "El panell es a / - nomes xarxa local, no publicar a internet",
    }


@app.get("/health")
def health():
    return {"ok": True, "version": VERSION}


@app.get("/")
def root():
    if DASHBOARD.exists():
        return FileResponse(DASHBOARD, media_type="text/html")
    return JSONResponse(info())


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("NAS_AGENT_PORT", "9595"))
    print(f"NAS Monitor v{VERSION} al port {port} - panell a / i dades a /metrics")
    uvicorn.run(app, host="0.0.0.0", port=port)
