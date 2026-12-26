"""Box adapters: a local demo folder (simulated, clearly labelled) and the live Sprites Box connector."""

import json
import os
from pathlib import Path

import httpx

MAX_DOWNLOAD = 10 * 1024 * 1024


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
    """Live Box access through the connector endpoint the Sprite exposes; no Box credentials in process."""

    mode = "live"

    def __init__(self, base_url=None, folder_id=None, client=None, timeout=60.0):
        self.base_url = base_url if base_url is not None else os.environ.get("CANCELBY_BOX_CONNECTOR_URL")
        self.folder_id = folder_id if folder_id is not None else os.environ.get("CANCELBY_BOX_FOLDER_ID")
        self.client = client
        self.timeout = timeout

    def _http(self):
        if not self.base_url or not self.folder_id:
            raise NotConnectedError("Box connector is not connected")
        return self.client or httpx.Client(timeout=self.timeout)

    def list_files(self):
        """List the watched folder via the connector."""
        response = self._http().get(f"{self.base_url.rstrip('/')}/folders/{self.folder_id}/items")
        response.raise_for_status()
        return [{"id": e["id"], "name": e["name"], "size": e["size"]} for e in response.json()["entries"]]

    def download(self, file_id):
        """Download bytes via the connector, bounded to 10 MiB."""
        response = self._http().get(f"{self.base_url.rstrip('/')}/files/{file_id}/content")
        response.raise_for_status()
        if len(response.content) > MAX_DOWNLOAD:
            raise ValueError("document exceeds 10 MiB")
        return response.content

    def upload_json(self, folder, name, record):
        """Upload a JSON record into a subfolder via the connector."""
        response = self._http().post(f"{self.base_url.rstrip('/')}/folders/{self.folder_id}/upload",
                                     json={"folder": folder, "name": name, "record": record})
        response.raise_for_status()
        return {"id": response.json()["id"], "simulated": False}
