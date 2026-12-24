"""Convenience runner for Trading Autopsy FastAPI app."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import uvicorn  # noqa: E402


def main() -> None:
    host = os.environ.get("AUTOPSY_HOST", "127.0.0.1")
    port = int(os.environ.get("AUTOPSY_PORT", "8000"))
    uvicorn.run("trading_autopsy.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
