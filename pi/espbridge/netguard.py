"""Garde-fous Wi-Fi du Pi Zero 2 W (blocages apres quelques jours sans ecoute).

Constat : le Pi se figeait apres des jours sans utilisation, jamais quand la radio
sert tous les jours ; le noyau a deja signale une erreur de la puce Wi-Fi
(brcmfmac / mmc1). Cause habituelle : l'economie d'energie du Wi-Fi.

  * economie d'energie du Wi-Fi coupee, et verifiee toutes les minutes
    (le pilote ou NetworkManager peut la remettre) ;
  * reseau local surveille (passerelle de la box, ping) : sans reponse pendant
    LOST_S, le Wi-Fi est relance ; toujours rien LOST_S plus tard, le Pi redemarre
    (au plus une fois toutes les REBOOT_MIN_S, pour ne pas boucler si la box est eteinte).
Chaque action est notee dans le journal et dans health.log.
"""
import logging
import re
import subprocess
import threading
import time

log = logging.getLogger("espbridge")

IFACE = "wlan0"
CHECK_S = 60
LOST_S = 300                  # 5 min sans passerelle : relance du Wi-Fi, puis redemarrage
REBOOT_MIN_S = 2 * 3600       # au plus un redemarrage toutes les 2 h
STAMP = "/var/lib/espbridge/netguard_reboot"

_st = {"lost_since": None, "relaunched": False}


def _run(cmd, timeout=10):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (subprocess.SubprocessError, FileNotFoundError):
        return None


def note(msg):
    log.warning("netguard : %s", msg)
    try:
        import mpdfix
        mpdfix.health_file("netguard : " + msg, [])
    except Exception:
        pass


def power_save_off():
    r = _run(["iw", "dev", IFACE, "get", "power_save"])
    if r and "on" in r.stdout.lower():
        _run(["iw", "dev", IFACE, "set", "power_save", "off"])
        note("economie d'energie du Wi-Fi coupee")


def _gateway():
    r = _run(["ip", "route", "show", "default"])
    m = re.search(r"default via (\S+)", r.stdout if r else "")
    return m.group(1) if m else None


def _lan_ok():
    gw = _gateway()
    if not gw:
        return False
    r = _run(["ping", "-c", "2", "-W", "3", gw], timeout=10)
    return bool(r) and r.returncode == 0


def _last_reboot():
    try:
        with open(STAMP) as f:
            return float(f.read().strip())
    except (OSError, ValueError):
        return 0.0


def check():
    power_save_off()
    now = time.monotonic()
    if _lan_ok():
        if _st["lost_since"] is not None:
            note("reseau local revenu")
        _st.update(lost_since=None, relaunched=False)
        return
    if _st["lost_since"] is None:
        _st["lost_since"] = now
        log.info("netguard : passerelle injoignable")
        return
    lost = now - _st["lost_since"]
    if lost >= LOST_S and not _st["relaunched"]:
        note("reseau local perdu depuis %d min : relance du Wi-Fi" % (lost // 60))
        _run(["ip", "link", "set", IFACE, "down"])
        time.sleep(3)
        _run(["ip", "link", "set", IFACE, "up"])
        _st.update(relaunched=True, lost_since=now)
    elif lost >= LOST_S and _st["relaunched"]:
        if time.time() - _last_reboot() < REBOOT_MIN_S:
            return
        note("reseau toujours perdu apres relance du Wi-Fi : redemarrage du Pi")
        try:
            with open(STAMP, "w") as f:
                f.write(str(time.time()))
        except OSError:
            pass
        _run(["systemctl", "reboot"], timeout=30)


def _loop():
    time.sleep(90)                       # laisser le Wi-Fi monter au demarrage
    while True:
        try:
            check()
        except Exception:
            log.exception("netguard")
        time.sleep(CHECK_S)


def start():
    power_save_off()
    threading.Thread(target=_loop, daemon=True).start()
