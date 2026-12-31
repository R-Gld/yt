#!/bin/sh
# Installe la dernière image publiée, quand il n'y a ni téléchargement en cours ni fichier
# encore disponible.
#   update.sh           toutes les 10 minutes : ne fait rien s'il n'y a pas de nouvelle version
#   update.sh nightly   chaque nuit : redémarre aussi (yt-dlp à jour), puis teste les sites
# Ne fait pas de git pull : le code reçu ne s'exécute que dans le conteneur, jamais en root ici.
set -eu
cd "$(dirname "$0")/.."

exec 9>/run/lock/yt-update.lock
if [ "${1:-}" = nightly ]; then flock 9; else flock -n 9 || exit 0; fi

idle() {
    # Conteneur arrêté ou muet : rien à protéger.
    active=$(docker exec yt python -c "import json, urllib.request as r; print(json.load(r.urlopen('http://127.0.0.1:8000/healthz', timeout=5))['active'])" 2>/dev/null) || return 0
    [ "$active" = 0 ]
}

docker compose pull -q || echo "téléchargement de l'image impossible, version actuelle conservée"
current=$(docker inspect -f '{{.Image}}' yt 2>/dev/null || true)
latest=$(docker image inspect -f '{{.Id}}' "$(docker compose config --images)")

if [ "${1:-}" = nightly ]; then
    # Attend une heure au plus, puis redémarre quand même.
    tries=0
    until idle || [ $tries -ge 60 ]; do tries=$((tries + 1)); sleep 60; done
elif [ "$current" = "$latest" ] || ! idle; then
    exit 0
fi

if [ "$current" != "$latest" ]; then
    docker compose up -d --no-build --wait
    echo "nouvelle version installée"
    [ -z "$current" ] || docker image rm "$current" >/dev/null 2>&1 || true
else
    docker compose restart
    docker compose up -d --no-build --wait
fi

if [ "${1:-}" = nightly ]; then docker exec yt python -m app.check; fi
