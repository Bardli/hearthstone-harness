# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Validate a user-supplied card catalog. No downloading or repository assets."""
import gzip
import json
import re
import zlib
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

CATALOG = Path(__file__).resolve().parents[2] / "local" / "card-rules.zh.json.gz"
MAX_BYTES = 64 * 1024 * 1024


def _plain(value):
    if not isinstance(value, str):
        raise ValueError("expected a string for the card name or effect")
    # Strip display markup, keeping numeric placeholders used by the harness.
    return " ".join(re.sub(r"<[^<>]{1,100}>", "", value).replace("[x]", "").split())


def _read(source):
    opener = gzip.open if source.suffix.lower() == ".gz" else open
    try:
        with opener(source, "rb") as f:
            raw = f.read(MAX_BYTES + 1)
    except (EOFError, gzip.BadGzipFile, zlib.error) as exc:
        raise ValueError("invalid gzip card file") from exc
    if len(raw) > MAX_BYTES:
        raise ValueError("card file exceeds 64 MiB uncompressed")
    data = json.loads(raw.decode("utf-8-sig"))
    if isinstance(data, list):
        cards = {}
        for item in data:
            if not isinstance(item, dict):
                raise ValueError("each card must be an object")
            cid = item.get("id")
            if not isinstance(cid, str) or cid in cards:
                raise ValueError("missing or duplicate card ID")
            # Some entries have only a formatting marker for a display name.
            name = _plain(item.get("name"))
            cards[cid] = [name or cid, _plain(item.get("text", ""))]
        data = cards
    if not isinstance(data, dict) or not data:
        raise ValueError("expected a nonempty card list or mapping")
    for cid, pair in data.items():
        if not (cid.strip() and isinstance(pair, list) and len(pair) == 2
                and all(isinstance(v, str) for v in pair) and pair[0].strip()):
            raise ValueError("expected card ID and [name, text] strings")
    return data


@lru_cache(maxsize=1)
def rules():
    if not CATALOG.exists():
        return {}
    return _read(CATALOG)


def require_rules():
    if not rules():
        raise ValueError("missing local card data: ./hs import-cards PATH")


def import_cards(source):
    data = _read(source)
    target = CATALOG
    if target.parent.is_symlink():
        raise ValueError("local/ must not be a symlink")
    target.parent.mkdir(mode=0o700, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        path.replace(target)
    finally:
        path.unlink(missing_ok=True)
    rules.cache_clear()
    return len(data)
