# yt

A small self-hosted web page to download video or audio in 25 formats, powered by yt-dlp and ffmpeg.
It is meant to be public, with no password. The interface is in French.

## Supported sites

YouTube, SoundCloud, Dailymotion, Twitch, Kick, TikTok, X / Twitter, Instagram, Facebook, Bluesky, LinkedIn, Pinterest, VK, Mixcloud, Apple Podcasts, Streamable, Imgur, 9GAG, Coub, Loom, Medal, Odysee, Rutube, BiliBili, Niconico, TED, RTS / SRF / RSI, BBC.

Each one was tested in December 2026 from a datacenter server, with one or a few public videos. Left out because they failed: Reddit and Vimeo (login required), Bandcamp and Rumble (server blocked), Internet Archive (MP4 conversion fails), CNN (too slow).

The list is `SITES` in `app/ytdlp.py`. It is closed on purpose: accepting any link on a public site would let visitors make the server query its internal network.

## Features

- **Formats**: the catalogue is in `app/formats.py`, and the page is generated from it. MP4, MP3 and WAV have their own buttons, and the rest are under "Autre" (other). Each format defaults to its best quality. Formats that re-encode video are limited to 10 minutes and 1080p.
- **Cover art**: embedded in MP4, MKV, MP3, M4A, FLAC, Opus and OGG files, except in MKV, Opus and OGG clips.
- **Preview**: title, thumbnail, duration and estimated size of the link.
- **Clips**: tick "Couper un extrait" and set a start and an end. For MP4, only that part is downloaded and it is cut without re-encoding, so older players may show a few extra seconds at the start.
- **Fair queue**: 3 downloads at a time overall and 1 per visitor, plus 2 waiting. A visitor is an IPv4 address or an IPv6 /64 network, read from the `X-Real-IP` header set by Apache.
- **Android sharing**: open the site in Chrome, then ⋮ menu > "Add to Home screen" > "Install". "Téléchargeur" then appears in the Share menu.
- **iPhone sharing**: in the Shortcuts app, create a shortcut and turn on "Show in Share Sheet" (URL type). Add a "URL Encode" action on the shortcut input, then "Open URLs" with `https://yt.example.com/?url=` followed by the encoded text.

## Installation

Replace `yt.example.com` with your own domain, here and in `deploy/yt.example.com.conf`.

1. **DNS**: create `yt.example.com` with A and AAAA records pointing to the server.

2. **Container**:

   ```sh
   git clone git@github.com:R-Gld/yt.git /opt/yt
   cd /opt/yt
   docker compose up -d --build
   ```

3. **Certificate**, with the certbot validation method of your choice:

   ```sh
   sudo certbot certonly --deploy-hook "systemctl reload apache2" -d yt.example.com
   ```

4. **Apache**:

   ```sh
   sudo cp deploy/yt.example.com.conf /etc/apache2/sites-available/
   sudo a2ensite yt.example.com
   sudo apache2ctl configtest && sudo systemctl reload apache2
   ```

5. **Cron** (the installed file name must not contain a dot, or cron ignores it):

   ```sh
   sudo install -m 644 -o root -g root deploy/yt-restart.cron /etc/cron.d/yt-restart
   ```

6. **Check**:

   ```sh
   curl -s -o /dev/null -w '%{http_code}\n' https://yt.example.com/   # 200
   ```

## Operations

- **A site stopped working?** Restart first, which updates yt-dlp: `docker compose restart`. The cron job does this every night at 5:00.
- **Deploy a change**: `git pull && docker compose up -d --build`
- **Logs**: `docker compose logs -f`
- **Limits**: durations are at the top of `app/formats.py` (3 hours by default). The rest is at the top of `app/jobs.py`: 50 GB per job, 30 GB always kept free, 20 jobs waiting, files kept for 30 minutes.
- A restart drops running jobs and finished files that have not been downloaded yet.

## Tests

```sh
docker run --rm -v "$PWD:/w:ro" -w /w -e PYTHONDONTWRITEBYTECODE=1 python:3.13-slim \
  sh -c 'pip install -q pytest && pytest -q -p no:cacheprovider tests'
```

## License

[MIT](LICENSE)
