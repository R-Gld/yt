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
    "Terminé, expire dans {time}": "Done, expires in {time}",
    "Terminé, expire dans {time} (plus de place pour 24 h)": "Done, expires in {time} (no room left for 24 h)",
    "Retirer les sponsors": "Remove sponsors",
    "Passages signalés par les utilisateurs de SponsorBlock. La coupure peut être approximative.":
        "Segments reported by SponsorBlock users. Cuts may be slightly off.",
    "Modifier le titre et l'artiste": "Edit title and artist",
    "Titre": "Title",
    "Artiste": "Artist",
    "Le titre sert aussi de nom de fichier.": "The title is also used as the file name.",
    "Garder le fichier": "Keep the file for",
    "30 minutes": "30 minutes",
    "24 heures": "24 hours",
    "Choisir dans la playlist": "Choose from the playlist",
    "Titres à télécharger": "Titles to download",
    "Tout décocher": "Untick all",
    "Cocher les {n} premiers": "Tick the first {n}",
    "{n} cochés sur {total}, {max} maximum": "{n} of {total} ticked, {max} maximum",
    "Seuls les {n} premiers titres sont affichés.": "Only the first {n} titles are shown.",
    "Coche au moins un titre.": "Tick at least one title.",
    "{max} titres maximum à la fois.": "{max} titles maximum at a time.",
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
    # Connexion et compte
    "Connexion":
        "Sign in",
    "Mot de passe":
        "Password",
    "Se connecter":
        "Sign in",
    "Compte":
        "Account",
    "Retour":
        "Back",
    "Cookie d'un compte YouTube":
        "Cookie of a YouTube account",
    "Utilisé seulement quand YouTube bloque le serveur ou demande l'âge. Il n'est plus jamais affiché ensuite.":
        "Only used when YouTube blocks the server or asks for your age. It is never displayed again.",
    "Comment l'obtenir":
        "How to get it",
    "Utilise un compte secondaire : YouTube peut le suspendre.":
        "Use a secondary account: YouTube may suspend it.",
    "Ouvre une fenêtre privée et connecte-toi à youtube.com.":
        "Open a private window and sign in to youtube.com.",
    "Dans le même onglet, ouvre youtube.com/robots.txt.":
        "In the same tab, open youtube.com/robots.txt.",
    "Ouvre les outils de développement (F12), onglet Réseau, puis recharge la page.":
        "Open the developer tools (F12), Network tab, then reload the page.",
    "Clique sur robots.txt et copie la valeur de l'en-tête de requête Cookie.":
        "Click robots.txt and copy the value of the Cookie request header.",
    "Colle-la ici, puis ferme la fenêtre privée sans te déconnecter.":
        "Paste it here, then close the private window without signing out.",
    "Un fichier cookies.txt ou un export JSON marche aussi.":
        "A cookies.txt file or a JSON export also works.",
    "Tester et enregistrer":
        "Test and save",
    "Supprimer le cookie":
        "Delete the cookie",
    "Mot de passe actuel":
        "Current password",
    "Nouveau mot de passe":
        "New password",
    "8 caractères minimum. Les autres appareils seront déconnectés.":
        "8 characters minimum. Other devices will be signed out.",
    "Changer le mot de passe":
        "Change password",
    "Se déconnecter":
        "Sign out",
    "Déconnecter tous les appareils":
        "Sign out all devices",
    "Pas encore testé.":
        "Not tested yet.",
    "Accès direct, tout va bien.":
        "Direct access, all good.",
    "Accès direct bloqué, le cookie prend le relais.":
        "Direct access is blocked, the cookie takes over.",
    "YouTube bloque le serveur. Ajoute ou renouvelle le cookie.":
        "YouTube is blocking the server. Add or renew the cookie.",
    "Cookie enregistré, mis à jour le {date}.":
        "Cookie saved, updated on {date}.",
    "Aucun cookie enregistré.":
        "No cookie saved.",
    "Colle un cookie.":
        "Paste a cookie.",
    "Test en cours…":
        "Testing…",
    "Le cookie marche, il est enregistré.":
        "The cookie works and has been saved.",
    "Cookie supprimé.":
        "Cookie deleted.",
    "Mot de passe changé.":
        "Password changed.",
    "Connecte-toi d'abord.":
        "Sign in first.",
    "Trop d'essais. Réessaie dans 15 minutes.":
        "Too many attempts. Try again in 15 minutes.",
    "Mot de passe incorrect.":
        "Wrong password.",
    "Le mot de passe doit faire au moins 8 caractères.":
        "The password must be at least 8 characters long.",
    "Ce n'est pas le cookie d'un compte YouTube connecté (LOGIN_INFO manque).":
        "This is not the cookie of a signed-in YouTube account (LOGIN_INFO is missing).",
    "Ce cookie est expiré ou déconnecté. Exporte-le à nouveau depuis une fenêtre privée.":
        "This cookie is expired or signed out. Export it again from a private window.",
    "YouTube refuse ce cookie pour l'instant.":
        "YouTube is refusing this cookie for now.",
    "Bienvenue":
        "Welcome",
    "Crée le compte administrateur. Il pourra ensuite ajouter les autres.":
        "Create the administrator account. It can then add the others.",
    "Nom d'utilisateur":
        "Username",
    "8 caractères minimum.":
        "8 characters minimum.",
    "Code d'installation":
        "Setup code",
    "C'est la valeur de SETUP_CODE sur le serveur.":
        "This is the value of SETUP_CODE on the server.",
    "Créer le compte":
        "Create account",
    "Comptes":
        "Accounts",
    "Ajouter un compte":
        "Add an account",
    "Administrateur":
        "Administrator",
    "Utilisateur":
        "User",
    "toi":
        "you",
    "Copier":
        "Copy",
    "Copié":
        "Copied",
    "Il ne sera plus affiché. La personne pourra le changer dans sa page Compte.":
        "It will not be shown again. They can change it in their Account page.",
    "Mot de passe de {name} :":
        "Password for {name}:",
    "Retirer admin":
        "Remove admin",
    "Rendre admin":
        "Make admin",
    "Supprimer":
        "Delete",
    "Donner un nouveau mot de passe à {name} ? L'ancien ne marchera plus.":
        "Give {name} a new password? The old one will stop working.",
    "Supprimer le compte {name} ?":
        "Delete the account {name}?",
    "Connecté en tant que {name}.":
        "Signed in as {name}.",
    "Réservé aux administrateurs.":
        "Administrators only.",
    "Le nom doit faire 2 à 32 caractères : lettres sans accent, chiffres, point, tiret.":
        "The name must be 2 to 32 characters long: plain letters, digits, dot, hyphen.",
    "Code d'installation incorrect.":
        "Wrong setup code.",
    "Nom ou mot de passe incorrect.":
        "Wrong username or password.",
    "Ce nom est déjà pris.":
        "This name is already taken.",
    "Tu ne peux pas faire ça sur ton propre compte.":
        "You cannot do this to your own account.",
    "Ce compte n'existe pas.":
        "This account does not exist.",
    "YouTube bloque le serveur. Préviens un administrateur du site.":
        "YouTube is blocking the server. Tell a site administrator.",
    "YouTube bloque le serveur. Ajoute ou renouvelle le cookie dans la page Compte.":
        "YouTube is blocking the server. Add or renew the cookie in the Account page.",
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
    "Tu as déjà 30 téléchargements en cours ou en attente.":
        "You already have 30 downloads running or waiting.",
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
    "Titre ou artiste invalide.": "Invalid title or artist.",
    "C'est une playlist : colle ce lien seul, puis choisis les titres.":
        "This is a playlist: paste this link alone, then choose the titles.",
    "SponsorBlock ne répond pas. Décoche « Retirer les sponsors » et réessaie.":
        "SponsorBlock is not responding. Untick “Remove sponsors” and try again.",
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
