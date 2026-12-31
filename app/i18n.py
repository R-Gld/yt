"""Anglais et français. Les textes sont écrits en français dans le code et traduits à l'affichage."""

import re

LANGUAGES = ("fr", "en")
# Texte à traduire dans la page : [[Texte]]. Un guillemet signale un tableau JavaScript.
MARKER = re.compile(r'\[\[([^"\]][^\]]*)\]\]')

EN = {
    # Page
    "Téléchargeur vidéo": "Video downloader",
    "Lien de la vidéo (ou plusieurs)": "Video link (or several)",
    "YouTube, TikTok, Instagram et {n} autres sites": "YouTube, TikTok, Instagram and {n} other sites",
    "Autre": "Other",
    "Autre format": "Other format",
    "Vidéo": "Video",
    "Qualité": "Quality",
    "Peut aller jusqu'à la 4K, parfois illisible sur de vieux appareils.":
        "Can go up to 4K, which some older devices cannot play.",
    "Couper un extrait": "Cut a clip",
    "Début": "Start",
    "Fin": "End",
    "Par exemple 45, 1:30 ou 1:02:30. Laisse la fin vide pour aller jusqu'au bout.":
        "For example 45, 1:30 or 1:02:30. Leave the end empty to go all the way.",
    "Télécharger": "Download",
    "Téléchargements": "Downloads",
    "En attente…": "Waiting…",
    "En attente, position {n}": "Waiting, position {n}",
    "Téléchargement…": "Downloading…",
    "Conversion…": "Converting…",
    "Terminé, expire dans {n} min": "Done, expires in {n} min",
    "Échec": "Failed",
    "Progression": "Progress",
    "Annuler": "Cancel",
    "Annulation…": "Cancelling…",
    "Retirer": "Remove",
    "Téléchargement annulé": "Download cancelled",
    "Ce format demande une conversion : {limit} maximum.": "This format needs a conversion: {limit} maximum.",
    "Sans titre": "Untitled",
    "direct ou à venir, non pris en charge": "live or upcoming, not supported",
    "son seulement : choisis un format audio": "sound only: choose an audio format",
    "{limit} maximum : coupe un extrait": "{limit} maximum: cut a clip",
    "environ {size}": "about {size}",
    "{n} liens, mêmes réglages pour tous": "{n} links, same settings for all",
    "Recherche de la vidéo…": "Looking for the video…",
    "Colle au moins un lien.": "Paste at least one link.",
    "Écris le temps comme 45, 1:30 ou 1:02:30.": "Write times like 45, 1:30 or 1:02:30.",
    "Connexion perdue, nouvelle tentative…": "Connection lost, retrying…",
    "Le serveur ne répond pas. Réessaie plus tard.": "The server is not responding. Try again later.",
    # Formats
    "sans réencodage": "no re-encoding",
    "format du web": "web format",
    "Apple, montage": "Apple, editing",
    "vieux lecteurs": "old players",
    "flux TV": "TV stream",
    "vieux téléphones": "old phones",
    "Theora, libre": "Theora, open format",
    "animé, sans son, 30 s max": "animated, no sound, 30 s max",
    "son d'origine de YouTube": "original YouTube sound",
    "sans perte": "lossless",
    "sans perte, Apple": "lossless, Apple",
    "non compressé": "uncompressed",
    "brut": "raw",
    "home cinéma": "home theater",
    "sonnerie iPhone, 30 s max": "iPhone ringtone, 30 s max",
    # Erreurs
    "Page introuvable.": "Page not found.",
    "Méthode non autorisée.": "Method not allowed.",
    "Erreur interne du serveur.": "Internal server error.",
    "Cette tâche n'existe plus ou a expiré.": "This download no longer exists or has expired.",
    "Le corps doit être au format JSON.": "The body must be JSON.",
    "Requête invalide.": "Invalid request.",
    "Ce lien n'est pas valide ou vient d'un site non pris en charge.":
        "This link is not valid, or its site is not supported.",
    "Trop d'aperçus en cours.": "Too many previews in progress.",
    "Format ou qualité invalide.": "Invalid format or quality.",
    "Tu as déjà 10 téléchargements en cours ou en attente.":
        "You already have 10 downloads running or waiting.",
    "La file d'attente est pleine. Réessaie dans quelques minutes.":
        "The queue is full. Try again in a few minutes.",
    "Le fichier n'est pas disponible.": "The file is not available.",
    "Le téléchargement a échoué.": "The download failed.",
    "Les directs et les vidéos à venir ne sont pas pris en charge.":
        "Live and upcoming videos are not supported.",
    "Le début de l'extrait dépasse la fin de la vidéo.": "The clip starts after the end of the video.",
    "Cette vidéo n'a pas de son.": "This video has no sound.",
    "Ce lien ne contient pas de vidéo. Choisis un format audio.":
        "This link has no video. Choose an audio format.",
    "Aucune vidéo trouvée à ce lien.": "No video found at this link.",
    "Espace disque insuffisant sur le serveur. Réessaie plus tard.":
        "Not enough disk space on the server. Try again later.",
    "Cette vidéo est soumise à une limite d'âge.": "This video is age-restricted.",
    "Le site bloque temporairement le serveur. Réessaie plus tard.":
        "The site is temporarily blocking the server. Try again later.",
    "Cette vidéo est privée, supprimée ou indisponible.": "This video is private, deleted or unavailable.",
    "Ce site exige d'être connecté pour voir cette vidéo.": "This site requires signing in to see this video.",
    "Cette vidéo est protégée contre la copie.": "This video is copy-protected.",
    "Ce lien ne propose pas ce format. S'il ne contient que du son, choisis un format audio.":
        "This link does not offer this format. If it only has sound, choose an audio format.",
    "Extrait invalide.": "Invalid clip.",
    "La fin de l'extrait doit être après le début.": "The clip must end after it starts.",
    "Fichier trop volumineux pour le serveur.": "The file is too big for the server.",
    "Délai dépassé : le traitement a pris plus d'une heure.": "Timed out: processing took more than an hour.",
    "Le site met trop de temps à répondre.": "The site is taking too long to respond.",
    "La durée maximale est de 3 heures dans ce format. Coupe un extrait plus court.":
        "The maximum length is 3 hours in this format. Cut a shorter clip.",
    "La durée maximale est de 10 minutes dans ce format. Coupe un extrait plus court.":
        "The maximum length is 10 minutes in this format. Cut a shorter clip.",
    "La durée maximale est de 30 secondes dans ce format. Coupe un extrait plus court.":
        "The maximum length is 30 seconds in this format. Cut a shorter clip.",
}


def translate(text: str | None, lang: str) -> str | None:
    return EN.get(text, text) if lang == "en" and text else text


def choose(cookie: str | None, accept_language: str) -> str:
    """Choix explicite, sinon première langue connue du navigateur, sinon anglais."""
    if cookie in LANGUAGES:
        return cookie
    for part in accept_language.lower().split(","):
        code = part.split(";")[0].strip()[:2]
        if code in LANGUAGES:
            return code
    return "en"
