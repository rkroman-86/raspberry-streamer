#!/usr/bin/env python3
"""pi_sync.py - deploy the pi/ folder of this repo to the Raspberry Pi (moOde).

Needs the OpenSSH client (built into Windows 10/11) and an SSH key installed on
the Pi (no password prompt), plus passwordless sudo for the Pi user.

Usage (from the repo root):
  python tools/pi_sync.py push          # copy pi/espbridge/*.py + service, restart espbridge
  python tools/pi_sync.py pull          # Pi -> pi/ (espbridge/*.py + service)
  python tools/pi_sync.py restart       # restart the espbridge service
  python tools/pi_sync.py status        # systemctl status espbridge
  python tools/pi_sync.py log [-n 80]   # last lines of the espbridge journal
  python tools/pi_sync.py sh "cmd"      # run a shell command on the Pi

Pi address: --host, or env PI_HOST; otherwise asked to the ESP screen (env TASMOTA_HOST,
default 192.168.1.75), which gets it from the Pi; last resort 192.168.1.35.
User: --user, or env PI_USER, default moode (old installs: --user rk).
"""
import argparse
import glob
import json
import os
import re
import urllib.request
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO, "pi", "espbridge")
SERVICE = os.path.join(REPO, "pi", "systemd", "espbridge.service")
REMOTE_DIR = "/opt/espbridge"
REMOTE_SERVICE = "/etc/systemd/system/espbridge.service"
TMP = "/tmp/espbridge_upload"
# HostKeyAlias : la cle du Pi est retenue sous le nom "tasmoode", quelle que soit l'adresse
# donnee par la box ; accept-new : premiere connexion acceptee, cle CHANGEE toujours refusee
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            "-o", "HostKeyAlias=tasmoode", "-o", "StrictHostKeyChecking=accept-new"]


def run(args, check=True):
    r = subprocess.run(args)
    if check and r.returncode != 0:
        sys.exit("command failed (%d): %s" % (r.returncode, " ".join(args)))
    return r.returncode


def ssh(host, command, check=True):
    return run(["ssh"] + SSH_OPTS + [host, command], check)


def do_push(host):
    files = sorted(glob.glob(os.path.join(SRC_DIR, "*.py")))
    if not files:
        sys.exit("nothing to push in " + SRC_DIR)
    ssh(host, "rm -rf %s && mkdir -p %s" % (TMP, TMP))
    run(["scp"] + SSH_OPTS + files + [SERVICE, "%s:%s/" % (host, TMP)])
    names = " ".join(os.path.basename(f) for f in files)
    script = " && ".join([
        "cd %s" % TMP,
        "sed -i 's/\\r$//' *.py espbridge.service",          # CRLF safety
        "for f in %s; do python3 -m py_compile $f || exit 1; done" % names,
        "sudo install -m 644 %s %s/" % (names, REMOTE_DIR),
        "(cmp -s espbridge.service %s || (sudo install -m 644 espbridge.service %s && sudo systemctl daemon-reload && echo service file updated))"
        % (REMOTE_SERVICE, REMOTE_SERVICE),
        "sudo rm -rf %s/__pycache__" % REMOTE_DIR,
        "sudo systemctl restart espbridge",
        "sleep 2",
        "systemctl is-active espbridge",
    ])
    ssh(host, script)
    print("pushed: " + names)


def do_pull(host):
    os.makedirs(SRC_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(SERVICE), exist_ok=True)
    run(["scp"] + SSH_OPTS + ["%s:%s/*.py" % (host, REMOTE_DIR), SRC_DIR + os.sep])
    run(["scp"] + SSH_OPTS + ["%s:%s" % (host, REMOTE_SERVICE), SERVICE])
    print("pulled into pi/")


HEALTH_REPORT = r"""
import re, glob, datetime as dt
lines = []
for f in sorted(glob.glob('/var/lib/espbridge/health.log*'), reverse=True):   # .1 (ancien) puis actuel
    try:
        lines += open(f, encoding='utf-8', errors='replace').read().splitlines()
    except OSError:
        pass
pat = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d) dispo (\d+)M, swap (\d+)M utilise, charge ([\d.]+), pont (\d+)M (\d+) threads \| (.*)$')
rows, kern, boots = [], [], []
for l in lines:
    if ' netguard : ' in l:
        boots.append(l)
        continue
    if ' demarrage du Pi ' in l or ' redemarrage du pont ' in l:
        boots.append(l)
        continue
    m = pat.match(l)
    if m:
        t = dt.datetime.strptime(m.group(1), '%Y-%m-%d %H:%M')
        if rows and t < rows[-1][0] - dt.timedelta(days=1):    # horloge pas encore a l'heure
            if not boots or not boots[-1].startswith('  apres ' + str(rows[-1][0])):
                boots.append('  apres %s : redemarrage (heure pas encore synchronisee)' % rows[-1][0])
            continue
        rows.append((t, int(m.group(2)), int(m.group(3)), float(m.group(4)), int(m.group(5)), int(m.group(6)), m.group(7)))
    elif l.startswith('    noyau:'):
        kern.append((rows[-1][0] if rows else None, l.strip()))
if not rows:
    print('health.log vide ou absent'); raise SystemExit
print('Periode : %s -> %s, %d mesures' % (rows[0][0], rows[-1][0], len(rows)))
print('\n== Interruptions (plus de 12 min sans mesure : blocage, coupure ou redemarrage)')
n = 0
for a, b in zip(rows, rows[1:]):
    gap = (b[0] - a[0]).total_seconds() / 60
    if gap > 12:
        n += 1
        print('  %s -> %s  (%d min)' % (a[0], b[0], gap))
        print('     avant : dispo %dM, swap %dM, charge %.2f, pont %dM | %s' % (a[1], a[2], a[3], a[4], a[6][:90]))
if not n:
    print('  aucune')
print('\n== Demarrages et actions reseau (netguard) notes')
for b in boots[-25:]:
    print('  ' + b)
if not boots:
    print('  aucun (note a partir de cette version)')
print('\n== Par jour : memoire dispo min, swap max, charge max, pont max')
days = {}
for r in rows:
    d = days.setdefault(r[0].date(), [10**9, 0, 0.0, 0])
    d[0] = min(d[0], r[1]); d[1] = max(d[1], r[2]); d[2] = max(d[2], r[3]); d[3] = max(d[3], r[4])
for d, v in sorted(days.items()):
    print('  %s  dispo min %4dM  swap max %4dM  charge max %5.2f  pont max %3dM' % (d, v[0], v[1], v[2], v[3]))
alim = [l for l in lines if 'ALIM :' in l]
print('\n== Alimentation (sous-tension relevee)')
if alim:
    print('  %d mesures avec sous-tension, premiere : %s' % (len(alim), alim[0][:16]))
    for l in alim[-5:]:
        print('  ' + l[:16] + ' ' + l[l.index('ALIM :'):])
else:
    print('  aucune')
print('\n== Dernieres mesures')
for r in rows[-4:]:
    print('  %s dispo %dM swap %dM charge %.2f pont %dM | %s' % (r[0], r[1], r[2], r[3], r[4], r[6][:90]))
print('\n== Erreurs du noyau (10 dernieres)')
for t, k in kern[-10:]:
    print('  %s %s' % (t, k[:150]))
if not kern:
    print('  aucune')
"""


PI_USER = os.environ.get("PI_USER", "moode")


def esp_says_pi_host():
    """Adresse du Pi connue de l'ESP (champ ip du STATUS, sinon URL des pochettes)."""
    esp = os.environ.get("TASMOTA_HOST", "192.168.1.75")
    try:
        with urllib.request.urlopen("http://%s/ui/api?a=state" % esp, timeout=4) as r:
            st = (json.load(r) or {}).get("st") or {}
    except Exception:
        return None
    if st.get("ip"):
        return st["ip"]
    for u in (st.get("thumb"), st.get("cover")):
        m = re.match(r"^https?://([^/:]+)", u or "")
        if m:
            return m.group(1)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default=os.environ.get("PI_HOST"))
    ap.add_argument("--user", default=PI_USER, help="Pi user (default moode)")
    sub = ap.add_subparsers(dest="action", required=True)
    sub.add_parser("push")
    sub.add_parser("pull")
    sub.add_parser("restart")
    sub.add_parser("status")
    lg = sub.add_parser("log")
    lg.add_argument("-n", type=int, default=80)
    sub.add_parser("health")             # analyse de health.log : interruptions, memoire par jour
    sub.add_parser("lastboot")           # ce qui a precede le dernier redemarrage (blocage)
    sub.add_parser("adduser")            # cree l'utilisateur moode (pi/setup_user.sh)
    sub.add_parser("rmold")              # renomme l'utilisateur Imager (n 1000) en moode, redemarre
    sub.add_parser("guard")              # journal conserve + chien de garde (pi/setup_guard.sh)
    sh = sub.add_parser("sh")
    sh.add_argument("command")
    a = ap.parse_args()
    if not a.host:
        ip = esp_says_pi_host()
        a.host = "%s@%s" % (a.user, ip or "192.168.1.35")
        print("Pi: %s (%s)" % (a.host, "from the ESP" if ip else "default"))
    elif "@" not in a.host:
        a.host = "%s@%s" % (a.user, a.host)

    if a.action == "push":
        do_push(a.host)
    elif a.action == "pull":
        do_pull(a.host)
    elif a.action == "restart":
        ssh(a.host, "sudo systemctl restart espbridge && sleep 2 && systemctl is-active espbridge")
    elif a.action == "status":
        ssh(a.host, "systemctl status espbridge --no-pager -l", check=False)
    elif a.action == "log":
        ssh(a.host, "sudo journalctl -u espbridge -n %d --no-pager -o short-iso" % a.n, check=False)
    elif a.action == "health":
        ssh(a.host, "uptime; python3 - <<'EOF'\n" + HEALTH_REPORT + "\nEOF", check=False)
    elif a.action == "lastboot":
        ssh(a.host, "echo '==== sante (carte SD)'; tail -n 60 /var/lib/espbridge/health.log 2>/dev/null; "
                    "echo '==== montage /var/log'; findmnt -n /var/log || echo 'sur la carte'; "
                    "journalctl --list-boots --no-pager | tail -n 4; echo '==== sante'; "
                    "journalctl -b -1 -u espbridge --no-pager -o short-iso | grep sante | tail -n 40; "
                    "echo '==== avertissements'; journalctl -b -1 -p warning --no-pager -o short-iso | tail -n 30; "
                    "echo '==== noyau'; journalctl -b -1 -k --no-pager -o short-iso | "
                    "grep -i -E 'oom|killed|voltage|mmc|brcmf|hung|blocked' | tail -n 20; "
                    "echo '==== fin du journal'; journalctl -b -1 --no-pager -o short-iso | tail -n 25", check=False)
    elif a.action == "adduser":
        script = os.path.join(os.path.dirname(SRC_DIR), "setup_user.sh")
        run(["scp"] + SSH_OPTS + [script, "%s:/tmp/setup_user.sh" % a.host])
        ssh(a.host, "sed -i 's/\\r$//' /tmp/setup_user.sh && sudo sh /tmp/setup_user.sh", check=False)
    elif a.action == "rmold":
        script = os.path.join(os.path.dirname(SRC_DIR), "swap_user.sh")
        run(["scp"] + SSH_OPTS + [script, "%s:/tmp/swap_user.sh" % a.host])
        ssh(a.host, "sed -i 's/\\r$//' /tmp/swap_user.sh && sudo mkdir -p /var/lib/espbridge && "
                    "sudo systemd-run --unit=swap-user --collect /bin/sh /tmp/swap_user.sh && "
                    "echo 'Renommage lance : le Pi va redemarrer dans quelques secondes.'", check=False)
    elif a.action == "guard":
        script = os.path.join(os.path.dirname(SRC_DIR), "setup_guard.sh")
        run(["scp"] + SSH_OPTS + [script, "%s:/tmp/setup_guard.sh" % a.host])
        ssh(a.host, "sed -i 's/\\r$//' /tmp/setup_guard.sh && sudo sh /tmp/setup_guard.sh", check=False)
    elif a.action == "sh":
        sys.exit(ssh(a.host, a.command, check=False))


if __name__ == "__main__":
    main()
