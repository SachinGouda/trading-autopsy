"""Core data structures for Trading Autopsy."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class Fill:
    trade_id: str
    symbol: str
    exchange: str
    side: str  # "BUY" or "SELL"
    quantity: int
    price: float
    timestamp: datetime
    order_id: str = ""
    product: str = "MIS"
    segment: str = "EQ"

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["timestamp"] = self.timestamp.isoformat()
        return d


@dataclass
class Candle:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
        }


@dataclass
class RoundTrip:
    id: int
    symbol: str
    exchange: str
    direction: str  # "LONG" or "SHORT"
    quantity: int
    entry_time: datetime
    exit_time: datetime
    entry_price: float
    exit_price: float
    gross_pnl: float
    return_pct: float
    holding_minutes: float
    entry_session: str
    is_winner: bool
    # Behavioral enrichments
    post_exit_1h_pct: Optional[float] = None
    post_exit_1d_pct: Optional[float] = None
    post_exit_5d_pct: Optional[float] = None
    left_on_table_inr: float = 0.0
    entry_range_pos: Optional[float] = None  # 0..1 within recent bar/session range
    entry_vol_ratio: Optional[float] = None  # entry bar vol / rolling avg vol
    is_fomo: bool = False
    is_revenge: bool = False
    revenge_gap_minutes: Optional[float] = None
    revenge_size_ratio: Optional[float] = None
    revenge_same_symbol: bool = False
    day_trade_number: int = 1
    tags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "exchange": self.exchange,
            "direction": self.direction,
            "quantity": self.quantity,
            "entry_time": self.entry_time.isoformat(),
            "exit_time": self.exit_time.isoformat(),
            "entry_price": round(self.entry_price, 2),
            "exit_price": round(self.exit_price, 2),
            "gross_pnl": round(self.gross_pnl, 2),
            "return_pct": round(self.return_pct, 2),
            "holding_minutes": round(self.holding_minutes, 1),
            "entry_session": self.entry_session,
            "is_winner": self.is_winner,
            "post_exit_1h_pct": _opt_round(self.post_exit_1h_pct, 2),
            "post_exit_1d_pct": _opt_round(self.post_exit_1d_pct, 2),
            "post_exit_5d_pct": _opt_round(self.post_exit_5d_pct, 2),
            "left_on_table_inr": round(self.left_on_table_inr, 2),
            "entry_range_pos": _opt_round(self.entry_range_pos, 2),
            "entry_vol_ratio": _opt_round(self.entry_vol_ratio, 2),
            "is_fomo": self.is_fomo,
            "is_revenge": self.is_revenge,
            "revenge_gap_minutes": _opt_round(self.revenge_gap_minutes, 1),
            "revenge_size_ratio": _opt_round(self.revenge_size_ratio, 2),
            "revenge_same_symbol": self.revenge_same_symbol,
            "day_trade_number": self.day_trade_number,
            "tags": self.tags,
        }


def _opt_round(val: Optional[float], digits: int) -> Optional[float]:
    return None if val is None else round(val, digits)
