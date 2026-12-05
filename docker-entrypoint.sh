#!/bin/sh
# Arranca como root solo para dejar escribibles las carpetas compartidas
# y sigue como el usuario vayl. Las cookies no van en la imagen.
set -eu
mkdir -p /tmp/vayl /opt/pyupdates
if [ "$(id -u)" = "0" ]; then
    chown vayl:vayl /tmp/vayl /opt/pyupdates 2>/dev/null || true
    exec setpriv --reuid=vayl --regid=vayl --init-groups -- "$@"
fi
exec "$@"
