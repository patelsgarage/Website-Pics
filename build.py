#!/usr/bin/env python3
"""Build the photo site.

Reads every image under photos/, makes a web-sized copy and a thumbnail of
each, groups them by folder, and writes the finished site to dist/.
GitHub Actions runs this on every push; you can also run it locally:

    pip install -r requirements.txt
    python3 build.py
    open dist/index.html

How photos are grouped:
  photos/cars/miata.jpg            -> the "Cars" tab
  photos/cars/Track Day/lap.jpg    -> the "Cars" tab, in an album called "Track Day"
  photos/beach.jpg (no folder)     -> the "Other" tab

Inside each folder, photos are sorted by the date the camera saved in them
(or a date in the file name, like IMG_20240512_101500.jpg).
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import shutil
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from pathlib import Path, PurePosixPath

from PIL import Image, ImageOps, UnidentifiedImageError

try:  # HEIC/HEIF support (iPhone photos)
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF = True
except ImportError:
    HEIF = False

ROOT = Path(__file__).resolve().parent
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".heic", ".heif", ".avif"}

LARGE = 2048          # long edge of the full-screen version, px
THUMB_H = 600         # height of grid thumbnails, px
THUMB_MAX_W = 1800    # cap for very wide panoramas
QUALITY_LARGE = 82
QUALITY_THUMB = 76
HERO = 3200           # long edge of the full-screen photo at the top of the page
QUALITY_HERO = 80

# Pillow refuses images over ~180 megapixels as a safety measure against
# malicious files. These are your own photos (100 MP cameras, stitched
# panoramas), so allow up to 1 gigapixel.
Image.MAX_IMAGE_PIXELS = 1_000_000_000
# Bump this when the sizes/quality above change so cached images are rebuilt.
CACHE_VERSION = f"v1-{LARGE}-{THUMB_H}-{THUMB_MAX_W}-{QUALITY_LARGE}-{QUALITY_THUMB}"

DEFAULT_CONFIG = {
    "title": "Photos",
    "tagline": "",
    "footer": "",
    "order": "newest",        # "newest" or "oldest" first
    "showCameraInfo": True,   # camera, lens and exposure in the photo viewer
    "googleDrive": "",        # Google Drive folder link (better: the GDRIVE_FOLDER secret; see README)
    "hero": "auto",           # "auto", a photo's file name, an image outside photos/ like "hero/garage.jpg", or "none"
    "heroFocus": "center",    # part of the hero photo kept in view on narrow screens: "left", "right", "70% 50%"...
    "smoothScroll": True,     # weighted, smooth mouse-wheel scrolling
}

NAME_DATE_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])(?!\d)")


# --------------------------------------------------------------------------- #
# EXIF helpers
# --------------------------------------------------------------------------- #
EXIF_IFD = 0x8769
TAG_DATETIME = 0x0132
TAG_MAKE = 0x010F
TAG_MODEL = 0x0110
TAG_DATETIME_ORIGINAL = 0x9003
TAG_EXPOSURE = 0x829A
TAG_FNUMBER = 0x829D
TAG_ISO = 0x8827
TAG_FOCAL = 0x920A
TAG_LENS = 0xA434


def _parse_exif_date(value) -> str | None:
    if not value:
        return None
    text = str(value).strip().rstrip("\x00")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d"):
        try:
            return datetime.strptime(text[:19], fmt).isoformat()
        except ValueError:
            continue
    return None


def _num(value) -> float | None:
    try:
        if isinstance(value, tuple) and len(value) == 2:
            return value[0] / value[1] if value[1] else None
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def read_exif(im: Image.Image) -> tuple[str | None, str | None]:
    """Return (date taken as ISO string, camera summary)."""
    try:
        exif = im.getexif()
    except Exception:
        return None, None
    try:
        sub = exif.get_ifd(EXIF_IFD)
    except Exception:
        sub = {}

    taken = _parse_exif_date(sub.get(TAG_DATETIME_ORIGINAL)) or _parse_exif_date(exif.get(TAG_DATETIME))

    parts = []
    make = str(exif.get(TAG_MAKE) or "").strip().rstrip("\x00")
    model = str(exif.get(TAG_MODEL) or "").strip().rstrip("\x00")
    if model:
        # "Canon Canon EOS R5" -> "Canon EOS R5"
        first = make.split(" ")[0] if make else ""
        if first and not model.lower().startswith(first.lower()):
            model = f"{first.title() if first.isupper() and len(first) > 3 else first} {model}"
        parts.append(model)
    lens = str(sub.get(TAG_LENS) or "").strip().rstrip("\x00")
    if lens and lens.lower() not in model.lower():
        parts.append(lens)
    focal = _num(sub.get(TAG_FOCAL))
    if focal:
        parts.append(f"{focal:g}mm")
    fnum = _num(sub.get(TAG_FNUMBER))
    if fnum:
        parts.append(f"ƒ/{fnum:.1f}".replace(".0", ""))
    exposure = _num(sub.get(TAG_EXPOSURE))
    if exposure:
        if exposure < 1:
            frac = Fraction(exposure).limit_denominator(16000)
            parts.append(f"1/{round(frac.denominator / frac.numerator)}s")
        else:
            parts.append(f"{exposure:g}s")
    iso = sub.get(TAG_ISO)
    if isinstance(iso, tuple):
        iso = iso[0] if iso else None
    if iso:
        parts.append(f"ISO {iso}")
    return taken, (" · ".join(parts) or None)


# --------------------------------------------------------------------------- #
# Image processing (runs in worker processes)
# --------------------------------------------------------------------------- #
def load_image(src: str, min_size: int):
    """Open a photo upright, in RGB(A). Returns (image, icc_profile, date_taken, camera)."""
    with Image.open(src) as im:
        taken, camera = read_exif(im)
        icc = im.info.get("icc_profile")
        if im.format == "JPEG":
            im.draft("RGB", (min_size, min_size))  # decode big JPEGs at reduced size: much faster
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
            im = im.convert("RGBA")
        elif im.mode != "RGB":
            if im.mode == "CMYK":
                icc = None  # the CMYK profile no longer applies after conversion
            im = im.convert("RGB")
        im.load()
    return im, icc, taken, camera


def process_image(src: str, key: str, img_dir: str) -> dict:
    large, icc, taken, camera = load_image(src, LARGE)
    large.thumbnail((LARGE, LARGE), Image.Resampling.LANCZOS)

    th = min(THUMB_H, large.height)
    tw = max(1, round(large.width * th / large.height))
    if tw > THUMB_MAX_W:
        tw = THUMB_MAX_W
        th = max(1, round(large.height * tw / large.width))
    thumb = large.resize((tw, th), Image.Resampling.LANCZOS)

    r, g, b = thumb.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))[:3]

    out = Path(img_dir)
    # Only the pixels and colour profile are saved: EXIF (incl. GPS location) is dropped.
    large.save(out / f"{key}-l.webp", "WEBP", quality=QUALITY_LARGE, method=5, icc_profile=icc or b"")
    thumb.save(out / f"{key}-t.webp", "WEBP", quality=QUALITY_THUMB, method=5, icc_profile=icc or b"")

    return {
        "w": large.width,
        "h": large.height,
        "tw": tw,
        "th": th,
        "color": f"#{r:02x}{g:02x}{b:02x}",
        "taken": taken,
        "camera": camera,
    }


def make_hero(src: str, dest: Path) -> None:
    """A bigger, sharper copy of the one photo used full-screen at the top of the page."""
    im, icc, _, _ = load_image(src, HERO)
    im.thumbnail((HERO, HERO), Image.Resampling.LANCZOS)
    im.save(dest, "WEBP", quality=QUALITY_HERO, method=5, icc_profile=icc or b"")


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def file_key(path: Path) -> str:
    h = hashlib.sha1(CACHE_VERSION.encode())
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


@dataclass
class Source:
    """One photo, either in the photos/ folder or in Google Drive."""
    rel: PurePosixPath          # where it sits in the collection, e.g. cars/Track Day/lap.jpg
    key: str                    # identifies this exact image; names its processed files
    path: Path | None = None    # local file
    drive: object = None        # gdrive.DriveFile

    @property
    def stem(self) -> str:
        return self.rel.stem


def drive_key(d) -> str:
    # Google's checksum identifies the content, so unchanged photos are never downloaded again.
    ident = d.md5 or f"{d.id}:{d.modified}:{d.size}"
    return hashlib.sha1(f"{CACHE_VERSION}|drive|{ident}".encode()).hexdigest()[:16]


def fetch(batch: list, tmp: Path, drive) -> dict:
    """Local path for each photo in the batch, downloading Drive ones. Errors are returned, not raised."""
    paths: dict = {}

    def get(s):
        if s.path is not None:
            return s.key, s.path
        dest = tmp / f"{s.key}{s.rel.suffix.lower()}"
        try:
            drive.download(s.drive, dest)
            return s.key, dest
        except Exception as e:  # noqa: BLE001 - reported per photo
            return s.key, e

    with ThreadPoolExecutor(max_workers=6) as threads:
        for key, result in threads.map(get, batch):
            paths[key] = result
    return paths


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "photo"


def date_from_name(name: str) -> str | None:
    m = NAME_DATE_RE.search(name)
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return None


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    path = ROOT / "site.json"
    if path.exists():
        try:
            cfg.update(json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError as e:
            sys.exit(f"site.json is not valid JSON: {e}")
    return cfg


def find_photos(photo_dir: Path) -> list[Path]:
    found = []
    for p in photo_dir.rglob("*"):
        rel = p.relative_to(photo_dir)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if p.is_file() and p.suffix.lower() in EXTS:
            found.append(p)
    return sorted(found, key=lambda p: str(p.relative_to(photo_dir)).lower())


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photos", default=str(ROOT / "photos"), help="folder of original photos")
    ap.add_argument("--out", default=str(ROOT / "dist"), help="where to write the site")
    ap.add_argument("--cache", default=str(ROOT / ".cache"), help="where processed images are kept between builds")
    ap.add_argument("--no-drive", action="store_true", help="ignore Google Drive, use only the photos/ folder")
    ap.add_argument("--fingerprint", action="store_true",
                    help="print a short code that changes whenever the Google Drive photos change, then stop")
    args = ap.parse_args()

    photo_dir, out_dir, cache_dir = Path(args.photos), Path(args.out), Path(args.cache)
    img_cache = cache_dir / "img"
    img_cache.mkdir(parents=True, exist_ok=True)
    photo_dir.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    newest_first = str(cfg.get("order", "newest")).lower() != "oldest"

    meta_path = cache_dir / "meta.json"
    try:
        meta = json.loads(meta_path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        meta = {}

    # ----- gather photos: the photos/ folder plus Google Drive ------------ #
    sources: list[Source] = []
    if not args.fingerprint:
        for f in find_photos(photo_dir):
            sources.append(Source(rel=PurePosixPath(*f.relative_to(photo_dir).parts), key=file_key(f), path=f))

    drive = None
    # The folder link is best kept in the GDRIVE_FOLDER secret, so it isn't visible in the public repository.
    drive_link = (os.environ.get("GDRIVE_FOLDER") or str(cfg.get("googleDrive") or "")).strip()
    if drive_link and not args.no_drive:
        api_key = os.environ.get("GDRIVE_API_KEY", "").strip()
        account = os.environ.get("GDRIVE_SERVICE_ACCOUNT", "").strip()
        if not (api_key or account):
            print("! A Google Drive folder is set, but there's no GDRIVE_API_KEY secret,"
                  " so Google Drive photos are left out.", file=sys.stderr)
        else:
            import gdrive
            try:
                drive = gdrive.Drive(api_key=api_key or None, service_account_json=account or None)
                listed = drive.list_images(gdrive.folder_id(drive_link), EXTS)
            except gdrive.DriveError as e:
                sys.exit(f"Google Drive: {e}")
            print(f"Google Drive: {len(listed)} photos found.", file=sys.stderr)
            for d in listed:
                sources.append(Source(rel=d.rel, key=drive_key(d), drive=d))

    if args.fingerprint:
        listing = "\n".join(f"{s.rel}|{s.key}" for s in sources) or "none"
        print(hashlib.sha1(listing.encode()).hexdigest()[:16])
        return

    heic = [s for s in sources if s.rel.suffix.lower() in (".heic", ".heif")]
    if heic and not HEIF:
        print(f"! {len(heic)} HEIC photo(s) skipped: run `pip install pillow-heif` to include them.")
        sources = [s for s in sources if s not in heic]

    def cached(k: str) -> bool:
        if "failed" in meta.get(k, {}):
            return True  # already known to be unreadable: don't download it again until it changes
        return k in meta and (img_cache / f"{k}-l.webp").exists() and (img_cache / f"{k}-t.webp").exists()

    todo: dict[str, Source] = {}
    for s in sources:
        if not cached(s.key) and s.key not in todo:
            todo[s.key] = s
    print(f"{len(sources)} photos found, {len(sources) - len(todo)} already processed, {len(todo)} to process.")

    failed: set[str] = set()
    if todo:
        items = list(todo.values())
        workers = max(1, min(len(items), os.cpu_count() or 2))
        done = 0
        with ProcessPoolExecutor(max_workers=workers) as pool, tempfile.TemporaryDirectory() as tmp:
            # Work in batches so a big first run never has hundreds of originals on disk at once.
            batch_size = max(12, workers * 4)
            for start in range(0, len(items), batch_size):
                batch = items[start:start + batch_size]
                paths = fetch(batch, Path(tmp), drive)
                jobs = {}
                for s in batch:
                    got = paths[s.key]
                    if isinstance(got, Exception):
                        done += 1
                        failed.add(s.key)
                        print(f"! skipped {s.rel}: download failed ({got})")
                    else:
                        jobs[pool.submit(process_image, str(got), s.key, str(img_cache))] = s
                for job in as_completed(jobs):
                    s = jobs[job]
                    done += 1
                    try:
                        meta[s.key] = job.result()
                        print(f"  [{done}/{len(items)}] {s.rel}")
                    except Exception as e:  # unreadable / corrupt file: skip it, keep going
                        failed.add(s.key)
                        reason = "not a readable image" if isinstance(e, UnidentifiedImageError) else str(e)
                        meta[s.key] = {"failed": reason}
                for s in batch:
                    if s.drive is not None and not isinstance(paths[s.key], Exception):
                        paths[s.key].unlink(missing_ok=True)

    # ----- organise into folders (tabs) and albums ----------------------- #
    def pretty(name: str) -> str:
        name = name.replace("_", " ").strip()
        return name[:1].upper() + name[1:] if name.islower() else name

    used_ids: set[str] = set()
    by_id: dict[str, Source] = {}
    folders_found: dict[str, dict[str, list]] = {}
    for src in sources:
        k = src.key
        if k in failed or k not in meta or "failed" in meta[k]:
            continue
        m = meta[k]
        parts = list(src.rel.parts[:-1])
        folder = parts[0] if parts else ""          # "" = loose in photos/
        album = " / ".join(pretty(x) for x in parts[1:]) or None
        date = m.get("taken") or date_from_name(src.stem)

        pid = slugify(src.stem)
        base, n = pid, 2
        while pid in used_ids:
            pid, n = f"{base}-{n}", n + 1
        used_ids.add(pid)
        by_id[pid] = src

        photo = {
            "id": pid,
            "name": src.stem,
            "src": f"img/{k}-l.webp",
            "thumb": f"img/{k}-t.webp",
            "w": m["w"],
            "h": m["h"],
            "color": m["color"],
            "date": date,
        }
        if cfg.get("showCameraInfo") and m.get("camera"):
            photo["camera"] = m["camera"]
        folders_found.setdefault(folder, {}).setdefault(album or "", []).append(photo)

    def sort_photos(photos):
        # dated photos in the chosen order, then undated ones by file name
        dated = sorted((p for p in photos if p["date"]), key=lambda p: (p["date"], p["name"].lower()), reverse=newest_first)
        undated = sorted((p for p in photos if not p["date"]), key=lambda p: p["name"].lower())
        return dated + undated

    out_sections = []
    used_keys = {"all"}
    # folders A-Z, loose photos ("Other") last
    for folder in sorted((x for x in folders_found if x), key=str.lower) + ([""] if "" in folders_found else []):
        albums = folders_found[folder]
        groups = []
        if "" in albums:
            groups.append({"name": None, "photos": sort_photos(albums[""])})
        named = []
        for name, photos in albums.items():
            if name:
                ps = sort_photos(photos)
                dates = [p["date"] for p in ps if p["date"]]
                anchor = (max(dates) if newest_first else min(dates)) if dates else None
                named.append((anchor, name, ps))
        dated_albums = sorted((x for x in named if x[0]), key=lambda x: x[0], reverse=newest_first)
        undated_albums = sorted((x for x in named if not x[0]), key=lambda x: x[1].lower())
        groups += [{"name": n, "photos": ps} for _, n, ps in dated_albums + undated_albums]

        label = pretty(folder) if folder else "Other"
        key, base, n = slugify(label), slugify(label), 2
        while key in used_keys:
            key, n = f"{base}-{n}", n + 1
        used_keys.add(key)
        out_sections.append({
            "key": key,
            "label": label,
            "count": sum(len(g["photos"]) for g in groups),
            "albums": groups,
        })

    total = sum(x["count"] for x in out_sections)
    ordered = [p for x in out_sections for g in x["albums"] for p in g["photos"]]

    # ----- the full-screen photo at the top of the page ------------------- #
    hero = None
    hero_file = None
    hero_key = None
    choice = cfg.get("hero", "auto")
    choice = "none" if choice is False or choice is None else str(choice).strip()
    outside = ROOT / choice if choice.lower() not in ("auto", "none", "off", "false", "") else None
    if outside and outside.is_file() and photo_dir.resolve() not in outside.resolve().parents:
        # An image kept outside photos/ (e.g. hero/garage.jpg): shown only at the top, not in a tab.
        hero_key = file_key(outside)
        hero_file = img_cache / f"{hero_key}-h.webp"
        if not hero_file.exists():
            make_hero(str(outside), hero_file)
        with Image.open(hero_file) as im:
            r, g, b = im.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))[:3]
            hero = {"w": im.width, "h": im.height, "color": f"#{r:02x}{g:02x}{b:02x}"}
    elif ordered and choice.lower() not in ("none", "off", "false", ""):
        if choice.lower() == "auto":
            # newest wide photo from the first folder (e.g. Cars), else any photo
            hero = next((p for p in ordered if p["w"] / p["h"] >= 1.25), ordered[0])
        else:
            want = choice.lower().replace("\\", "/").strip("/")
            for p in ordered:
                src = by_id[p["id"]]
                names = {str(src.rel).lower(), src.rel.name.lower(), src.stem.lower()}
                if want in names:
                    hero = p
                    break
            if hero is None:
                print(f'! site.json "hero": no photo called "{choice}", using the newest one instead.')
                hero = next((p for p in ordered if p["w"] / p["h"] >= 1.25), ordered[0])
    if hero and not hero_file:
        src = by_id[hero["id"]]
        hero_file = img_cache / f"{src.key}-h.webp"
        if not hero_file.exists():
            with tempfile.TemporaryDirectory() as tmp:
                got = fetch([src], Path(tmp), drive)[src.key]
                if isinstance(got, Exception):
                    sys.exit(f"Couldn't download the opening photo {src.rel}: {got}")
                make_hero(str(got), hero_file)

    # ----- write dist/ ---------------------------------------------------- #
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(ROOT / "site", out_dir)
    (out_dir / "img").mkdir(exist_ok=True)
    for x in out_sections:
        for g in x["albums"]:
            for p in g["photos"]:
                for rel in (p["src"], p["thumb"]):
                    shutil.copy2(img_cache / Path(rel).name, out_dir / rel)
    if hero_file:
        shutil.copy2(hero_file, out_dir / "img" / hero_file.name)

    title = str(cfg.get("title") or "Photos")
    tagline = str(cfg.get("tagline") or "")
    footer = str(cfg.get("footer") or f"© {datetime.now().year} {title}")
    data = {
        "title": title,
        "sections": out_sections,
        "total": total,
        "smoothScroll": bool(cfg.get("smoothScroll", True)),
    }
    if hero_file:
        src = f"img/{hero_file.name}"
        focus = str(cfg.get("heroFocus") or "center").strip()
        if not re.fullmatch(r"[a-z0-9 .%-]{1,40}", focus.lower()):
            focus = "center"
        hero_media = (
            f'<div class="hero-media"><img src="{src}" alt="" fetchpriority="high" '
            f'width="{hero["w"]}" height="{hero["h"]}" style="object-position:{focus}"></div>'
        )
        preload = f'<link rel="preload" as="image" href="{src}" fetchpriority="high">'
        hero_meta = f"{total} photo{'s' if total != 1 else ''}" if total else ""
        masthead_class = f' is-hero" style="--hero-color:{hero["color"]}'
    else:
        hero_media = preload = hero_meta = masthead_class = ""
    data_json = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    page = (out_dir / "index.html").read_text(encoding="utf-8")
    page = (
        page.replace("{{title}}", html.escape(title))
        .replace("{{tagline}}", html.escape(tagline))
        .replace("{{footer}}", html.escape(footer))
        .replace("{{description}}", html.escape(tagline or f"{title} — photo gallery"))
        .replace("{{masthead_class}}", masthead_class)
        .replace("{{hero_media}}", hero_media)
        .replace("{{hero_meta}}", html.escape(hero_meta))
        .replace("{{preload}}", preload)
        .replace("{{data}}", data_json)
    )
    (out_dir / "index.html").write_text(page, encoding="utf-8")

    # ----- tidy the cache: forget photos that were deleted ---------------- #
    live = {src.key for src in sources} | ({hero_key} if hero_key else set())
    meta = {k: v for k, v in meta.items() if k in live}
    meta_path.write_text(json.dumps(meta))
    for f in img_cache.glob("*.webp"):
        if f.name.split("-")[0] not in live or (f.name.endswith("-h.webp") and f != hero_file):
            f.unlink()

    summary = ", ".join(f"{x['label']}: {x['count']}" for x in out_sections) or "no photos yet"
    print(f"Built {out_dir} with {total} photos ({summary}).")
    unreadable = [src for src in sources if "failed" in meta.get(src.key, {})]
    for src in unreadable:
        print(f"! left out {src.rel}: {meta[src.key]['failed']}")


if __name__ == "__main__":
    main()
