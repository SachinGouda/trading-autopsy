"""Synthetic trader personas with synchronized OHLCV candles for zero-risk demos."""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Dict, List, Tuple

from .models import Candle, Fill


NSE_UNIVERSE = [
    ("INFY", 1580.0),
    ("RELIANCE", 2940.0),
    ("TCS", 3980.0),
    ("HDFCBANK", 1640.0),
    ("ICICIBANK", 1245.0),
    ("SBIN", 835.0),
    ("TATAMOTORS", 965.0),
    ("BAJFINANCE", 7180.0),
    ("LTIM", 5640.0),
    ("BHARTIARTL", 1520.0),
]

PERSONA_CATALOG = [
    {
        "id": "revenge_trader",
        "name": "The Tilt Sprinter",
        "tagline": "Sharp morning reads — undone by oversized post-loss revenge trades after 2 PM.",
        "badge": "Revenge & Giveback",
    },
    {
        "id": "fomo_chaser",
        "name": "The Breakout Chaser",
        "tagline": "Buys straight into vertical 2.5× volume spikes; calm pullback entries are actually green.",
        "badge": "FOMO Chasing",
    },
    {
        "id": "premature_exiter",
        "name": "The Nervous Profit-Taker",
        "tagline": "High 68% win rate on paper — yet cuts winners in 25m and babysits losers for days.",
        "badge": "Sold Too Early",
    },
    {
        "id": "disciplined_swing",
        "name": "The Calm Operator",
        "tagline": "Benchmark persona: patient winners, fast stop-losses, zero tilt spirals.",
        "badge": "Healthy Benchmark",
    },
]


def _make_candle_series(
    rng: random.Random,
    base_price: float,
    anchor_time: datetime,
    entry_price: float,
    exit_time: datetime,
    exit_price: float,
    fomo_spike: bool,
    post_exit_drift_pct: float,
) -> List[Candle]:
    """Generate realistic 15m + daily synthetic candles surrounding a trade."""
    candles: List[Candle] = []
    # 12 bars leading up to entry (15m spacing)
    p = entry_price * (0.986 if fomo_spike else 0.996)
    base_vol = rng.uniform(80_000, 220_000)
    for step in range(-12, 0):
        t = anchor_time + timedelta(minutes=15 * step)
        step_ret = rng.uniform(-0.0025, 0.0025)
        o = p
        c = o * (1.0 + step_ret)
        hi = max(o, c) * (1.0 + rng.uniform(0.0005, 0.002))
        lo = min(o, c) * (1.0 - rng.uniform(0.0005, 0.002))
        candles.append(Candle(t, o, hi, lo, c, base_vol * rng.uniform(0.75, 1.25)))
        p = c

    # Entry bar
    if fomo_spike:
        o = entry_price * 0.988
        hi = entry_price * 1.001
        lo = o * 0.998
        vol = base_vol * rng.uniform(2.1, 3.1)
    else:
        o = entry_price * 0.999
        hi = entry_price * 1.005
        lo = entry_price * 0.994
        vol = base_vol * rng.uniform(0.8, 1.2)
    candles.append(Candle(anchor_time, o, hi, lo, entry_price, vol))

    # Exit bar
    candles.append(
        Candle(
            exit_time,
            exit_price * 0.999,
            exit_price * 1.003,
            exit_price * 0.997,
            exit_price,
            base_vol * rng.uniform(0.85, 1.3),
        )
    )

    # Post-exit continuation checkpoints (+1h, +1d, +5d)
    for frac, delta in [(0.35, timedelta(hours=1)), (0.70, timedelta(days=1)), (1.0, timedelta(days=5))]:
        target_p = exit_price * (1.0 + (post_exit_drift_pct * frac) / 100.0)
        candles.append(
            Candle(
                exit_time + delta,
                target_p * 0.997,
                target_p * 1.004,
                target_p * 0.995,
                target_p,
                base_vol * rng.uniform(0.9, 1.4),
            )
        )
    return candles


def generate_persona_data(persona_id: str) -> Tuple[List[Fill], Dict[str, List[Candle]], str]:
    """Return deterministic (fills, candles_by_symbol, label) for a demo persona."""
    seeds = {
        "revenge_trader": 101,
        "fomo_chaser": 202,
        "premature_exiter": 303,
        "disciplined_swing": 404,
    }
    if persona_id not in seeds:
        raise ValueError(f"Unknown persona: {persona_id}")

    rng = random.Random(seeds[persona_id])
    fills: List[Fill] = []
    candles_by_symbol: Dict[str, List[Candle]] = {}
    trade_seq = 1
    start_day = datetime(2026, 11, 2, 9, 20)  # Monday

    def add_rt(
        sym: str,
        entry_t: datetime,
        exit_t: datetime,
        qty: int,
        entry_p: float,
        ret_pct: float,
        fomo: bool = False,
        post_drift: float = 0.0,
        product: str = "MIS",
    ) -> None:
        nonlocal trade_seq
        exit_p = round(entry_p * (1.0 + ret_pct / 100.0), 2)
        fills.append(
            Fill(
                trade_id=f"T{trade_seq:04d}A",
                symbol=sym,
                exchange="NSE",
                side="BUY",
                quantity=qty,
                price=round(entry_p, 2),
                timestamp=entry_t,
                order_id=f"O{trade_seq:04d}A",
                product=product,
            )
        )
        fills.append(
            Fill(
                trade_id=f"T{trade_seq:04d}B",
                symbol=sym,
                exchange="NSE",
                side="SELL",
                quantity=qty,
                price=exit_p,
                timestamp=exit_t,
                order_id=f"O{trade_seq:04d}B",
                product=product,
            )
        )
        c_list = _make_candle_series(
            rng, entry_p, entry_t, entry_p, exit_t, exit_p, fomo_spike=fomo, post_exit_drift_pct=post_drift
        )
        candles_by_symbol.setdefault(sym, []).extend(c_list)
        trade_seq += 1

    trading_days = [start_day + timedelta(days=d) for d in range(22) if (start_day + timedelta(days=d)).weekday() < 5][:14]

    if persona_id == "revenge_trader":
        for day_idx, day in enumerate(trading_days):
            sym1, base1 = NSE_UNIVERSE[day_idx % len(NSE_UNIVERSE)]
            p1 = base1 * rng.uniform(0.97, 1.03)
            # Morning winning trade
            t1 = day.replace(hour=9, minute=30 + (day_idx % 20))
            add_rt(sym1, t1, t1 + timedelta(minutes=42), 60, p1, rng.uniform(0.9, 1.6), fomo=False, post_drift=rng.uniform(0.1, 0.7))

            # Second morning trade
            sym2, base2 = NSE_UNIVERSE[(day_idx + 3) % len(NSE_UNIVERSE)]
            p2 = base2 * rng.uniform(0.97, 1.03)
            t2 = day.replace(hour=10, minute=40)
            is_loss_day = day_idx % 2 == 0
            if is_loss_day:
                t2_exit = t2 + timedelta(minutes=30)
                add_rt(sym2, t2, t2_exit, 50, p2, rng.uniform(-1.3, -0.8), fomo=False, post_drift=-0.3)
                # Revenge trade #1 within 6 minutes with 1.8x size!
                r1 = t2_exit + timedelta(minutes=6)
                r1_exit = r1 + timedelta(minutes=22)
                add_rt(sym2, r1, r1_exit, 95, p2 * 0.992, rng.uniform(-1.8, -0.9), fomo=True, post_drift=0.4)
                # Afternoon tilt trade #4 after 14:15
                t4 = day.replace(hour=14, minute=18)
                add_rt(sym1, t4, t4 + timedelta(minutes=35), 90, p1 * 1.005, rng.uniform(-1.6, -0.7), fomo=True, post_drift=-0.2)
            else:
                add_rt(sym2, t2, t2 + timedelta(minutes=55), 55, p2, rng.uniform(0.6, 1.3), fomo=False, post_drift=0.4)
                # Afternoon mild giveback
                t3 = day.replace(hour=14, minute=25)
                add_rt(sym1, t3, t3 + timedelta(minutes=30), 60, p1 * 1.002, rng.uniform(-0.9, 0.2), fomo=False, post_drift=0.1)

        label = "Demo Persona · The Tilt Sprinter"

    elif persona_id == "fomo_chaser":
        for day_idx, day in enumerate(trading_days):
            # Calm entry (usually profitable)
            sym1, base1 = NSE_UNIVERSE[day_idx % len(NSE_UNIVERSE)]
            p1 = base1 * rng.uniform(0.98, 1.02)
            t1 = day.replace(hour=10, minute=25)
            add_rt(sym1, t1, t1 + timedelta(minutes=75), 50, p1, rng.uniform(0.7, 1.9), fomo=False, post_drift=0.5)

            # FOMO breakout chase #1 (opening rush)
            sym2, base2 = NSE_UNIVERSE[(day_idx + 2) % len(NSE_UNIVERSE)]
            p2 = base2 * rng.uniform(0.99, 1.03)
            t2 = day.replace(hour=9, minute=22 + (day_idx % 10))
            fomo_ret = rng.uniform(0.6, 1.4) if day_idx % 4 == 0 else rng.uniform(-1.9, -0.7)
            add_rt(sym2, t2, t2 + timedelta(minutes=38), 75, p2, fomo_ret, fomo=True, post_drift=-0.4)

            # FOMO chase #2 (midday spike)
            if day_idx % 2 == 0:
                sym3, base3 = NSE_UNIVERSE[(day_idx + 5) % len(NSE_UNIVERSE)]
                p3 = base3 * rng.uniform(0.98, 1.03)
                t3 = day.replace(hour=13, minute=10)
                add_rt(sym3, t3, t3 + timedelta(minutes=45), 70, p3, rng.uniform(-1.6, -0.5), fomo=True, post_drift=-0.6)

        label = "Demo Persona · The Breakout Chaser"

    elif persona_id == "premature_exiter":
        for day_idx, day in enumerate(trading_days[:12]):
            sym1, base1 = NSE_UNIVERSE[day_idx % len(NSE_UNIVERSE)]
            p1 = base1 * rng.uniform(0.96, 1.04)
            # Frequent quick small winners that keep running +3% to +5.5% after exit!
            t1 = day.replace(hour=9, minute=45)
            add_rt(
                sym1,
                t1,
                t1 + timedelta(minutes=rng.randint(18, 35)),
                80,
                p1,
                rng.uniform(0.45, 0.95),
                fomo=False,
                post_drift=rng.uniform(2.8, 5.4),
                product="CNC",
            )
            # Second quick winner
            sym2, base2 = NSE_UNIVERSE[(day_idx + 4) % len(NSE_UNIVERSE)]
            p2 = base2 * rng.uniform(0.96, 1.04)
            t2 = day.replace(hour=11, minute=10)
            if day_idx % 3 != 0:
                add_rt(
                    sym2,
                    t2,
                    t2 + timedelta(minutes=rng.randint(20, 40)),
                    75,
                    p2,
                    rng.uniform(0.4, 0.85),
                    fomo=False,
                    post_drift=rng.uniform(2.2, 4.6),
                    product="CNC",
                )
            else:
                # Painful loser held for 3-4 days hoping to recover!
                add_rt(
                    sym2,
                    t2,
                    t2 + timedelta(days=rng.randint(3, 5)),
                    85,
                    p2,
                    rng.uniform(-4.4, -2.9),
                    fomo=False,
                    post_drift=-0.5,
                    product="CNC",
                )

        label = "Demo Persona · The Nervous Profit-Taker"

    else:  # disciplined_swing
        for day_idx, day in enumerate(trading_days[:12]):
            sym1, base1 = NSE_UNIVERSE[day_idx % len(NSE_UNIVERSE)]
            p1 = base1 * rng.uniform(0.97, 1.03)
            t1 = day.replace(hour=10, minute=30)
            is_win = day_idx % 2 == 0 or day_idx % 5 == 0
            if is_win:
                # Holds winners patiently (1–3 days), captures most of the move
                add_rt(
                    sym1,
                    t1,
                    t1 + timedelta(hours=rng.randint(24, 52)),
                    65,
                    p1,
                    rng.uniform(2.1, 3.8),
                    fomo=False,
                    post_drift=rng.uniform(-0.4, 0.6),
                    product="CNC",
                )
            else:
                # Cuts losers swiftly in 35–60 mins at tight stop-loss
                add_rt(
                    sym1,
                    t1,
                    t1 + timedelta(minutes=rng.randint(35, 65)),
                    65,
                    p1,
                    rng.uniform(-1.1, -0.65),
                    fomo=False,
                    post_drift=-0.8,
                    product="CNC",
                )
            # Occasional second disciplined trade
            if day_idx % 3 == 0:
                sym2, base2 = NSE_UNIVERSE[(day_idx + 6) % len(NSE_UNIVERSE)]
                p2 = base2 * rng.uniform(0.97, 1.03)
                t2 = day.replace(hour=11, minute=45)
                add_rt(
                    sym2,
                    t2,
                    t2 + timedelta(hours=26),
                    55,
                    p2,
                    rng.uniform(1.5, 2.7),
                    fomo=False,
                    post_drift=0.3,
                    product="CNC",
                )

        label = "Demo Persona · The Calm Operator"

    # Sort candles per symbol
    for sym in candles_by_symbol:
        candles_by_symbol[sym].sort(key=lambda c: c.timestamp)

    return fills, candles_by_symbol, label
