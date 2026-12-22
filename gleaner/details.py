"""What a fetch knows beyond the plain transcript: wl/details/<video_id>.json.

Timed lines, description, chapters, most-replayed curve, tags, counts. Named by
video id alone, because wl_rank shifts on every regrab. A field that is absent
or null was not available from that source; an empty list means YouTube had none.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from .models import Segment

FIELDS = ("description", "chapters", "chapters_auto", "heatmap", "tags", "category",
          "view_count", "like_count")


def write_details(root: Path, video_id: str, source: str, details: dict,
                  segments: list[Segment]) -> Path:
    folder = Path(root) / "details"
    folder.mkdir(parents=True, exist_ok=True)
    data = {
        "video_id": video_id,
        "source": source,
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        **{k: details[k] for k in FIELDS if k in details},
        "segments": [[round(s.start, 2), s.text] for s in segments],
    }
    path = folder / f"{video_id}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return path
