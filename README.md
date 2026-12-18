# NAS Monitor

Panell per vigilar l'estat d'un servidor NAS des de qualsevol punt de casa:
CPU per nucli i temperatures, memòria RAM, capacitat dels discos i tràfic
en directe dels ports LAN, amb gràfiques que s'actualitzen cada 2 segons.

Pensat per a un QNAP TS-453, però funciona en qualsevol màquina amb Docker.

![Panell de NAS Monitor](captura.png)

## Com funciona

Un agent en Python (FastAPI + psutil) corre en Docker al mateix NAS i
serveix tant el panell (`/`) com les dades (`/metrics`), tot pel port 9595.
No cal cap fitxer HTML separat ni dependències d'internet: les gràfiques
es dibuixen al navegador sense llibreries externes.

- `GET /` — panell en català
- `GET /metrics` — dades en JSON (CPU, RAM, discos, ports LAN, temperatures)
- `GET /health` — estat i versió de l'agent

## Instal·lació

```bash
docker compose up -d --build
curl -s http://localhost:9595/health
```

Després obre `http://IP-DEL-NAS:9595` des de qualsevol ordinador de casa.

El `docker-compose.yml` fa servir xarxa de l'amfitrió (per veure els ports
LAN reals) i munta `/share` en només lectura (per veure la capacitat real
dels volums QNAP `CACHEDEV*_DATA`).

## Seguretat

És un programa de **només lectura per a la xarxa local** i no té
contrasenya. No l'exposis a internet. Per mirar-lo de fora de casa,
fes servir una xarxa privada com Tailscale.

## Versió

v5.1 — només ports físics ETH, sense bonds.
