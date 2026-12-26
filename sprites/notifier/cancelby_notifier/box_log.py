"""Box reminder-log writers: a local demo Box folder and the live Sprites Box gateway (shared Box client)."""

import json
import os
from pathlib import Path

from . import gateway
from .box_api import BoxGatewayClient
from .connector_http import TIMEOUT_SECONDS
from .errors import NotConnectedError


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
    """Uploads reminder logs through the Sprites Box gateway with the Box client shared with core."""

    simulated = False

    def __init__(self, folder_id=None, base_url=None, client=None):
        self.folder_id = folder_id or os.environ.get("CANCELBY_BOX_LOG_FOLDER_ID", "")
        self.base_url = gateway.resolve(base_url, "box")
        self.api = BoxGatewayClient(self.base_url, client, timeout=TIMEOUT_SECONDS)

    def write(self, name, record):
        """Upload (or replace) one JSON log record in the reminder-log folder; returns the Box file id."""
        if not self.base_url or not self.folder_id:
            raise NotConnectedError("box connector is not connected")
        data = json.dumps(record, indent=2, sort_keys=True).encode("utf-8")
        return self.api.upload(self.folder_id, name, data)
