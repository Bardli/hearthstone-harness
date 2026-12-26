# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Draw the README chart from aggregate observations stored in the SVG itself."""
from datetime import date, datetime, timezone
import json
from pathlib import Path
import sys
from xml.etree import ElementTree

CHART = Path(__file__).with_name("media") / "stars.svg"


def record(path, today, count):
    if count < 0:
        raise ValueError("Invalid star count")
    rows = []
    if path.exists():
        rows = json.loads(ElementTree.parse(path).findtext("{*}metadata"))
        if rows[-1][1] == count:
            return  # No README commit for an unchanged count.
        last = date.fromisoformat(rows[-1][0])
        if today < last:
            raise ValueError("Observation precedes saved history")
        if today == last:
            rows.pop()
    rows.append([today.isoformat(), count])
    path.write_text(render(rows), encoding="utf-8")


def render(rows):
    start = date.fromisoformat(rows[0][0])
    end = date.fromisoformat(rows[-1][0])
    days = max(1, (end - start).days)
    peak = max(1, max(n for _, n in rows))
    points = [(354 + 820 * (date.fromisoformat(d) - start).days / days,
               147 - 97 * n / peak) for d, n in rows]
    x, y = points[-1]
    line = " ".join(f"{a:.1f},{b:.1f}" for a, b in points)
    count = rows[-1][1]
    right = (f'<text x="1174" y="184" text-anchor="end">{end}</text>'
             if len(rows) > 1 else
             '<text x="764" y="97" text-anchor="middle" fill="#d1e3df">首次采样，等待下一次变化</text>')
    scale = (f'<text text-anchor="end" x="1174" y="36">{peak}</text><text x="1198" y="154">0</text>'
             if len(rows) > 1 else '')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1260" height="216" viewBox="0 0 1260 216" role="img" aria-labelledby="label">
  <title id="label">GitHub Stars · {end} UTC · {count}</title>
  <metadata>{json.dumps(rows, separators=(',', ':'))}</metadata>
  <rect width="1260" height="216" rx="18" fill="#102737"/>
  <path d="M297 38V178" stroke="#42626a"/>
  <g font-family="PingFang SC,Microsoft YaHei,sans-serif" font-size="20" fill="#a9dace">
    <path d="M67 32 72 43 84 45 75 54 77 66 67 60 56 66 58 54 49 45 61 43Z" fill="#f5cf89"/>
    <text x="101" y="57" font-family="Georgia,serif" font-size="28" fill="#f5cf89">Star Trend</text>
    <text x="52" y="141" font-family="Georgia,serif" font-size="{68 if count < 100000 else 46}" fill="#fff3d9">{count:,}</text>
    <text x="54" y="181">GitHub Stars</text>
    <path d="M354 50H1174 M354 147H1174" stroke="#42626a" stroke-dasharray="4 7"/>
    <text x="354" y="184">{start}</text>
    {right}
    {scale}<polyline points="{line}" fill="none" stroke="#80d5c0" stroke-width="4" stroke-linejoin="round"/>
    <circle cx="{x:.1f}" cy="{y:.1f}" r="14" fill="#ffce7a" opacity=".16"/>
    <circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="#ffda91"/>
  </g>
</svg>
"""


if __name__ == "__main__":
    record(CHART, datetime.now(timezone.utc).date(), int(sys.argv[1]))
