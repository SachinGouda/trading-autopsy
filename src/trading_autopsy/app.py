"""FastAPI application for Trading Autopsy."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .analytics import run_autopsy
from .loaders import KiteCLIAdapter, parse_console_csv
from .personas import PERSONA_CATALOG, generate_persona_data

BASE_DIR = Path(__file__).resolve().parents[2]
STATIC_DIR = BASE_DIR / "static"
SAMPLE_CSV_PATH = BASE_DIR / "sample_data" / "sample_console_tradebook.csv"

app = FastAPI(
    title="Trading Autopsy",
    description="Read-only Behavioral Bias Detector for Zerodha Kite CLI",
    version="0.1.0",
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"ok": True, "mode": "read-only", "version": "0.1.0"}


@app.get("/api/personas")
def list_personas() -> Dict[str, Any]:
    return {"personas": PERSONA_CATALOG}


@app.get("/api/autopsy/demo/{persona_id}")
def autopsy_demo(persona_id: str) -> Dict[str, Any]:
    try:
        fills, candles, label = generate_persona_data(persona_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return run_autopsy(fills, candles, source_label=label, source_mode="demo")


@app.get("/api/kite/status")
def kite_status() -> Dict[str, Any]:
    adapter = KiteCLIAdapter()
    return adapter.check_status()


@app.post("/api/autopsy/kite")
def autopsy_kite(enrich_candles: bool = True) -> Dict[str, Any]:
    adapter = KiteCLIAdapter()
    fills, err = adapter.fetch_today_trades()
    if err:
        status_code = 503 if ("missingsession" in err.lower() or "not logged in" in err.lower() or "token" in err.lower()) else 502
        raise HTTPException(status_code=status_code, detail=err)

    candles = {}
    notes = []
    if enrich_candles and fills:
        candles, notes = adapter.enrich_candles_for_fills(fills)

    report = run_autopsy(
        fills,
        candles,
        source_label="Live Kite CLI · Today's Session (Read-Only)",
        source_mode="kite_live",
    )
    if not report.get("has_round_trips") and len(fills) == 0:
        holdings_cnt = adapter.fetch_holdings_count()
        extra = f" (Connected to your live Kite account — {holdings_cnt} equity holdings detected.) " if holdings_cnt is not None else " (Connected to your live Kite account.) "
        report["message"] = (
            "0 executed trades found for today's session."
            + extra
            + "Kite's `orders trades` API only returns today's trades — to autopsy multi-month history, "
            + "export your Tradebook CSV from Zerodha Console and upload it in the Console CSV tab "
            + "with live `kite historical candles` enrichment enabled."
        )
    report["enrichment_notes"] = notes
    return report


@app.post("/api/autopsy/csv")
async def autopsy_csv(
    file: UploadFile = File(...),
    enrich_with_kite: bool = Form(default=False),
) -> Dict[str, Any]:
    raw_bytes = await file.read()
    if len(raw_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="CSV file too large (max 10 MB).")

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")

    fills = parse_console_csv(text)
    if not fills:
        raise HTTPException(
            status_code=400,
            detail="No valid trades found. Upload a Zerodha Console Tradebook CSV with symbol, trade_type, quantity, price, and order_execution_time.",
        )

    candles = {}
    notes = []
    if enrich_with_kite:
        adapter = KiteCLIAdapter()
        status = adapter.check_status()
        if status.get("connected"):
            candles, notes = adapter.enrich_candles_for_fills(fills)
        else:
            notes.append("Kite CLI not connected — skipped historical candle enrichment (revenge & session analysis still ran).")

    report = run_autopsy(
        fills,
        candles,
        source_label=f"Console Tradebook · {file.filename or 'Uploaded CSV'}",
        source_mode="csv",
    )
    report["enrichment_notes"] = notes
    return report


@app.post("/api/autopsy/sample-csv")
def autopsy_sample_csv(enrich_with_kite: bool = False) -> Dict[str, Any]:
    if not SAMPLE_CSV_PATH.exists():
        raise HTTPException(status_code=404, detail="Sample CSV not found.")
    text = SAMPLE_CSV_PATH.read_text(encoding="utf-8")
    fills = parse_console_csv(text)
    candles = {}
    notes = []
    if enrich_with_kite:
        adapter = KiteCLIAdapter()
        if adapter.check_status().get("connected"):
            candles, notes = adapter.enrich_candles_for_fills(fills)
    report = run_autopsy(
        fills,
        candles,
        source_label="Zerodha Console CSV · Sample Tradebook",
        source_mode="csv",
    )
    report["enrichment_notes"] = notes
    return report
