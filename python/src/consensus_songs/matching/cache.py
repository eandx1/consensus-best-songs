"""Thread-safe JSON disk cache with incremental atomic autosaving."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any


class JsonDiskCache:
    """Thread-safe key-value JSON disk cache that atomically writes via `.tmp` + `os.replace`."""

    def __init__(self, cache_path: Path, *, autosave_every: int = 25) -> None:
        self.cache_path = cache_path
        self.autosave_every = autosave_every
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {}
        self._dirty_writes = 0
        if cache_path.exists():
            self._data = json.loads(cache_path.read_text(encoding="utf-8"))

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

    def __contains__(self, key: str) -> bool:
        with self._lock:
            return key in self._data

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, default)

    def has(self, key: str) -> bool:
        with self._lock:
            return key in self._data

    def put(self, key: str, payload: Any) -> None:
        should_save = False
        with self._lock:
            if key not in self._data or self._data[key] != payload:
                self._data[key] = payload
                self._dirty_writes += 1
                if self.autosave_every > 0 and self._dirty_writes >= self.autosave_every:
                    should_save = True
        if should_save:
            self.save()

    def put_many(self, mapping: dict[str, Any]) -> None:
        if not mapping:
            return
        should_save = False
        with self._lock:
            for key, payload in mapping.items():
                if key not in self._data or self._data[key] != payload:
                    self._data[key] = payload
                    self._dirty_writes += 1
            if self.autosave_every > 0 and self._dirty_writes >= self.autosave_every:
                should_save = True
        if should_save:
            self.save()

    def save(self) -> None:
        with self._lock:
            if self._dirty_writes == 0 and self.cache_path.exists():
                return
            snapshot = dict(self._data)
            self._dirty_writes = 0

        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.cache_path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(snapshot, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.cache_path)
