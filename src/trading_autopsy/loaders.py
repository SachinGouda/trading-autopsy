"""Read-only Zerodha Kite CLI adapter and Zerodha Console Tradebook CSV parser."""

from __future__ import annotations

import csv
import io
import json
import subprocess
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from .models import Candle, Fill


def _parse_timestamp(raw: str) -> datetime:
    cleaned = raw.strip().replace("Z", "")
    # Strip timezone suffix like +05:30 if present so all timestamps stay naive IST
    if "+" in cleaned[10:]:
        cleaned = cleaned[: cleaned.rfind("+")]
    for fmt in (
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%Y-%m-%d",
        "%d-%m-%Y",
    ):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return datetime.fromisoformat(cleaned)


def parse_console_csv(csv_text: str) -> List[Fill]:
    """Parse a Zerodha Console Tradebook CSV (or generic trade CSV) into Fill objects."""
    # Remove UTF-8 BOM if present
    text = csv_text.lstrip("\ufeff").strip()
    if not text:
        return []

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []

    fills: List[Fill] = []
    for idx, row in enumerate(reader, start=1):
        norm = {str(k).strip().lower(): (str(v).strip() if v is not None else "") for k, v in row.items() if k}

        symbol = norm.get("symbol") or norm.get("tradingsymbol") or ""
        if not symbol:
            continue

        side_raw = (norm.get("trade_type") or norm.get("transaction_type") or norm.get("side") or "").upper()
        if side_raw in ("B", "BUY"):
            side = "BUY"
        elif side_raw in ("S", "SELL"):
            side = "SELL"
        else:
            continue

        try:
            qty = int(float(norm.get("quantity") or norm.get("qty") or "0"))
            price = float(norm.get("price") or norm.get("average_price") or "0")
        except ValueError:
            continue

        if qty <= 0 or price <= 0:
            continue

        ts_raw = (
            norm.get("order_execution_time")
            or norm.get("fill_timestamp")
            or norm.get("timestamp")
            or norm.get("trade_date")
            or ""
        )
        if not ts_raw:
            continue

        try:
            ts = _parse_timestamp(ts_raw)
        except ValueError:
            continue

        fills.append(
            Fill(
                trade_id=norm.get("trade_id") or f"CSV-{idx}",
                symbol=symbol.upper(),
                exchange=(norm.get("exchange") or "NSE").upper(),
                side=side,
                quantity=qty,
                price=price,
                timestamp=ts,
                order_id=norm.get("order_id") or "",
                product=(norm.get("product") or norm.get("series") or "EQ").upper(),
                segment=(norm.get("segment") or "EQ").upper(),
            )
        )

    fills.sort(key=lambda f: (f.timestamp, f.trade_id))
    return fills


class KiteCLIAdapter:
    """Strict read-only wrapper around the local `kite` CLI binary."""

    def __init__(self, binary: str = "kite", timeout_seconds: int = 20) -> None:
        self.binary = binary
        self.timeout_seconds = timeout_seconds

    def _run_json(self, args: List[str]) -> Tuple[bool, Any, str]:
        """Run a read-only `kite --json ...` command and return (ok, parsed_json, error_msg)."""
        cmd = [self.binary, "--json", *args]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
            )
        except FileNotFoundError:
            return False, None, "Kite CLI (`kite`) was not found on PATH."
        except subprocess.TimeoutExpired:
            return False, None, f"Kite CLI timed out running: {' '.join(args)}"
        except Exception as exc:
            return False, None, f"Failed to execute kite CLI: {exc}"

        stdout = proc.stdout.strip()
        if not stdout:
            err = proc.stderr.strip() or f"kite exited with code {proc.returncode}"
            return False, None, err

        try:
            data = json.loads(stdout)
        except json.JSONDecodeError:
            return False, None, f"Unexpected non-JSON response from kite: {stdout[:200]}"

        if isinstance(data, dict) and data.get("ok") is False and "error" in data:
            err_obj = data.get("error") or {}
            return False, data, f"{err_obj.get('type', 'Error')}: {err_obj.get('message', 'Unknown error')}"

        if proc.returncode != 0:
            return False, data, proc.stderr.strip() or f"kite exited with code {proc.returncode}"

        return True, data, ""

    def check_status(self) -> Dict[str, Any]:
        """Run `kite --json doctor` (read-only) and return safe redacted status."""
        ok, data, err = self._run_json(["doctor"])
        if isinstance(data, dict):
            api_info = data.get("api") or {}
            api_ok = bool(api_info.get("ok"))
            version = data.get("version")
            if api_ok:
                return {
                    "installed": True,
                    "connected": True,
                    "version": version,
                    "message": "Connected to Zerodha Kite (read-only).",
                }
            reason = api_info.get("reason") or "; ".join(data.get("setup") or []) or err
            return {
                "installed": True,
                "connected": False,
                "version": version,
                "message": reason or "Not logged in. Run `kite auth login` in your terminal.",
            }
        return {
            "installed": "not found" not in err.lower(),
            "connected": False,
            "version": None,
            "message": err or "Not logged in. Run `kite auth login` in your terminal.",
        }

    def fetch_holdings_count(self) -> Optional[int]:
        """Return count of equity holdings (read-only) for live session context."""
        ok, data, _ = self._run_json(["portfolio", "holdings"])
        if ok and isinstance(data, list):
            return len(data)
        return None

    def fetch_today_trades(self) -> Tuple[List[Fill], Optional[str]]:
        """Fetch today's executed trades via `kite --json orders trades`."""
        ok, data, err = self._run_json(["orders", "trades"])
        if not ok:
            return [], err
        if not isinstance(data, list):
            return [], "Unexpected trade payload format from Kite CLI."

        fills: List[Fill] = []
        for idx, item in enumerate(data, start=1):
            if not isinstance(item, dict):
                continue
            sym = str(item.get("tradingsymbol") or "").upper()
            side = str(item.get("transaction_type") or "").upper()
            qty = int(item.get("quantity") or 0)
            price = float(item.get("average_price") or item.get("price") or 0.0)
            ts_raw = str(item.get("fill_timestamp") or item.get("exchange_timestamp") or "")
            if not sym or side not in ("BUY", "SELL") or qty <= 0 or price <= 0 or not ts_raw:
                continue
            try:
                ts = _parse_timestamp(ts_raw)
            except ValueError:
                continue
            fills.append(
                Fill(
                    trade_id=str(item.get("trade_id") or f"KITE-{idx}"),
                    symbol=sym,
                    exchange=str(item.get("exchange") or "NSE").upper(),
                    side=side,
                    quantity=qty,
                    price=price,
                    timestamp=ts,
                    order_id=str(item.get("order_id") or ""),
                    product=str(item.get("product") or "MIS").upper(),
                    segment=str(item.get("exchange") or "NSE").upper(),
                )
            )
        fills.sort(key=lambda f: (f.timestamp, f.trade_id))
        return fills, None

    def resolve_instrument_token(self, exchange: str, symbol: str) -> Optional[int]:
        """Resolve `EXCHANGE:SYMBOL` to numeric instrument_token via `kite --json market resolve`."""
        ok, data, _ = self._run_json(["market", "resolve", f"{exchange}:{symbol}"])
        if not ok or not isinstance(data, dict):
            return None
        matches = data.get("matches")
        if isinstance(matches, list) and matches:
            tok = matches[0].get("instrument_token")
            return int(tok) if tok is not None else None
        tok = data.get("instrument_token")
        return int(tok) if tok is not None else None

    def fetch_candles(
        self,
        instrument_token: int,
        interval: str,
        start_dt: datetime,
        end_dt: datetime,
    ) -> List[Candle]:
        """Fetch historical OHLCV candles via `kite --json historical candles`."""
        ok, data, _ = self._run_json(
            [
                "historical",
                "candles",
                "--instrument-token",
                str(instrument_token),
                "--interval",
                interval,
                "--from",
                start_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "--to",
                end_dt.strftime("%Y-%m-%d %H:%M:%S"),
            ]
        )
        if not ok:
            return []

        raw_candles = data.get("candles") if isinstance(data, dict) else data
        if not isinstance(raw_candles, list):
            return []

        candles: List[Candle] = []
        for row in raw_candles:
            try:
                if isinstance(row, dict):
                    ts = _parse_timestamp(str(row.get("date") or row.get("timestamp")))
                    candles.append(
                        Candle(
                            timestamp=ts,
                            open=float(row["open"]),
                            high=float(row["high"]),
                            low=float(row["low"]),
                            close=float(row["close"]),
                            volume=float(row.get("volume") or 0.0),
                        )
                    )
                elif isinstance(row, list) and len(row) >= 5:
                    ts = _parse_timestamp(str(row[0]))
                    candles.append(
                        Candle(
                            timestamp=ts,
                            open=float(row[1]),
                            high=float(row[2]),
                            low=float(row[3]),
                            close=float(row[4]),
                            volume=float(row[5]) if len(row) > 5 else 0.0,
                        )
                    )
            except (KeyError, ValueError, TypeError):
                continue
        return candles

    def enrich_candles_for_fills(
        self,
        fills: List[Fill],
        max_symbols: int = 10,
    ) -> Tuple[Dict[str, List[Candle]], List[str]]:
        """Fetch historical candles for traded symbols to enable FOMO & post-exit drift."""
        if not fills:
            return {}, []

        by_sym: Dict[Tuple[str, str], List[datetime]] = {}
        for f in fills:
            by_sym.setdefault((f.exchange, f.symbol), []).append(f.timestamp)

        candles_map: Dict[str, List[Candle]] = {}
        notes: List[str] = []

        for (exch, sym), times in list(by_sym.items())[:max_symbols]:
            tok = self.resolve_instrument_token(exch, sym)
            if tok is None:
                notes.append(f"Could not resolve token for {exch}:{sym}")
                continue

            min_t = min(times) - timedelta(days=2)
            max_t = min(datetime.now(), max(times) + timedelta(days=7))
            span_days = max(1, (max_t - min_t).days)
            interval = "15minute" if span_days <= 45 else "day"

            bars = self.fetch_candles(tok, interval, min_t, max_t)
            if bars:
                candles_map[sym] = bars
            else:
                notes.append(f"No {interval} candles returned for {exch}:{sym}")
            time.sleep(0.35)

        return candles_map, notes
