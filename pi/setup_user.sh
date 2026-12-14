#!/bin/sh
# Cree l'utilisateur "moode" (mot de passe "moode") a l'image de l'utilisateur actuel :
# memes groupes (sudo, audio, dialout...), sudo sans mot de passe, meme cle SSH.
# A lancer avec sudo depuis l'ancien utilisateur : py tools\pi_sync.py --user rk adduser
# L'ancien utilisateur n'est PAS supprime.
set -e
NEW=moode
PASS=moode
SRC=${SUDO_USER:-rk}

if ! id "$NEW" >/dev/null 2>&1; then
  useradd -m -s /bin/bash "$NEW"
  echo "utilisateur $NEW cree"
fi
GROUPS=$(id -nG "$SRC" | tr ' ' '\n' | grep -vx "$SRC" | paste -sd, -)
[ -n "$GROUPS" ] && usermod -aG "$GROUPS" "$NEW"
echo "$NEW:$PASS" | chpasswd

install -d -m 700 -o "$NEW" -g "$NEW" /home/$NEW/.ssh
if [ -f /home/$SRC/.ssh/authorized_keys ]; then
  install -m 600 -o "$NEW" -g "$NEW" /home/$SRC/.ssh/authorized_keys /home/$NEW/.ssh/authorized_keys
fi

echo "$NEW ALL=(ALL) NOPASSWD: ALL" > /etc/sudoers.d/010_$NEW-nopasswd
chmod 440 /etc/sudoers.d/010_$NEW-nopasswd
visudo -cf /etc/sudoers.d/010_$NEW-nopasswd >/dev/null

echo "groupes de $NEW : $(id -nG $NEW)"
echo "cle SSH : $(wc -l < /home/$NEW/.ssh/authorized_keys 2>/dev/null || echo 0) ligne(s)"
echo "sudo : $(sudo -u $NEW sudo -n true 2>/dev/null && echo sans mot de passe OK || echo ERREUR)"
