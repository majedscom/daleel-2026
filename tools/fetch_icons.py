#!/usr/bin/env python3
"""ينزّل شعارات المواقع وأيقونات Tabler وخط Tajawal إلى icons/ و fonts/.

يستخدم مكتبات python الأساسية فقط. الملف الموجود لا يُنزَّل مرة أخرى،
ولإعادة تنزيله احذفه ثم شغّل السكربت.
"""

import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode, urlsplit

ROOT = Path(__file__).resolve().parent.parent
ALLOWED_DIRS = ("icons", "fonts")

# المصادر المسموحة: (اسم الخادم، بداية المسار)
ALLOWED_SOURCES = (
    # شعارات Google (وتحوّل الطلب إلى خوادم t0-t3)
    ("www.google.com", "/s2/favicons"),
    ("t0.gstatic.com", "/faviconV2"),
    ("t1.gstatic.com", "/faviconV2"),
    ("t2.gstatic.com", "/faviconV2"),
    ("t3.gstatic.com", "/faviconV2"),
    # مستودع Tabler الرسمي
    ("raw.githubusercontent.com", "/tabler/tabler-icons/"),
    # Google Fonts، ورخصة الخط من مستودعه الرسمي
    ("fonts.googleapis.com", "/css2"),
    ("fonts.gstatic.com", "/s/tajawal/"),
    ("raw.githubusercontent.com", "/google/fonts/main/ofl/tajawal/"),
)

TABLER = "https://raw.githubusercontent.com/tabler/tabler-icons/v3.31.0"
UI_ICONS = ("eye", "link", "sun", "cloud", "mist", "cloud-rain",
            "cloud-storm", "temperature")

FONT_CSS = "https://fonts.googleapis.com/css2?family=Tajawal:wght@400;500;700&display=swap"
FONT_LICENSE = "https://raw.githubusercontent.com/google/fonts/main/ofl/tajawal/OFL.txt"
FONT_WEIGHTS = {"400", "500", "700"}

# Google Fonts يرسل ملفات woff2 للمتصفحات الحديثة فقط
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
MAX_BYTES = 1_000_000
IMAGE_SIGNATURES = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"\x00\x00\x01\x00")


def check_source(url):
    parts = urlsplit(url)
    if parts.scheme == "https" and any(
            parts.netloc == host and parts.path.startswith(prefix)
            for host, prefix in ALLOWED_SOURCES):
        return
    raise ValueError(f"مصدر غير مسموح: {url}")


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_source(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(SafeRedirect)


def download(url):
    check_source(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with OPENER.open(request, timeout=20) as response:
        data = response.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise ValueError("ملف فارغ أو أكبر من المتوقع")
    return data


def target_path(relative):
    path = (ROOT / relative).resolve()
    if not any(path.is_relative_to(ROOT / name) for name in ALLOWED_DIRS):
        raise ValueError(f"مسار خارج icons/ و fonts/: {relative}")
    return path


def save(relative, data):
    path = target_path(relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def fetch(job):
    """ينزّل ملفاً واحداً، ويرجع رسالة الخطأ إن فشل، وإلا None."""
    relative, url, is_valid = job
    try:
        if target_path(relative).exists():
            return None
        data = download(url)
        if not is_valid(data):
            raise ValueError("المحتوى ليس من النوع المتوقع")
        save(relative, data)
        return None
    except Exception as error:
        return f"{relative}: {error}"


def read_data():
    data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
    hosts, icons = set(), set(UI_ICONS)
    for section in data["sections"]:
        icons.add(section["icon"].removeprefix("ti-"))
        groups = section.get("groups", [section])
        for group in groups:
            for site in group["sites"]:
                host = urlsplit(site["url"]).hostname or ""
                if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host):
                    raise ValueError(f"رابط غير صالح: {site['url']}")
                hosts.add(host)
    for name in icons:
        if not re.fullmatch(r"[a-z0-9-]+", name):
            raise ValueError(f"اسم أيقونة غير صالح: {name}")
    return sorted(hosts), sorted(icons)


def icon_jobs(hosts, icons):
    for host in hosts:
        query = urlencode({"sz": 64, "domain": host})
        yield (f"icons/sites/{host}.png",
               f"https://www.google.com/s2/favicons?{query}",
               lambda data: data.startswith(IMAGE_SIGNATURES))
    for name in icons:
        yield (f"icons/ui/{name}.svg",
               f"{TABLER}/icons/outline/{name}.svg",
               lambda data: b"<svg" in data)
    yield ("icons/ui/LICENSE", f"{TABLER}/LICENSE",
           lambda data: b"MIT License" in data)
    yield ("fonts/OFL.txt", FONT_LICENSE,
           lambda data: b"SIL OPEN FONT LICENSE" in data)


def fetch_font():
    """ينزّل ملفات الخط، ويكتب fonts/tajawal.css بمسارات محلية."""
    css = download(FONT_CSS).decode("utf-8")
    blocks = re.findall(r"/\*\s*([a-z-]+)\s*\*/\s*(@font-face\s*\{.*?\})", css, re.S)
    local_css, weights, errors = [], set(), []
    for subset, block in blocks:
        weight = re.search(r"font-weight:\s*(\d+)", block).group(1)
        url = re.search(r"url\((https://[^)]+\.woff2)\)", block).group(1)
        name = f"tajawal-{weight}-{subset}.woff2"
        error = fetch((f"fonts/{name}", url, lambda data: data.startswith(b"wOF2")))
        if error:
            errors.append(error)
        weights.add(weight)
        local_css.append(f"/* {subset} */\n" + block.replace(url, name))
    if weights != FONT_WEIGHTS:
        errors.append("fonts: لم تصل كل الأوزان المطلوبة من Google Fonts")
    if not errors:
        save("fonts/tajawal.css", ("\n".join(local_css) + "\n").encode("utf-8"))
    return errors


def main():
    hosts, icons = read_data()
    print(f"المواقع: {len(hosts)} نطاقاً، والأيقونات: {len(icons)}")
    with ThreadPoolExecutor(max_workers=8) as pool:
        failures = [e for e in pool.map(fetch, icon_jobs(hosts, icons)) if e]
    try:
        failures += fetch_font()
    except Exception as error:
        failures.append(f"fonts: {error}")
    if failures:
        print(f"\nفشل {len(failures)}:")
        print("\n".join(failures))
        return 1
    print("تم تنزيل كل الملفات.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
