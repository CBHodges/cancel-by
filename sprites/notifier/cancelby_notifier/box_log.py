"""Box reminder-log writers: a local demo Box folder and the live Sprites Box connector."""

import json
import os
from pathlib import Path

from .connector_http import ConnectorTransport


class LocalBoxLog:
    """Writes reminder logs into <data_dir>/box/reminder-log/ (a simulated demo Box folder)."""

    simulated = True

    def __init__(self, root):
        self.root = Path(root)

    def write(self, name, record):
        """Write one JSON log record and return its local path."""
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / name
        path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
        return str(path)


class SpritesBoxLogConnector:
    """Uploads reminder logs through the Sprite's Box connector (unverified until connected)."""

    simulated = False

    def __init__(self, folder_id=None, base_url=None, client=None):
        self.folder_id = folder_id or os.environ.get("CANCELBY_BOX_LOG_FOLDER_ID", "")
        url = base_url if base_url is not None else os.environ.get("CANCELBY_BOX_CONNECTOR_URL")
        self.transport = ConnectorTransport(url, "box", client)

    def write(self, name, record):
        """Upload one JSON log record into the restricted reminder-log folder."""
        body = {"folder_id": self.folder_id, "name": name,
                "content": json.dumps(record, sort_keys=True)}
        result = self.transport.request("POST", "/files/content", json_body=body)
        return str((result or {}).get("id", ""))
