"""Synthesized briefing audio cache: bounded in-memory LRU plus an on-disk copy so restarts never re-bill TTS."""

import hashlib
import os
import threading
from collections import OrderedDict
from pathlib import Path

MEMORY_ENTRIES = 16
DISK_ENTRIES = 64
SUFFIX = ".mp3"


def cache_key(text, model=""):
    """SHA-256 hex of the TTS model and briefing text (a new voice model never reuses old audio)."""
    return hashlib.sha256(f"{model}\x00{text}".encode("utf-8")).hexdigest()


class BriefingAudioCache:
    """MP3 bytes by cache key: memory first, then `<dir>/<sha256>.mp3`; both tiers are size-bounded."""

    def __init__(self, directory, memory_entries=MEMORY_ENTRIES, disk_entries=DISK_ENTRIES):
        self.directory, self.memory_entries, self.disk_entries = Path(directory), memory_entries, disk_entries
        self.memory = OrderedDict()
        self._lock = threading.Lock()

    def _path(self, key):
        if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
            raise ValueError("cache key must be a lower-case SHA-256 hex digest")
        return self.directory / f"{key}{SUFFIX}"

    def _remember(self, key, audio):
        self.memory[key] = audio
        self.memory.move_to_end(key)
        while len(self.memory) > self.memory_entries:
            self.memory.popitem(last=False)

    def get(self, key):
        """Cached bytes for `key`, or None (a disk hit is promoted into memory)."""
        with self._lock:
            if key in self.memory:
                self.memory.move_to_end(key)
                return self.memory[key]
            try:
                audio = self._path(key).read_bytes()
            except OSError:
                return None
            if not audio:
                return None
            self._remember(key, audio)
            return audio

    def put(self, key, audio):
        """Store bytes in memory and atomically on disk (disk failures never break playback)."""
        if not audio:
            return
        with self._lock:
            self._remember(key, audio)
            path = self._path(key)
            try:
                self.directory.mkdir(parents=True, exist_ok=True)
                temp = path.with_suffix(".tmp")
                temp.write_bytes(audio)
                os.replace(temp, path)
                self._trim_disk()
            except OSError:
                return

    def _trim_disk(self):
        files = sorted(self.directory.glob(f"*{SUFFIX}"), key=lambda p: p.stat().st_mtime)
        for stale in files[:max(0, len(files) - self.disk_entries)]:
            stale.unlink(missing_ok=True)
