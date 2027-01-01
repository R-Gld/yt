FROM python:3.13-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 app \
 && install -d -o app -g app /srv/yt /opt/venv /data \
 && install -d -o app -g app -m 700 /config

USER app
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv/yt

COPY requirements.txt .
# Le venv appartient à app : entrypoint.sh peut y mettre yt-dlp à jour.
RUN python -m venv /opt/venv \
 && pip install -r requirements.txt "yt-dlp[default,deno,curl-cffi]"

COPY entrypoint.sh .
COPY app ./app

VOLUME ["/data", "/config"]
EXPOSE 8000
ENTRYPOINT ["sh", "/srv/yt/entrypoint.sh"]
