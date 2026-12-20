#!/usr/bin/env python3
"""Build a static Stremio catalog addon from the public MUBI catalogs.

Fetches the "New on MUBI" and "Mubi - Archive" catalogs from mubi2stremio,
turns the HTML synopsis into plain text, normalises fields that Stremio
clients expect as lists or strings, and writes static JSON files that GitHub
Pages can serve as a Stremio addon:

  site/manifest.json
  site/catalog/movie/<id>.json             first page
  site/catalog/movie/<id>/skip=<n>.json    following pages
"""

import html
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.request
from pathlib import Path

UPSTREAM = "https://mubi2stremio.adiba.ro"
CATALOGS = [
    ("MubiAppCatalog", "New on MUBI"),
    ("MubiAppCatalogArchive", "Mubi - Archive"),
]
PAGE = 100
OUT = Path(__file__).resolve().parent / "site"

MANIFEST = {
    "id": "community.mubi.catalog.clean",
    "version": "1.0.0",
    "name": "MUBI (limpo)",
    "description": "Catálogos New on MUBI e Mubi - Archive com sinopse em texto simples. Atualizado todo dia.",
    "logo": f"{UPSTREAM}/img/mubi2stremio.png",
    "resources": ["catalog"],
    "types": ["movie"],
    "idPrefixes": ["tt"],
    "catalogs": [
        {"type": "movie", "id": cid, "name": name, "extra": [{"name": "skip"}]}
        for cid, name in CATALOGS
    ],
    "behaviorHints": {"configurable": False},
}

TAG = re.compile(r"<[^>]+>")
SPACE = re.compile(r"\s+")


def fetch(url, tries=4):
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=180) as resp:
                body = resp.read()
                status = resp.status
            try:
                return json.loads(body)
            except ValueError:
                last = f"HTTP {status}, not JSON: {body[:200]!r}"
        except Exception as exc:  # network hiccups on the upstream are common
            last = exc
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"failed to fetch {url}: {last}")


def plain(fragment):
    text = re.sub(r"<br\s*/?>|</p>", " ", fragment, flags=re.I)
    text = html.unescape(TAG.sub("", text))
    return SPACE.sub(" ", text).strip()


def fields(raw):
    """Split '<p><b>Label: </b>value</p>' blocks into {label: text}."""
    out = {}
    for label, value in re.findall(r"<b>\s*([^<:]+?)\s*:\s*</b>(.*?)(?=<p>|<b>|$)", raw, flags=re.I | re.S):
        out[label.strip().lower()] = plain(value)
    return out


def clean_description(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None
    if "<" not in raw:
        return plain(raw) or None
    parts = fields(raw)
    synopsis = parts.get("synopsis") or parts.get("editorial")
    return synopsis or plain(raw) or None


def as_list(value):
    if value is None or value == "":
        return None
    if isinstance(value, list):
        items = [plain(str(v)) for v in value if str(v).strip()]
    else:
        items = [plain(v) for v in str(value).split(",")]
    items = [v for v in items if v]
    return items or None


def clean_meta(meta):
    m = dict(meta)
    m["description"] = clean_description(m.get("description"))
    for key in ("director", "cast", "writer", "genres"):
        if key in m:
            m[key] = as_list(m[key])
    if m.get("releaseInfo") is not None:
        m["releaseInfo"] = str(m["releaseInfo"])
    return {k: v for k, v in m.items() if v not in (None, "", [])}


def image_ok(url):
    if not url:
        return False
    for _ in range(2):
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status == 200 and r.headers.get("Content-Type", "").startswith("image/")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False
        except Exception:
            pass
    return False


def fix_posters(metas):
    """MUBI often points to artwork that no longer exists; fall back to the film still."""
    with ThreadPoolExecutor(16) as pool:
        ok = list(pool.map(lambda m: image_ok(m.get("poster")), metas))
    fixed = 0
    for m, good in zip(metas, ok):
        if not good and m.get("background"):
            m["poster"] = m["background"]
            fixed += 1
    return fixed


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main():
    total = 0
    for cid, _ in CATALOGS:
        payload = fetch(f"{UPSTREAM}/catalog/movie/{cid}.json")
        metas, seen = [], set()
        for meta in payload.get("metas") or []:
            if not str(meta.get("id", "")).startswith("tt") or meta["id"] in seen:
                continue
            seen.add(meta["id"])
            metas.append(clean_meta(meta))
        if not metas:
            raise RuntimeError(f"{cid}: upstream returned no titles; keeping previous deploy")
        print(f"{cid}: {fix_posters(metas)} posters replaced by film still")
        bad = sum("<" in (m.get("description") or "") for m in metas)
        if bad:
            raise RuntimeError(f"{cid}: {bad} descriptions still contain HTML")
        base = OUT / "catalog" / "movie"
        write(base / f"{cid}.json", {"metas": metas[:PAGE]})
        for skip in range(PAGE, len(metas), PAGE):
            write(base / cid / f"skip={skip}.json", {"metas": metas[skip:skip + PAGE]})
        print(f"{cid}: {len(metas)} titles")
        total += len(metas)
    manifest = dict(MANIFEST, version=time.strftime("1.0.%Y%m%d", time.gmtime()))
    write(OUT / "manifest.json", manifest)
    (OUT / ".nojekyll").write_text("")
    (OUT / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>MUBI (limpo)</title>"
        "<p>Addon Stremio: use <code>manifest.json</code> desta página.</p>",
        encoding="utf-8",
    )
    print(f"total {total}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
