"""Read photos from a Google Drive folder.

build.py uses this when site.json has "googleDrive" set to a folder link and
the environment variable GDRIVE_SERVICE_ACCOUNT holds a Google service
account key (on GitHub it's a repository secret; see README.md).

Every build fetches only the list of files. A photo is downloaded only when
it is new or has changed since the last build.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

API = "https://www.googleapis.com/drive/v3"
FOLDER = "application/vnd.google-apps.folder"
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


class DriveError(Exception):
    pass


@dataclass(frozen=True)
class DriveFile:
    id: str
    rel: PurePosixPath     # path inside the shared folder, e.g. cars/Track Day/lap.jpg
    md5: str | None        # content checksum from Google, used to spot changes
    size: int
    modified: str


def folder_id(value: str) -> str:
    """Accept a folder link (https://drive.google.com/drive/folders/...) or a bare folder id."""
    value = value.strip()
    m = re.search(r"/folders/([A-Za-z0-9_-]{10,})", value) or re.search(r"[?&]id=([A-Za-z0-9_-]{10,})", value)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{10,}", value):
        return value
    raise DriveError(f'"googleDrive" in site.json should be a Google Drive folder link, not "{value}".')


def _safe(name: str) -> str:
    # Drive allows "/" in names; it would look like an extra folder here.
    return name.replace("/", "-").strip() or "untitled"


class Drive:
    def __init__(self, service_account_json: str):
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2 import service_account

        try:
            info = json.loads(service_account_json)
        except json.JSONDecodeError:
            raise DriveError("GDRIVE_SERVICE_ACCOUNT isn't valid JSON: paste the whole key file, including the { }.")
        self.email = info.get("client_email", "the service account")
        creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
        self.session = AuthorizedSession(creds)

    def _get(self, url: str, params: dict, stream: bool = False):
        for attempt in range(6):
            r = self.session.get(url, params=params, stream=stream, timeout=180)
            busy = r.status_code in (429, 500, 502, 503, 504) or (
                r.status_code == 403 and "rateLimitExceeded" in r.text
            )
            if busy and attempt < 5:
                time.sleep(2 ** attempt)
                continue
            if r.status_code in (403, 404):
                raise DriveError(
                    f"Google Drive refused access ({r.status_code}). Make sure the folder is shared with "
                    f"{self.email} (Viewer) and that the Google Drive API is enabled for its project."
                )
            r.raise_for_status()
            return r
        raise DriveError("Google Drive kept saying it was busy; try again later.")

    def list_images(self, root: str, extensions: set[str]) -> list[DriveFile]:
        """Every image in the folder and its subfolders."""
        found: list[DriveFile] = []
        pending = [(root, PurePosixPath())]
        seen_folders = {root}
        while pending:
            parent, prefix = pending.pop()
            token = None
            while True:
                params = {
                    "q": f"'{parent}' in parents and trashed = false",
                    "fields": "nextPageToken, files(id, name, mimeType, md5Checksum, size, modifiedTime)",
                    "pageSize": 1000,
                    "supportsAllDrives": "true",
                    "includeItemsFromAllDrives": "true",
                }
                if token:
                    params["pageToken"] = token
                data = self._get(f"{API}/files", params).json()
                for f in data.get("files", []):
                    name = _safe(f["name"])
                    if name.startswith("."):
                        continue
                    mime = f.get("mimeType", "")
                    if mime == FOLDER:
                        if f["id"] not in seen_folders:
                            seen_folders.add(f["id"])
                            pending.append((f["id"], prefix / name))
                        continue
                    suffix = PurePosixPath(name).suffix.lower()
                    if suffix not in extensions:
                        continue
                    found.append(DriveFile(
                        id=f["id"],
                        rel=prefix / name,
                        md5=f.get("md5Checksum"),
                        size=int(f.get("size") or 0),
                        modified=f.get("modifiedTime", ""),
                    ))
                token = data.get("nextPageToken")
                if not token:
                    break
        return sorted(found, key=lambda d: str(d.rel).lower())

    def download(self, file: DriveFile, dest: Path) -> None:
        r = self._get(f"{API}/files/{file.id}", {"alt": "media", "supportsAllDrives": "true"}, stream=True)
        with open(dest, "wb") as out:
            for chunk in r.iter_content(1 << 20):
                out.write(chunk)
