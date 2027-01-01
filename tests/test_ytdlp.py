import asyncio
import json
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from app import auth, check, formats, i18n, jobs, notify, youtube, ytdlp

ID = "jNQXAC9IVRw"
CANONICAL = f"https://www.youtube.com/watch?v={ID}"


@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/watch?v={ID}",
    f"http://youtube.com/watch?v={ID}",
    f"https://m.youtube.com/watch?v={ID}&t=10s",
    f"https://music.youtube.com/watch?v={ID}",
    f"https://www.youtube.com/watch?v={ID}&list=PL123&index=2",
    f"https://www.youtube.com/shorts/{ID}?feature=share",
    f"https://www.youtube.com/live/{ID}",
    f"https://youtu.be/{ID}?si=abc",
    f"  https://YouTube.com/watch?v={ID}\n",
])
def test_accepted(url):
    assert ytdlp.normalize_url(url) == CANONICAL


@pytest.mark.parametrize("url", [
    "", "bonjour", ID,
    f"https://youtube.com.evil.com/watch?v={ID}",
    "http://127.0.0.1", f"http://127.0.0.1/watch?v={ID}",
    f"https://youtube.com@evil.com/watch?v={ID}",
    f"https://user:pass@youtube.com/watch?v={ID}",
    f"https://youtube.com:8080/watch?v={ID}",
    f"ftp://youtube.com/watch?v={ID}",
    f"file:///watch?v={ID}",
    "https://www.youtube.com/watch?v=court",
    f"https://www.youtube.com/watch?v={ID}x",
    f"https://www.youtube.com/watch?v={ID}%0A",
    "https://youtu.be/--exec=touch",
    "https://www.youtube.com/playlist?list=PL123",
    "https://www.youtube.com/watch?list=PL123",
    "https://www.youtube.com/@chaine",
    "http://[youtube.com",
])
def test_rejected(url):
    assert ytdlp.normalize_url(url) is None


@pytest.mark.parametrize("url, expected", [
    ("http://soundcloud.com/a/b", "https://soundcloud.com/a/b"),
    ("https://www.tiktok.com/@a/video/1?x=1#frag", "https://www.tiktok.com/@a/video/1?x=1"),
    ("https://X.com/a/status/1", "https://x.com/a/status/1"),
])
def test_other_sites(url, expected):
    assert ytdlp.normalize_url(url) == expected


@pytest.mark.parametrize("url", [
    "https://eviltiktok.com/x", "https://tiktok.com.evil.com/x", "https://tiktok.com@evil.com/x",
    "https://evil.com/.tiktok.com", "https://evil.com?.tiktok.com", "https://evil.com#.tiktok.com",
    "https://user@www.tiktok.com/x", "https://127.0.0.1:80/.tiktok.com", "https://a:80@.tiktok.com/x",
    "https://www.tiktok.com:22/x", "https://example.com/video",
])
def test_other_sites_rejected(url):
    assert ytdlp.normalize_url(url) is None


@pytest.mark.parametrize("fmt, quality, ok", [
    ("mp4", "max", True), ("mp4", "1080", True), ("mp3", "192", True),
    ("m4a", None, True), ("wav", None, True),
    ("mp4", "192", False), ("mp3", None, False), ("flac", None, True), ("avi", "max", False), ("exe", None, False),
    (None, None, False), (["mp4"], "max", False), ("mp4", ["max"], False),
])
def test_choice(fmt, quality, ok):
    assert ytdlp.valid_choice(fmt, quality) is ok


def option(command, name):
    return command[command.index(name) + 1]


@pytest.mark.parametrize("fmt, quality, expected", [
    ("mp4", "max", {"-S": "res,fps,vcodec:h264,acodec:aac,proto", "-f": "bv+ba/b[vcodec!=?none]/bv"}),
    ("mp4", "1080", {"-S": "res:1080,fps,vcodec:h264,acodec:aac,proto", "--remux-video": "mp4"}),
    ("mp4", "720", {"-S": "res:720,fps,vcodec:h264,acodec:aac,proto"}),
    ("mp4", "480", {"-S": "res:480,fps,vcodec:h264,acodec:aac,proto"}),
    ("mp3", "320", {"--audio-format": "mp3", "--audio-quality": "320K"}),
    ("mp3", "192", {"--audio-format": "mp3", "--audio-quality": "192K"}),
    ("mp3", "128", {"--audio-format": "mp3", "--audio-quality": "128K"}),
    ("m4a", None, {"--audio-format": "m4a", "-f": "ba[ext=m4a]/ba/b"}),
    ("wav", None, {"--audio-format": "wav", "-f": "ba/b"}),
])
def test_command(fmt, quality, expected):
    command = ytdlp.build_command(CANONICAL, fmt, quality, "/data/x")
    assert command[0] == "yt-dlp"
    assert command[-2:] == ["--", CANONICAL]
    assert option(command, "-P") == "/data/x"
    assert option(command, "--use-extractors") == "default,-generic"
    assert "--no-playlist" in command and "--ignore-config" in command
    assert ("--embed-thumbnail" in command) is (fmt != "wav")
    for name, value in expected.items():
        assert option(command, name) == value


@pytest.mark.parametrize("output, word", [
    ("ERROR: [youtube] x: Sign in to confirm your age. This video may be...", "âge"),
    ("ERROR: [youtube] x: Sign in to confirm you're not a bot.", "bloque"),
    ("ERROR: [youtube] x: Sign in to confirm you’re not a bot.", "bloque"),
    ("ERROR: unable to download video data: HTTP Error 403: Forbidden", "bloque"),
    ("ERROR: HTTP Error 429: Too Many Requests", "bloque"),
    ("ERROR: [youtube] x: This video is unavailable", "indisponible"),
    ("ERROR: [youtube] x: Private video. Sign in if you've been granted access", "privée"),
    ("ERROR: [youtube] x: This live event will begin in 3 hours.", "directs"),
    ("ERROR: [youtube] x: Requested format is not available", "que du son"),
    ("ERROR: [Reddit] x: Account authentication is required. Use --cookies", "connecté"),
    ("ERROR: No suitable extractor found for URL https://x", "Aucune vidéo"),
    ("ERROR: [soundcloud] 1: This video is DRM protected", "protégée"),
    ("", "échoué"),
])
def test_errors(output, word):
    assert word in ytdlp.translate_error(output)


def test_rejection():
    assert "directs" in ytdlp.rejection_error({"live_status": "is_live", "duration": None}, "mp4")
    assert "3 heures" in ytdlp.rejection_error({"live_status": "not_live", "duration": 20000}, "mp4")


def test_range_command():
    def cut(start, end):
        command = ytdlp.build_command(CANONICAL, "mp4", "720", "/data/x", start, end)
        return option(command, "--download-sections"), option(command, "--break-match-filters")
    assert cut(63.5, 75)[0] == "*63.5-75"
    assert "duration>?63" in cut(63.5, 75)[1] and "duration<=" not in cut(63.5, 75)[1]
    assert cut(None, 30)[0] == "*0-30"
    assert cut(60, None)[0] == "*60-inf" and "duration<=?10860" in cut(60, None)[1]
    # Audio : téléchargé en entier, puis coupé en local.
    audio = ytdlp.build_command(CANONICAL, "mp3", "192", "/data/x", 60, 70)
    assert "--download-sections" not in audio and "duration>?60" in option(audio, "--break-match-filters")
    command = ytdlp.build_cut_command("/d/a.mp3", "/d/b.mp3", "mp3", 60, None)
    assert option(command, "-ss") == "60" and "-to" not in command
    assert option(ytdlp.build_cut_command("/d/a.mp3", "/d/b.mp3", "mp3", None, 5.5), "-to") == "5.5"


@pytest.mark.parametrize("start, end, ok", [
    (None, None, True), (0, 10, True), (5.5, None, True), (None, 10, True), (20000, 20060, True),
    (10, 10, False), (10, 5, False), (-1, 5, False), ("1", 5, False), (True, 5, False),
    (float("nan"), 5, False), (0, float("inf"), False), (0, 10801, False), (10**400, None, False),
])
def test_range(start, end, ok):
    assert (ytdlp.range_error("mp4", start, end) is None) is ok


def test_rejection_range():
    assert "début" in ytdlp.rejection_error({"duration": 19}, "mp4", 60)


def test_summary():
    def video(res, size, w=None):
        return {"vcodec": "h264", "acodec": "none", "height": res, "width": w or res * 2, "filesize": size}
    sound = {"vcodec": "none", "acodec": "aac", "ext": "m4a", "tbr": 80, "asr": 44100}
    data = ytdlp.summarize({"duration": 100, "thumbnail": "http://x", "formats": [
        sound, video(720, 5_000_000), video(1080, 9_000_000, 608), video(2160, 50_000_000)]})
    audio = 80 * 125 * 100
    assert data["sizes"]["mp4"]["max"] == {"size": 50_000_000 + audio, "resolution": 2160}
    assert data["sizes"]["mp4"]["1080"] == {"size": 9_000_000 + audio, "resolution": 608}
    assert data["sizes"]["mp4"]["480"]["resolution"] == 608  # rien sous 480 : le plus petit
    assert data["sizes"]["mp3"]["192"] == 2_400_000
    assert data["sizes"]["m4a"] == audio and data["sizes"]["wav"] == 17_640_000
    assert data["thumbnail"] is None and data["has_video"]


def test_summary_audio_only():
    data = ytdlp.summarize({"duration": 10, "formats": [{"vcodec": "none", "acodec": "mp3"}]})
    assert not data["has_video"] and data["sizes"]["mp4"] == {}


@pytest.mark.parametrize("fmt", formats.FORMATS)
@pytest.mark.parametrize("clip", [(None, None), (5, 12)])
def test_every_format_builds(fmt, clip):
    spec = formats.FORMATS[fmt]
    quality = spec.default
    assert ytdlp.valid_choice(fmt, quality) and ytdlp.range_error(fmt, *clip) is None
    command = ytdlp.build_command(CANONICAL, fmt, quality, "/data/x", *clip)
    assert command[-2:] == ["--", CANONICAL] and all(isinstance(part, str) for part in command)
    assert ("--no-embed-chapters" in command) is (clip != (None, None))
    if formats.needs_conversion(fmt, clip != (None, None)):
        convert = ytdlp.build_convert_command("/d/a", "/d/b", fmt, "h264", "aac", *clip)
        assert convert[-1] == "file:/d/b"


def test_conversion_limits():
    assert ytdlp.range_error("mp4", 0, 3000) is None
    assert "10 minutes" in ytdlp.range_error("avi", 0, 3000)
    assert "30 secondes" in ytdlp.range_error("gif", 0, 31)
    assert "duration<=?600" in option(ytdlp.build_command(CANONICAL, "avi", "720", "/d"), "--break-match-filters")
    assert "duration<=?10800" in option(ytdlp.build_command(CANONICAL, "mov", "720", "/d"), "--break-match-filters")


def test_copy_or_encode():
    def codec(fmt, video, *clip):
        return option(ytdlp.build_convert_command("a", "b", fmt, video, "aac", *clip), "-c:v")
    assert codec("mov", "h264") == "copy" and codec("mov", "vp9") == "libx264"
    assert codec("ts", "h264") == "copy" and codec("ts", "h264", 1, 5) == "libx264"
    assert codec("avi", "h264") == "mpeg4"


def test_probe_ignores_cover():
    cover = {"codec_type": "video", "codec_name": "mjpeg", "disposition": {"attached_pic": 1}}
    sound = {"codec_type": "audio", "codec_name": "opus"}
    assert ytdlp.read_probe({"streams": [cover, sound], "format": {"duration": "3.5"}}) == (None, "opus", 3.5)


def test_default_is_best_quality():
    for spec in formats.FORMATS.values():
        assert spec.default == (spec.qualities[0] if spec.qualities else None)


def test_notification():
    text = notify.message("Un titre", "MP4", "Max", 1_500_000_000, CANONICAL, "https://x/api/jobs/a/file", "30 min")
    assert "**Un titre** · MP4 Max · 1,5 Go" in text
    assert "(https://x/api/jobs/a/file) (expire dans 30 min)" in text
    assert text.endswith(f"[Lien d'origine]({CANONICAL})")


def test_notification_is_safe():
    title = "@all **x** [clic](https://evil.com)\n# titre `code`"
    text = notify.message(title, "MP3", "", 1, "https://tiktok.com/@all/a)b", None, "30 min")
    assert "@all" not in text and "](https://evil" not in text and "https://evil" not in text
    assert text.count("\n") == 1 and text.endswith("(https://tiktok.com/%40all/a%29b)")


APP = Path(ytdlp.__file__).parent


def test_every_text_is_translated():
    page = "".join(path.read_text() for path in APP.glob("*.html"))
    used = set(i18n.MARKER.findall(page)) | set(re.findall(r'\bt\("(.+?)"[,)]', page))
    assert len(used) > 30
    used |= {spec.note for spec in formats.FORMATS.values()} - {""}
    used |= {message for _, message in ytdlp.ERRORS}
    used |= {value for name, value in vars(ytdlp).items() if name.endswith("_ERROR")}
    used |= {ytdlp.too_long_error(limit) for spec in formats.FORMATS.values()
             for limit in (spec.limit, spec.clip_limit)}
    main = (APP / "main.py").read_text()
    used |= set(re.findall(r'verify\(request, "(.+?)"', main))
    used |= set(re.findall(r'HTTPException\(\d+, "(.+?)"\)', main))
    used |= set(re.findall(r'return "(.+?)"$', (APP / "youtube.py").read_text(), re.M)) - {"délai dépassé"}
    jobs = (APP / "jobs.py").read_text()
    used |= set(re.findall(r'stop_error = "(.+?)"', jobs)) | set(re.findall(r'PreviewFailed\("(.+?)"\)', jobs))
    same = {"Windows", "Flash", "MPEG-2, DVD", "AAC, Apple", "Vorbis", "radio"}
    assert not {text for text in used - same if text not in i18n.EN}


@pytest.mark.parametrize("cookie, accept, lang", [
    (None, "fr-CH,fr;q=0.9,en;q=0.8", "fr"), (None, "en-US,en;q=0.9,fr;q=0.8", "en"),
    (None, "de-CH,de;q=0.9,fr;q=0.7", "fr"), (None, "ja", "en"), (None, "", "en"),
    ("en", "fr", "en"), ("xx", "fr", "fr"),
])
def test_language(cookie, accept, lang):
    assert i18n.choose(cookie, accept) == lang


def test_kuma_url():
    base = "https://kuma.example/api/push/abc?status=up&msg=OK&ping="
    assert check.push_url(base, [], 7) == "https://kuma.example/api/push/abc?status=up&msg=OK%2C+7+sites"
    assert check.push_url(base, ["X"], 7).endswith("/abc?status=down&msg=KO+%3A+X")
    assert all(ytdlp.normalize_url(url) == url for url in check.LINKS.values())


@pytest.mark.parametrize("url, mixed, expected", [
    ("https://www.youtube.com/playlist?list=PL1234567890&si=x", False, "https://www.youtube.com/playlist?list=PL1234567890"),
    ("https://music.youtube.com/playlist?list=OLAK5uy_abc", False, "https://www.youtube.com/playlist?list=OLAK5uy_abc"),
    (f"https://www.youtube.com/watch?v={ID}&list=PL1234567890", False, None),
    (f"https://www.youtube.com/watch?v={ID}&list=PL1234567890", True, "https://www.youtube.com/playlist?list=PL1234567890"),
    (f"https://youtu.be/{ID}?list=PL1234567890", True, "https://www.youtube.com/playlist?list=PL1234567890"),
    ("https://soundcloud.com/a-b/sets/c_d?si=1", False, "https://soundcloud.com/a-b/sets/c_d"),
    ("https://soundcloud.com/a-b/c", True, None),
    ("https://evil.com/playlist?list=PL1234567890", True, None),
    ("https://www.youtube.com/playlist?list=../../x1234", False, None),
    ("https://[bad", True, None),
])
def test_playlist_url(url, mixed, expected):
    assert ytdlp.playlist_url(url, mixed) == expected


def test_playlist_summary():
    result = ytdlp.summarize_playlist({"title": "P", "playlist_count": 9, "entries": [
        {"url": CANONICAL, "title": "A", "duration": 5}, {"url": CANONICAL, "title": "[Private video]"},
        {"url": "https://evil.com/x", "title": "B"}, None,
        {"url": "https://soundcloud.com/a/world-on-fire", "title": None},
        {"url": "https://api-v2.soundcloud.com/tracks/123", "title": None}]})
    assert [e["title"] for e in result["entries"]] == ["A", "World on fire", "N° 6"]
    assert result["count"] == 9
    assert ytdlp.summarize_playlist({"entries": []}) is None


def test_tags_and_sponsors():
    command = ytdlp.build_command(CANONICAL, "wav", None, "/d", title=r"a\1 %(id)s:b", artist="X")
    assert command[command.index("title") + 2] == r"a\\1 %(id)s:b"
    assert "--embed-metadata" in command and command[-2:] == ["--", CANONICAL]
    assert "--sponsorblock-remove" not in command
    assert "--sponsorblock-remove" in ytdlp.build_command(CANONICAL, "mp4", "max", "/d", skip_sponsors=True)
    assert not ytdlp.tag_error(None) and not ytdlp.tag_error("Été 'n\"")
    assert ytdlp.tag_error("a\nb") and ytdlp.tag_error(3) and ytdlp.tag_error("x" * 151)


def finished(manager, name, client, size, keep_long=True):
    job = jobs.Job(name, CANONICAL, "mp3", "320", client, keep_long=keep_long, status="done", title="T")
    job.folder.mkdir()
    job.file = job.folder / "T.mp3"
    job.file.write_bytes(b"x" * size)
    manager.jobs[name] = job
    manager._save(job)
    return job


def test_files_survive_restart_and_quota(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "DATA", tmp_path)
    monkeypatch.setattr(jobs, "MAX_LONG_BYTES_PER_CLIENT", 100)
    monkeypatch.setattr(jobs, "MAX_LONG_BYTES", 150)
    manager = jobs.Manager()
    a, b, c, d = (finished(manager, *args) for args in
                  [("a", "A", 80), ("b", "A", 30), ("c", "B", 60), ("d", "C", 40)])
    assert [job.keep_long for job in (a, b, c, d)] == [True, False, True, False]
    assert b.shortened and d.shortened and a.expires_at - b.expires_at > 80000
    old = finished(manager, "old", "A", 1, keep_long=False)
    record = old.folder / jobs.RECORD
    record.write_text(record.read_text().replace(str(old.expires_at), str(time.time() - 1)))
    (tmp_path / "unfinished").mkdir()
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / jobs.RECORD).write_text("[]")

    async def restart():
        fresh = jobs.Manager()
        await fresh.start()
        await fresh.stop()
        return fresh

    fresh = asyncio.run(restart())
    assert set(fresh.jobs) == {"a", "b", "c", "d"} == {path.name for path in tmp_path.iterdir()}
    assert fresh.jobs["a"].expires_at == a.expires_at and fresh.public(fresh.jobs["b"])["shortened"]


LINE = ".youtube.com\tTRUE\t/\tTRUE\t1999999999\t{}\tv{}"
COOKIE_FILE = "\n".join(["# Netscape HTTP Cookie File", "#HttpOnly_" + LINE.format("LOGIN_INFO", 1),
                         LINE.format("SAPISID", 2), ".google.com\tTRUE\t/\tTRUE\t0\tSID\tsecret"])


@pytest.mark.parametrize("text", [
    COOKIE_FILE, COOKIE_FILE.replace("\t", "    "), COOKIE_FILE.replace("\n", "\r\n"),
    "Cookie: LOGIN_INFO=v1; SAPISID=v2", "LOGIN_INFO=v1; x=a=b; SAPISID=v2",
    json.dumps([{"domain": ".youtube.com", "name": "LOGIN_INFO", "value": "v1", "expirationDate": 1.5},
                {"domain": ".youtube.com", "name": "SAPISID", "value": "v2", "secure": True},
                {"domain": ".evilyoutube.com", "name": "SID", "value": "secret"}]),
])
def test_cookies_accepted(text):
    result = youtube.parse_cookies(text)
    assert result.startswith(youtube.HEADER) and "LOGIN_INFO\tv1" in result and "SAPISID\tv2" in result
    assert "secret" not in result
    assert all(line.count("\t") == 6 for line in result.splitlines()[1:])


@pytest.mark.parametrize("text", ["", "bonjour", "{", "[1]", "{}", '{"cookies": 3}', "SAPISID=x; PREF=y",
                                  COOKIE_FILE.replace("LOGIN_INFO", "X")])
def test_cookies_refused(text):
    assert youtube.parse_cookies(text) is None


def test_routes(tmp_path, monkeypatch):
    monkeypatch.setattr(youtube, "COOKIES", tmp_path / "c")
    monkeypatch.setattr(youtube, "STATUS", tmp_path / "s")
    monkeypatch.setattr(youtube, "has_ipv6", lambda: True)
    assert youtube.routes("https://x.com/a") == [None]
    assert youtube.routes(CANONICAL) == ["ipv6", "ipv4"]
    youtube.save_cookies(COOKIE_FILE)
    assert youtube.routes(CANONICAL) == ["cookie", "ipv6", "ipv4"]  # tout juste enregistré
    youtube.STATUS.write_text(json.dumps({"route": "cookie", "at": time.time() - 3600}))
    assert youtube.routes(CANONICAL) == ["ipv6", "ipv4", "cookie"]
    bot = "ERROR: Sign in to confirm you’re not a bot"
    assert youtube.next_route(["ipv4", "cookie"], bot) == "ipv4" and youtube.next_route([], bot) is None
    assert youtube.next_route(["ipv4", "cookie"], "Sign in to confirm your age") == "cookie"
    assert youtube.next_route(["ipv4"], "Sign in to confirm your age") is None
    assert youtube.next_route(["ipv4"], "Video unavailable") is None


def test_cookie_session(tmp_path, monkeypatch):
    monkeypatch.setattr(youtube, "COOKIES", tmp_path / "c")
    monkeypatch.setattr(youtube, "has_ipv6", lambda: False)
    auth.write_private(youtube.COOKIES, COOKIE_FILE)
    assert youtube.COOKIES.stat().st_mode & 0o777 == 0o600
    def use(content):
        with youtube.session("cookie") as options:
            path = Path(options[1])
            assert path.stat().st_mode & 0o777 == 0o600
            path.write_text(content)
        assert not path.exists()
    use("# déconnecté")
    assert youtube.COOKIES.read_text() == COOKIE_FILE
    use(COOKIE_FILE + "\n")
    assert youtube.COOKIES.read_text() == COOKIE_FILE + "\n"


def test_accounts(tmp_path):
    assert not auth.Auth(tmp_path).enabled
    first = auth.Auth(tmp_path, "code")
    assert first.enabled and not first.users and not first.check("ana", "")
    assert not first.create_first("", "ana", "mot de passe") and not first.create_first("é", "ana", "x")
    assert first.create_first("code", "ana", "mot de passe")
    assert not first.create_first("code", "eve", "mot de passe")
    assert first.check("ana", "mot de passe") and not first.check("ana", "autre") and not first.check("bob", "")
    assert "mot de passe" not in first.path.read_text()

    token = first.token("ana")
    again = auth.Auth(tmp_path)  # le code ne sert plus
    assert again.enabled and again.identify(token)["name"] == "ana" and again.identify(token)["admin"]
    user = again.users["ana"]
    expired = str(int(time.time()) - 1)
    for bad in (None, "", "x", "a.b.c", token + "0", "0" + token, f"{user['id']}.{expired}.{again._sign(user, expired)}", "é.1.é", "a.².b"):
        assert again.identify(bad) is None

    password = again.add("bob", False)
    assert again.check("bob", password) and again.add("bob", True) is None
    bob = again.token("bob")
    assert not again.identify(bob)["admin"] and again.identify(bob.replace(again.users["bob"]["id"], user["id"])) is None
    assert not again.update("ana", admin=False) and not again.remove("ana")  # dernier admin
    assert first.identify(bob)["name"] == "bob"  # fichier relu
    again.logout_everywhere("bob")
    assert again.identify(bob) is None and again.identify(token) and again.check("bob", password)
    bob = again.token("bob")
    assert again.set_password("bob", "nouveau mdp") and again.identify(bob) is None
    bob = again.token("bob")
    assert again.remove("bob") and again.identify(bob) is None and not again.remove("bob")

    for _ in range(auth.MAX_FAILURES):
        assert not again.too_many("A")
        again.failed("A")
    assert again.too_many("A") and not again.too_many("B")


def test_old_or_broken_accounts(tmp_path):
    path = tmp_path / "auth.json"
    path.write_text(json.dumps({"salt": "00", "hash": "x", "secret": "00"}))  # version 1.5.0
    old = auth.Auth(tmp_path, "code")
    assert old.enabled and not old.users and old.create_first("code", "ana", "mot de passe")
    path.write_text("{}")
    with pytest.raises(KeyError):
        auth.Auth(tmp_path, "code")
