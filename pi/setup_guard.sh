#!/bin/sh
# Garde-fous du Pi contre les blocages complets (a lancer une fois, en root) :
#  - journal conserve entre deux demarrages (50 Mo max) : voir ce qui a precede un blocage
#  - chien de garde materiel : Pi fige plus de 15 s -> redemarrage automatique
#  - arret / redemarrage : un service qui ne s'arrete pas en 20 s est tue (vu : Pi coince a
#    l'extinction, reseau encore vivant mais SSH arrete)
#  - noyau : programme bloque plus de 2 min sur un pilote (carte SD, Wi-Fi), blocage du
#    processeur ou erreur grave -> panique puis redemarrage 10 s plus tard. C'est le cas
#    vu sur ce Pi : noyau vivant (echo sur le port serie), tout le reste fige.
set -e
mkdir -p /var/log/journal /etc/systemd/journald.conf.d /etc/systemd/system.conf.d
printf '[Journal]\nStorage=persistent\nSystemMaxUse=50M\n' > /etc/systemd/journald.conf.d/espbridge.conf
printf '[Manager]\nRuntimeWatchdogSec=15\nRebootWatchdogSec=2min\nDefaultTimeoutStopSec=20s\n' > /etc/systemd/system.conf.d/espbridge-watchdog.conf
cat > /etc/sysctl.d/99-espbridge.conf <<'EOF2'
# espbridge (pi/setup_guard.sh) : un Pi fige redemarre tout seul
kernel.hung_task_timeout_secs = 120
kernel.hung_task_panic = 1
kernel.softlockup_panic = 1
kernel.panic_on_oops = 1
kernel.panic = 10
EOF2
sysctl -q -p /etc/sysctl.d/99-espbridge.conf
echo "noyau: $(sysctl -n kernel.hung_task_panic kernel.hung_task_timeout_secs kernel.panic | tr '\n' ' ')"
systemctl restart systemd-journald
journalctl --flush
systemctl daemon-reexec
echo "journal: $(journalctl --header 2>/dev/null | grep -m1 'File path' || echo ok)"
echo "watchdog: $(systemctl show -p RuntimeWatchdogUSec) $(systemctl show -p DefaultTimeoutStopUSec)"
ls /dev/watchdog* 2>/dev/null || echo "pas de /dev/watchdog"
