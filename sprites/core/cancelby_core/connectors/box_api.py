"""Box v2 API through the Sprites Box gateway: paginated listing, capped streaming download, multipart upload.

Shapes verified live (logs/g3_live_probe.txt): `<base>/2.0/...` for the Box API and `<base>/upload/...`
for direct uploads (multipart, `attributes` part before `file`). Shared by core and the notifier.
"""

import json

import httpx

PAGE_LIMIT = 100
LIST_FIELDS = "id,name,size,sha1,modified_at"
MAX_PAGES = 200


class BoxTooLarge(ValueError):
    """The file exceeds the byte cap (listed size or streamed bytes)."""


def _conflict_id(response):
    """Existing item id from a Box 409 item_name_in_use reply (file: object, folder: list)."""
    try:
        conflicts = response.json().get("context_info", {}).get("conflicts")
    except ValueError:
        return None
    if isinstance(conflicts, list):
        conflicts = conflicts[0] if conflicts else None
    return str(conflicts["id"]) if isinstance(conflicts, dict) and "id" in conflicts else None


class BoxGatewayClient:
    """Thin Box client bound to one gateway base URL; the gateway injects the credentials."""

    def __init__(self, base_url, client=None, timeout=60.0):
        self.base_url = (base_url or "").rstrip("/")
        self._client = client
        self.timeout = timeout

    def _call(self, fn):
        client = self._client or httpx.Client(timeout=self.timeout, follow_redirects=True)
        try:
            return fn(client)
        finally:
            if client is not self._client:
                client.close()

    def list_page(self, folder_id, offset):
        """One page of folder items (raw Box JSON)."""
        url = f"{self.base_url}/2.0/folders/{folder_id}/items"
        params = {"fields": LIST_FIELDS, "offset": offset, "limit": PAGE_LIMIT}

        def go(client):
            response = client.get(url, params=params)
            response.raise_for_status()
            return response.json()
        return self._call(go)

    def list_items(self, folder_id):
        """All items in a folder, following offset pagination until total_count is reached."""
        items, offset = [], 0
        for _ in range(MAX_PAGES):
            page = self.list_page(folder_id, offset)
            entries = page.get("entries") or []
            items += entries
            offset += len(entries)
            if not entries or offset >= int(page.get("total_count", 0)):
                break
        return items

    def download(self, file_id, cap):
        """File bytes, following Box's redirect; aborts as soon as more than `cap` bytes stream in."""
        url = f"{self.base_url}/2.0/files/{file_id}/content"

        def go(client):
            with client.stream("GET", url, follow_redirects=True) as response:
                response.raise_for_status()
                declared = response.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > cap:
                    raise BoxTooLarge("document exceeds 10 MiB")
                body = bytearray()
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > cap:
                        raise BoxTooLarge("document exceeds 10 MiB")
                return bytes(body)
        return self._call(go)

    def _post_multipart(self, client, path, attributes, name, data):
        files = [("attributes", (None, json.dumps(attributes), "application/json")),
                 ("file", (name, data, "application/octet-stream"))]
        return client.post(f"{self.base_url}{path}", files=files)

    def upload(self, folder_id, name, data):
        """Create a file, or replace its content when the name already exists; returns the file id."""
        def go(client):
            response = self._post_multipart(client, "/upload/files/content",
                                            {"name": name, "parent": {"id": str(folder_id)}}, name, data)
            existing = _conflict_id(response) if response.status_code == 409 else None
            if existing:
                response = self._post_multipart(client, f"/upload/files/{existing}/content",
                                                {"name": name}, name, data)
            response.raise_for_status()
            return str(response.json()["entries"][0]["id"])
        return self._call(go)

    def ensure_folder(self, parent_id, name):
        """Id of subfolder `name` under parent, creating it when absent."""
        def go(client):
            response = client.post(f"{self.base_url}/2.0/folders",
                                   json={"name": name, "parent": {"id": str(parent_id)}})
            existing = _conflict_id(response) if response.status_code == 409 else None
            if existing:
                return existing
            response.raise_for_status()
            return str(response.json()["id"])
        return self._call(go)
