"""Dizi stüdyosunun dosya yerleri ve atomik JSON okuma/yazma."""
from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from pathlib import Path
from typing import Any


def root() -> Path:
    env = os.environ.get("JARVIS_DIZI_DIR", "").strip()
    p = Path(env) if env else Path.home() / "Videos" / "JARVIS Diziler"
    p.mkdir(parents=True, exist_ok=True)
    return p


def slug(text: str, n: int = 40) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return (t[:n].strip("-") or "dizi")


def series_dir(sid: str) -> Path:
    p = root() / sid
    p.mkdir(parents=True, exist_ok=True)
    return p


def episode_dir(sid: str, no: int) -> Path:
    p = series_dir(sid) / "bolumler" / f"B{int(no):02d}"
    p.mkdir(parents=True, exist_ok=True)
    return p


def read(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def write(path: Path, data: Any) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for _ in range(5):
        try:
            os.replace(tmp, path)
            return path
        except PermissionError:
            time.sleep(0.1)
    os.replace(tmp, path)
    return path


def list_series() -> list[dict]:
    out = []
    for d in sorted(root().iterdir()):
        b = read(d / "bible.json") if d.is_dir() else None
        if b:
            out.append({"id": d.name, "title": b.get("title", d.name), "logline": b.get("logline", ""),
                        "episodes": len(b.get("season", {}).get("episodes", [])), "updated": b.get("updated", "")})
    return out
