"""Small JSON files that hold the tracker's memory between runs (kept in the repo's data/ folder)."""
from __future__ import annotations

import json
import os
from pathlib import Path


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.data = self.root / "data"
        self.docs = self.root / "docs"
        self.data.mkdir(parents=True, exist_ok=True)
        self.docs.mkdir(parents=True, exist_ok=True)

    def load(self, name: str, default):
        path = self.data / name
        if not path.exists():
            return default
        with path.open(encoding="utf-8") as f:
            return json.load(f)

    def save(self, name: str, value) -> None:
        path = self.data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(value, f, indent=1, ensure_ascii=False, sort_keys=True)
        os.replace(tmp, path)

    def weeks(self, kind: str) -> list[str]:
        """Dates (YYYY-MM-DD) of stored weekly digests, newest first."""
        folder = self.data / "weeks" / kind
        if not folder.exists():
            return []
        return sorted((p.stem for p in folder.glob("*.json")), reverse=True)

    def load_week(self, kind: str, date: str) -> dict:
        return self.load(f"weeks/{kind}/{date}.json", {})

    def save_week(self, kind: str, date: str, value: dict) -> None:
        self.save(f"weeks/{kind}/{date}.json", value)
