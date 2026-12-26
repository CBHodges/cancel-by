"""Box adapters: a local demo folder (simulated, clearly labelled) and the live Sprites Box connector."""

import json
import os
from pathlib import Path

from . import gateway
from .box_api import BoxGatewayClient

MAX_DOWNLOAD = 10 * 1024 * 1024
EXPORT_SUBFOLDER = "cancel-by-exports"


class NotConnectedError(RuntimeError):
    """The live Box connector is not configured for this Sprite."""


class LocalBoxFolder:
    """Demo stand-in for the Box folder: reads an inbox directory, writes uploads to an outbox directory."""

    mode = "simulated"

    def __init__(self, inbox, outbox, names=None):
        self.inbox = Path(inbox)
        self.outbox = Path(outbox)
        self.names = tuple(names) if names else None

    def list_files(self):
        """Files in the watched folder as {id, name, size}; IDs are stable local references."""
        found = []
        for path in sorted(self.inbox.rglob("*")):
            rel = path.relative_to(self.inbox).as_posix()
            if path.is_file() and (self.names is None or path.name in self.names or rel in self.names):
                found.append({"id": f"local:{rel}", "name": path.name, "size": path.stat().st_size})
        return found

    def download(self, file_id):
        """Bytes of one file; refuses paths outside the inbox and files above the 10 MiB limit."""
        if not file_id.startswith("local:"):
            raise ValueError("unknown local file id")
        path = (self.inbox / file_id[len("local:"):]).resolve()
        if self.inbox.resolve() not in path.parents:
            raise ValueError("file id escapes the watched folder")
        if path.stat().st_size > MAX_DOWNLOAD:
            raise ValueError("document exceeds 10 MiB")
        return path.read_bytes()

    def upload_json(self, folder, name, record):
        """Write a JSON record (export or audit log) into the simulated Box outbox."""
        target = self.outbox / folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
        return {"id": f"local:{folder}/{name}", "simulated": True}


class SpritesBoxConnector:
    """Live Box v2 access through the Sprites Box gateway (auto-discovered); no Box credentials in process."""

    mode = "live"
    max_depth = 3

    def __init__(self, base_url=None, folder_id=None, client=None, timeout=60.0):
        self.base_url = gateway.resolve(base_url, "box")
        self.folder_id = folder_id if folder_id is not None else os.environ.get("CANCELBY_BOX_FOLDER_ID", "")
        self.api = BoxGatewayClient(self.base_url, client, timeout)
        self.sizes = {}

    def _require(self):
        if not self.base_url or not self.folder_id:
            raise NotConnectedError("Box connector is not connected")

    def _walk(self, folder_id, prefix, depth, found):
        for entry in self.api.list_items(folder_id):
            name = str(entry.get("name", ""))
            if entry.get("type") == "folder" and depth < self.max_depth and name != EXPORT_SUBFOLDER:
                self._walk(entry["id"], f"{prefix}{name}/", depth + 1, found)
            elif entry.get("type", "file") == "file" and "id" in entry:
                found.append({"id": str(entry["id"]), "name": name, "path": prefix + name,
                              "size": int(entry.get("size") or 0)})

    def list_files(self):
        """Files in the watched folder and its subfolders (paginated, size requested explicitly)."""
        self._require()
        found = []
        self._walk(self.folder_id, "", 0, found)
        self.sizes = {f["id"]: f["size"] for f in found}
        return found

    def download(self, file_id):
        """Reject by listed size first, then stream with a hard 10 MiB cap."""
        self._require()
        if self.sizes.get(str(file_id), 0) > MAX_DOWNLOAD:
            raise ValueError("document exceeds 10 MiB")
        return self.api.download(file_id, MAX_DOWNLOAD)

    def upload_json(self, folder, name, record):
        """Upload (or replace) a JSON record in a subfolder of the watched folder."""
        self._require()
        target = self.api.ensure_folder(self.folder_id, folder)
        data = json.dumps(record, indent=2, sort_keys=True).encode("utf-8")
        return {"id": self.api.upload(target, name, data), "simulated": False}
