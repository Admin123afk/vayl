#!/bin/sh
# Prepara un Ubuntu nuevo y levanta Vayl. Ejecútalo desde la carpeta del proyecto.
set -eu
cd "$(dirname "$0")"

if ! command -v docker >/dev/null 2>&1; then
    echo "Instalando Docker…"
    curl -fsSL https://get.docker.com | sh
fi

if [ ! -f .env ]; then
    cp .env.example .env
    echo "Ya existe .env. Ábrelo, pon VAYL_SECRET y, si vas a usar HTTPS, DOMAIN."
    echo "Luego vuelve a ejecutar ./deploy.sh"
    exit 1
fi

docker compose up -d --build

domain=$(grep -E '^DOMAIN=' .env | head -n 1 | cut -d= -f2- | tr -d '"' | tr -d "'" | tr -d ' ')
if [ -n "$domain" ]; then
    echo "Levantando Caddy para ${domain}."
    docker compose --profile https up -d
    echo "Cuando el DNS apunte a esta máquina, https://${domain} pedirá el certificado."
    echo "El puerto 8000 sigue abierto para pruebas. Ciérralo en el firewall cuando HTTPS responda."
else
    echo "Vayl responde en el puerto 8000. Pon DOMAIN en .env para activar Caddy."
fi
