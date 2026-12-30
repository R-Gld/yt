#!/bin/sh
# Met yt-dlp à jour, puis lance l'app. Un échec n'empêche jamais le démarrage.
PKG="yt-dlp[default,deno,curl-cffi]"
WHEELS=$(mktemp -d)

# Téléchargement d'abord, installation hors ligne ensuite : si le délai expire,
# la version en place reste intacte.
if timeout 60 pip download -q -d "$WHEELS" "$PKG" \
   && pip install -q -U --no-index --find-links "$WHEELS" "$PKG"; then
    echo "yt-dlp à jour : $(yt-dlp --version)"
else
    echo "Mise à jour de yt-dlp impossible, version conservée : $(yt-dlp --version)"
fi
rm -rf "$WHEELS"

# Un seul worker : l'état des tâches est en mémoire.
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 \
    --no-access-log --timeout-graceful-shutdown 3
