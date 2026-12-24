"""Export a standalone static demo site (ready for GitHub Pages / Vercel)."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from trading_autopsy.analytics import run_autopsy  # noqa: E402
from trading_autopsy.personas import PERSONA_CATALOG, generate_persona_data  # noqa: E402


def build_static_demo(out_dir: Path) -> None:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "static").mkdir(parents=True, exist_ok=True)

    reports = {}
    for p in PERSONA_CATALOG:
        fills, candles, label = generate_persona_data(p["id"])
        reports[p["id"]] = run_autopsy(fills, candles, source_label=label, source_mode="demo")

    payload = {"personas": PERSONA_CATALOG, "reports": reports}
    (out_dir / "static" / "demo_data.js").write_text(
        "window.__STATIC_DEMO_DATA__ = " + json.dumps(payload, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )

    shutil.copy2(ROOT / "static" / "styles.css", out_dir / "static" / "styles.css")
    shutil.copy2(ROOT / "static" / "app.js", out_dir / "static" / "app.js")

    html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/styles.css"', 'href="./static/styles.css"')
    html = html.replace(
        '<script src="/static/app.js"></script>',
        '<script src="./static/demo_data.js"></script>\n  <script src="./static/app.js"></script>',
    )
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    print(f"Static demo exported to: {out_dir}")


if __name__ == "__main__":
    build_static_demo(ROOT / "docs")
