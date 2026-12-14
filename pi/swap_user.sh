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

TMP=""
if id -u "$NEW" >/dev/null 2>&1 && [ "$(id -u $NEW)" != "1000" ]; then
  TMP=moode_tmp
  usermod -l "$TMP" "$NEW" && groupmod -n "$TMP" "$NEW" 2>/dev/null
  echo "provisoire $NEW renomme $TMP"
fi

if usermod -l "$NEW" -d /home/$NEW -m "$OLD" && groupmod -n "$NEW" "$OLD"; then
  echo "$NEW:moode" | chpasswd
  for f in /etc/sudoers.d/*; do sed -i "s/^$OLD /$NEW /" "$f"; done
  visudo -c >/dev/null && echo "sudoers OK"
  [ -n "$TMP" ] && userdel -r "$TMP" && echo "$TMP supprime"
  echo "OK : $(id $NEW)"
  sync
  sleep 2
  systemctl reboot
else
  echo "ECHEC du renommage, retour en arriere"
  [ -n "$TMP" ] && usermod -l "$NEW" "$TMP" && groupmod -n "$NEW" "$TMP" 2>/dev/null
  exit 1
fi
