#!/bin/sh
# Garde-fous du Pi contre les blocages complets (a lancer une fois, en root) :
#  - journal conserve entre deux demarrages (50 Mo max) : voir ce qui a precede un blocage
#  - chien de garde materiel : Pi fige plus de 15 s -> redemarrage automatique
#  - arret / redemarrage : un service qui ne s'arrete pas en 20 s est tue (vu : Pi coince a
#    l'extinction, reseau encore vivant mais SSH arrete)
#  - noyau : programme bloque plus de 2 min sur un pilote (carte SD, Wi-Fi), blocage du
#    processeur ou erreur grave -> panique puis redemarrage 10 s plus tard. C'est le cas
#    vu sur ce Pi : noyau vivant (echo sur le port serie), tout le reste fige.
#  - ramoops : les derniers messages du noyau sont gardes dans une zone de memoire qui
#    survit a un redemarrage par le chien de garde ; au demarrage suivant systemd-pstore
#    les copie dans /var/lib/systemd/pstore (carte SD). Actif apres le prochain redemarrage.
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
CFG=/boot/firmware/config.txt; [ -f $CFG ] || CFG=/boot/config.txt
# moOde remplace config.txt par celui d'origine si on ajoute des lignes a la fin (apres
# "# Do not alter this section") : on insere donc nos lignes juste apres dtparam=audio.
# Nettoie l'ancien ajout en fin de fichier (version precedente de ce script).
sed -i '/^# espbridge : messages du noyau/d' $CFG
for L in enable_uart=1 dtoverlay=ramoops; do
    if grep -q "^$L" $CFG; then
        echo "config.txt: $L deja present"
    elif grep -q '^dtparam=audio=' $CFG; then
        sed -i "/^dtparam=audio=/a $L" $CFG; echo "config.txt: $L ajoute (actif apres redemarrage)"
    else
        echo "config.txt: ligne dtparam=audio absente, $L NON ajoute"
    fi
done
echo ramoops > /etc/modules-load.d/espbridge-ramoops.conf
mkdir -p /etc/systemd/pstore.conf.d
printf '[PStore]\nStorage=external\nUnlink=yes\n' > /etc/systemd/pstore.conf.d/espbridge.conf
systemctl enable systemd-pstore.service 2>/dev/null || true
echo "pstore: $(ls /sys/fs/pstore 2>/dev/null | wc -l) fichier(s) en attente, archives : $(ls /var/lib/systemd/pstore 2>/dev/null | wc -l)"
