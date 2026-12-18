"""Vercel Blob REST persistence for SQLite database and uploaded media files."""

import hashlib
import json
import mimetypes
import os
import time
import urllib.error
import urllib.request

from db import BASE_DIR, DB_PATH, IS_VERCEL, RUNTIME_DIR

BLOB_API_BASE = "https://vercel.com/api/blob"
BLOB_PREFIX = "smartattend"

_STATE = {
    "db_etag": None,
    "db_md5": None,
    "last_pull_ts": 0.0,
    "uploaded_media": {},
}


def _token() -> str:
    return os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip()


def blob_enabled() -> bool:
    return bool(IS_VERCEL and _token())


def _store_base_url() -> str:
    tok = _token()
    parts = tok.split("_")
    # Token format: vercel_blob_rw_<STORE_ID>_<SECRET>
    store_id = parts[3] if len(parts) >= 4 else ""
    return f"https://{store_id.lower()}.private.blob.vercel-storage.com" if store_id else ""


def _file_md5(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _put_bytes(rel_pathname: str, data: bytes, content_type: str = "application/octet-stream", timeout: float = 15.0) -> dict:
    tok = _token()
    url = f"{BLOB_API_BASE}/?pathname={BLOB_PREFIX}/{rel_pathname.lstrip('/')}"
    req = urllib.request.Request(
        url,
        data=data,
        method="PUT",
        headers={
            "Authorization": f"Bearer {tok}",
            "x-api-version": "12",
            "x-vercel-blob-access": "private",
            "x-add-random-suffix": "0",
            "x-allow-overwrite": "1",
            "x-content-type": content_type,
            "x-cache-control-max-age": "0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def pull_db(db_path: str = DB_PATH, force: bool = False, timeout: float = 10.0) -> tuple[bool, bool]:
    """Pull latest attendance.db from Vercel Blob if remote ETag changed.

    Returns (exists_in_blob, local_file_updated).
    """
    if not blob_enabled():
        return False, False

    now = time.time()
    if not force and os.path.exists(db_path) and _STATE["db_etag"] and (now - _STATE["last_pull_ts"] < 1.5):
        return True, False

    base_url = _store_base_url()
    if not base_url:
        return False, False

    headers = {
        "Authorization": f"Bearer {_token()}",
        "Cache-Control": "no-cache, no-store",
        "Pragma": "no-cache",
    }
    if os.path.exists(db_path) and _STATE["db_etag"]:
        headers["If-None-Match"] = _STATE["db_etag"]

    req = urllib.request.Request(f"{base_url}/{BLOB_PREFIX}/attendance.db", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            etag = resp.headers.get("ETag")
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            _STATE["last_pull_ts"] = now
            return True, False
        if exc.code == 404:
            return False, False
        raise

    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    tmp_path = db_path + ".pull.tmp"
    with open(tmp_path, "wb") as f:
        f.write(raw)
    for sidecar in (db_path + "-wal", db_path + "-shm"):
        if os.path.exists(sidecar):
            try:
                os.remove(sidecar)
            except OSError:
                pass
    os.replace(tmp_path, db_path)

    _STATE["db_etag"] = etag
    _STATE["db_md5"] = hashlib.md5(raw).hexdigest()
    _STATE["last_pull_ts"] = now
    return True, True


def push_db(db_path: str = DB_PATH, force: bool = False) -> bool:
    """Upload attendance.db to Vercel Blob if its bytes changed locally."""
    if not blob_enabled() or not os.path.exists(db_path):
        return False

    md5 = _file_md5(db_path)
    if not force and md5 == _STATE["db_md5"] and _STATE["db_etag"]:
        return False

    with open(db_path, "rb") as f:
        raw = f.read()

    meta = _put_bytes("attendance.db", raw, content_type="application/x-sqlite3")
    etag = meta.get("etag")
    if etag and not etag.startswith('"'):
        etag = f'"{etag}"'
    _STATE["db_etag"] = etag
    _STATE["db_md5"] = md5
    _STATE["last_pull_ts"] = time.time()
    return True


def upload_runtime_media(runtime_dir: str = RUNTIME_DIR) -> int:
    """Persist any newly created runtime face images or snapshots to Vercel Blob."""
    if not blob_enabled():
        return 0
    uploaded = 0
    for sub in ("dataset", "snapshots"):
        root_sub = os.path.join(runtime_dir, sub)
        if not os.path.isdir(root_sub):
            continue
        for r_dir, _, fns in os.walk(root_sub):
            for fname in fns:
                if fname == ".gitkeep":
                    continue
                abs_file = os.path.join(r_dir, fname)
                rel = os.path.relpath(abs_file, runtime_dir).replace("\\", "/")
                base_copy = os.path.join(BASE_DIR, rel)
                if os.path.isfile(base_copy):
                    continue
                size = os.path.getsize(abs_file)
                if _STATE["uploaded_media"].get(rel) == size:
                    continue
                mime = mimetypes.guess_type(abs_file)[0] or "image/jpeg"
                with open(abs_file, "rb") as f:
                    _put_bytes(rel, f.read(), content_type=mime)
                _STATE["uploaded_media"][rel] = size
                uploaded += 1
    return uploaded


def download_media(rel_path: str, dest_path: str) -> bool:
    """Fetch a private media file from Vercel Blob and cache it locally."""
    if not blob_enabled():
        return False
    base_url = _store_base_url()
    if not base_url:
        return False
    clean = rel_path.lstrip("/")
    req = urllib.request.Request(
        f"{base_url}/{BLOB_PREFIX}/{clean}",
        headers={
            "Authorization": f"Bearer {_token()}",
            "Cache-Control": "no-cache, no-store",
            "Pragma": "no-cache",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            raw = resp.read()
    except urllib.error.HTTPError:
        return False
    os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
    with open(dest_path, "wb") as f:
        f.write(raw)
    _STATE["uploaded_media"][clean] = len(raw)
    return True
