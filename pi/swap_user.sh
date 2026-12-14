#!/bin/sh
# Remplace l'ancien utilisateur (n 1000, cree par Imager, ex. "rk") par "moode" :
# moOde suit l'utilisateur n 1000 (getUserID), on le RENOMME donc en moode (meme numero,
# memes fichiers, meme cle SSH), et l'utilisateur moode provisoire (n 1001) est supprime.
# Lance en arriere-plan par pi_sync (rmold), seul, apres la deconnexion SSH ; puis redemarrage
# pour que moOde relise le nom. Journal : /var/lib/espbridge/swap_user.log
LOG=/var/lib/espbridge/swap_user.log
exec >>"$LOG" 2>&1
echo "=== $(date) ==="
OLD=$(getent passwd 1000 | cut -d: -f1)
NEW=moode
if [ -z "$OLD" ]; then echo "pas d'utilisateur 1000, rien a faire"; exit 1; fi
if [ "$OLD" = "$NEW" ]; then echo "l'utilisateur 1000 s'appelle deja $NEW"; exit 0; fi
echo "utilisateur 1000 : $OLD -> $NEW"

sleep 5
pkill -u "$OLD" ; pkill -u "$NEW" ; sleep 2
pkill -9 -u "$OLD" ; pkill -9 -u "$NEW" ; sleep 1

# 1. supprimer d'abord le moode provisoire (n 1001) et son dossier : sinon /home/moode est
#    occupe et le renommage ne peut pas deplacer le dossier de l'utilisateur 1000
if id -u "$NEW" >/dev/null 2>&1 && [ "$(id -u $NEW)" != "1000" ]; then
  userdel -r "$NEW" && echo "provisoire $NEW supprime"
fi
if [ -e /home/$NEW ]; then echo "/home/$NEW existe encore : arret, $OLD intact"; exit 1; fi

# 2. renommer l'utilisateur 1000 (en cas d'echec, $OLD reste utilisable avec sa cle SSH)
if usermod -l "$NEW" -d /home/$NEW -m "$OLD"; then
  groupmod -n "$NEW" "$OLD" 2>/dev/null
  echo "$NEW:moode" | chpasswd
  for f in /etc/sudoers.d/*; do sed -i "s/^$OLD /$NEW /" "$f"; done
  chmod 440 /etc/sudoers.d/* 2>/dev/null
  visudo -c >/dev/null && echo "sudoers OK"
  echo "OK : $(id $NEW)"
  sync
  sleep 2
  systemctl reboot
else
  echo "ECHEC du renommage : $OLD reste en place"
  exit 1
fi
