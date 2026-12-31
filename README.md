# yt

[![CI](https://github.com/R-Gld/yt/actions/workflows/ci.yml/badge.svg)](https://github.com/R-Gld/yt/actions/workflows/ci.yml)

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
- **Chat notifications** (optional): a kChat or Mattermost message for each finished download, with the title, size, original link and a link to the file, which works for 30 minutes. No visitor information is included.
- **Fair queue**: 3 downloads at a time overall and 1 per visitor, plus 2 waiting. A visitor is an IPv4 address or an IPv6 /64 network, read from the `X-Real-IP` header set by Apache.
- **Android sharing**: open the site in Chrome, then ⋮ menu > "Add to Home screen" > "Install". "Téléchargeur" then appears in the Share menu.
- **iPhone sharing**: in the Shortcuts app, create a shortcut and turn on "Show in Share Sheet" (URL type). Add a "URL Encode" action on the shortcut input, then "Open URLs" with `https://yt.example.com/?url=` followed by the encoded text.

## Installation

Replace `yt.example.com` with your own domain, here and in `deploy/yt.example.com.conf`.

1. **DNS**: create `yt.example.com` with A and AAAA records pointing to the server.

2. **Container**:

   ```sh
   git clone https://github.com/R-Gld/yt.git /opt/yt
   cd /opt/yt
   docker compose pull
   docker compose up -d
   ```

   This uses the prebuilt image, `ghcr.io/r-gld/yt` (amd64). To build from source instead: `docker compose up -d --build`.

   | Tag | Content |
   |---|---|
   | `latest`, `1.2.3`, `1.2` | Releases (git tags `v*`) |
   | `main` | Last commit of `main` that passed the tests |
   | `sha-<commit>` | A given commit |

   Set `IMAGE_TAG` in `.env` or the shell to pin a version, e.g. `IMAGE_TAG=1.1.0`.

   For chat notifications, create a `.env` file next to `compose.yml`, then run `chmod 600 .env`:

   ```sh
   KCHAT_WEBHOOK_URL=https://chat.example.com/hooks/...
   PUBLIC_URL=https://yt.example.com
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
- **Update to the latest release**: `git pull && docker compose pull && docker compose up -d`
- **Logs**: `docker compose logs -f`
- **Limits**: durations are at the top of `app/formats.py` (3 hours by default). The rest is at the top of `app/jobs.py`: 50 GB per job, 30 GB always kept free, 20 jobs waiting, files kept for 30 minutes.
- A restart drops running jobs and finished files that have not been downloaded yet.

## Tests

```sh
docker run --rm -v "$PWD:/w:ro" -w /w -e PYTHONDONTWRITEBYTECODE=1 python:3.13-slim \
  sh -c 'pip install -q pytest && pytest -q -p no:cacheprovider tests'
```

## Releasing

Push a `v*` tag. GitHub Actions runs the tests, checks that the image starts, publishes it, then creates the release.

If the `KCHAT_WEBHOOK_URL` repository secret is set (kChat or Mattermost incoming webhook), a message is sent for each release and each failed run on `main` or a tag.

```sh
git tag -a v1.2.3 -m v1.2.3 && git push origin v1.2.3
```

## License

[MIT](LICENSE)
