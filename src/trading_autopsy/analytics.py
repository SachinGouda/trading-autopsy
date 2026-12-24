"""Behavioral bias detection and trade autopsy analytics engine."""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime, timedelta
from statistics import mean, median
from typing import Any, Deque, Dict, List, Optional, Tuple

from .models import Candle, Fill, RoundTrip


SESSION_BUCKETS = [
    ("09:15–10:15", "Opening Bell", 9 * 60 + 15, 10 * 60 + 15),
    ("10:15–12:00", "Mid-Morning", 10 * 60 + 15, 12 * 60),
    ("12:00–14:00", "Midday Chop", 12 * 60, 14 * 60),
    ("14:00–15:30", "Closing Rush", 14 * 60, 15 * 60 + 35),
]


def classify_session(ts: datetime) -> str:
    mins = ts.hour * 60 + ts.minute
    for key, _label, start, end in SESSION_BUCKETS:
        if start <= mins < end:
            return key
    if mins < 9 * 60 + 15:
        return "09:15–10:15"
    return "14:00–15:30"


def match_round_trips(fills: List[Fill]) -> Tuple[List[RoundTrip], int]:
    """FIFO-match fills into completed round-trip trades (supports long & short)."""
    ordered = sorted(fills, key=lambda f: (f.timestamp, f.trade_id))
    # Per-symbol inventory: deque of [side, qty, price, timestamp]
    open_lots: Dict[Tuple[str, str], Deque[List[Any]]] = defaultdict(deque)
    round_trips: List[RoundTrip] = []
    rt_id = 1

    for fill in ordered:
        key = (fill.exchange.upper(), fill.symbol.upper())
        lots = open_lots[key]
        rem_qty = fill.quantity

        while rem_qty > 0 and lots and lots[0][0] != fill.side:
            lot_side, lot_qty, lot_price, lot_ts = lots[0]
            matched = min(rem_qty, lot_qty)
            if lot_side == "BUY":
                direction = "LONG"
                gross_pnl = (fill.price - lot_price) * matched
                ret_pct = ((fill.price - lot_price) / lot_price) * 100.0 if lot_price else 0.0
            else:
                direction = "SHORT"
                gross_pnl = (lot_price - fill.price) * matched
                ret_pct = ((lot_price - fill.price) / lot_price) * 100.0 if lot_price else 0.0

            hold_mins = max(0.0, (fill.timestamp - lot_ts).total_seconds() / 60.0)
            round_trips.append(
                RoundTrip(
                    id=rt_id,
                    symbol=fill.symbol.upper(),
                    exchange=fill.exchange.upper(),
                    direction=direction,
                    quantity=matched,
                    entry_time=lot_ts,
                    exit_time=fill.timestamp,
                    entry_price=lot_price,
                    exit_price=fill.price,
                    gross_pnl=gross_pnl,
                    return_pct=ret_pct,
                    holding_minutes=hold_mins,
                    entry_session=classify_session(lot_ts),
                    is_winner=gross_pnl > 0,
                )
            )
            rt_id += 1
            rem_qty -= matched
            if matched == lot_qty:
                lots.popleft()
            else:
                lots[0][1] -= matched

        if rem_qty > 0:
            lots.append([fill.side, rem_qty, fill.price, fill.timestamp])

    open_count = sum(1 for lots in open_lots.values() if lots)
    round_trips.sort(key=lambda r: (r.exit_time, r.id))
    return round_trips, open_count


def _find_candle_at_or_after(candles: List[Candle], target: datetime) -> Optional[Candle]:
    for c in candles:
        if c.timestamp >= target:
            return c
    return None


def _find_entry_candle_index(candles: List[Candle], entry_time: datetime) -> Optional[int]:
    if not candles:
        return None
    best_idx = None
    best_diff = timedelta(days=3650)
    for i, c in enumerate(candles):
        diff = abs(c.timestamp - entry_time)
        if diff <= best_diff:
            best_diff = diff
            best_idx = i
        elif c.timestamp > entry_time:
            break
    if best_idx is not None and best_diff <= timedelta(days=2):
        return best_idx
    return None


def enrich_with_candles(
    round_trips: List[RoundTrip],
    candles_by_symbol: Dict[str, List[Candle]],
) -> None:
    """Attach post-exit price drift and entry FOMO signals from OHLCV candles."""
    normalized = {k.upper(): sorted(v, key=lambda c: c.timestamp) for k, v in candles_by_symbol.items()}

    for rt in round_trips:
        candles = normalized.get(rt.symbol) or normalized.get(f"{rt.exchange}:{rt.symbol}")
        if not candles:
            continue

        sign = 1.0 if rt.direction == "LONG" else -1.0

        # Post-exit drift at +1h, +1d, +5d
        for attr, delta in [
            ("post_exit_1h_pct", timedelta(hours=1)),
            ("post_exit_1d_pct", timedelta(days=1)),
            ("post_exit_5d_pct", timedelta(days=5)),
        ]:
            future_c = _find_candle_at_or_after(candles, rt.exit_time + delta)
            if future_c and rt.exit_price > 0:
                move_pct = sign * ((future_c.close - rt.exit_price) / rt.exit_price) * 100.0
                setattr(rt, attr, move_pct)

        # Money left on the table for winners (best of +1h/+1d/+5d favorable continuation)
        if rt.is_winner:
            continuations = [
                p for p in (rt.post_exit_1h_pct, rt.post_exit_1d_pct, rt.post_exit_5d_pct) if p is not None and p > 0
            ]
            if continuations:
                best_extra_pct = max(continuations)
                rt.left_on_table_inr = (best_extra_pct / 100.0) * rt.exit_price * rt.quantity
                if best_extra_pct >= 1.8:
                    rt.tags.append("Sold Too Early")

        # Entry FOMO detection: entry near top of recent 10-bar range + volume spike
        idx = _find_entry_candle_index(candles, rt.entry_time)
        if idx is not None:
            window = candles[max(0, idx - 10) : idx + 1]
            if len(window) >= 3:
                hi = max(c.high for c in window)
                lo = min(c.low for c in window)
                if hi > lo:
                    raw_pos = (rt.entry_price - lo) / (hi - lo)
                    # For LONG, chasing means buying near the top; for SHORT, selling near the bottom
                    rt.entry_range_pos = raw_pos if rt.direction == "LONG" else (1.0 - raw_pos)
                prev_vols = [c.volume for c in window[:-1] if c.volume > 0]
                curr_vol = window[-1].volume
                if prev_vols and curr_vol > 0:
                    avg_vol = mean(prev_vols)
                    if avg_vol > 0:
                        rt.entry_vol_ratio = curr_vol / avg_vol

                if (
                    rt.entry_range_pos is not None
                    and rt.entry_range_pos >= 0.80
                    and rt.entry_vol_ratio is not None
                    and rt.entry_vol_ratio >= 1.6
                ):
                    rt.is_fomo = True
                    rt.tags.append("FOMO Chase")


def detect_revenge_and_overtrading(round_trips: List[RoundTrip]) -> None:
    """Flag revenge trades and daily trade sequence numbers."""
    by_entry = sorted(round_trips, key=lambda r: (r.entry_time, r.id))
    day_counts: Dict[str, int] = defaultdict(int)
    closed_losses: List[RoundTrip] = []

    for rt in by_entry:
        day_key = rt.entry_time.strftime("%Y-%m-%d")
        day_counts[day_key] += 1
        rt.day_trade_number = day_counts[day_key]

        # Find most recent closed loss prior to this entry
        recent_losses = [
            prev
            for prev in closed_losses
            if prev.exit_time <= rt.entry_time
            and (rt.entry_time - prev.exit_time) <= timedelta(minutes=20)
        ]
        if recent_losses:
            last_loss = max(recent_losses, key=lambda p: p.exit_time)
            gap_mins = (rt.entry_time - last_loss.exit_time).total_seconds() / 60.0
            prev_notional = max(1.0, last_loss.entry_price * last_loss.quantity)
            curr_notional = rt.entry_price * rt.quantity
            size_ratio = curr_notional / prev_notional
            same_sym = rt.symbol == last_loss.symbol

            # Revenge criteria: quick re-entry after loss with upsized bet OR same-symbol quick re-fire
            if (gap_mins <= 15.0 and size_ratio >= 1.25) or (gap_mins <= 10.0 and same_sym):
                rt.is_revenge = True
                rt.revenge_gap_minutes = gap_mins
                rt.revenge_size_ratio = size_ratio
                rt.revenge_same_symbol = same_sym
                rt.tags.append("Revenge Trade")

        if not rt.is_winner:
            closed_losses.append(rt)


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> int:
    return int(round(max(lo, min(hi, val))))


def _severity(score: int) -> str:
    if score >= 65:
        return "high"
    if score >= 35:
        return "medium"
    return "low"


def _fmt_inr(val: float) -> str:
    sign = "-" if val < 0 else ""
    abs_v = abs(val)
    if abs_v >= 100000:
        return f"{sign}₹{abs_v / 100000:.2f}L"
    return f"{sign}₹{abs_v:,.0f}"


def _fmt_duration(mins: float) -> str:
    if mins < 60:
        return f"{mins:.0f}m"
    if mins < 60 * 24:
        return f"{mins / 60:.1f}h"
    return f"{mins / (60 * 24):.1f}d"


def run_autopsy(
    fills: List[Fill],
    candles_by_symbol: Optional[Dict[str, List[Candle]]] = None,
    source_label: str = "Local Session",
    source_mode: str = "demo",
) -> Dict[str, Any]:
    """Execute full behavioral trade autopsy and return JSON-serializable report."""
    round_trips, open_positions = match_round_trips(fills)
    candles_by_symbol = candles_by_symbol or {}

    if round_trips:
        enrich_with_candles(round_trips, candles_by_symbol)
        detect_revenge_and_overtrading(round_trips)

    total_rt = len(round_trips)
    if total_rt == 0:
        return {
            "source_label": source_label,
            "source_mode": source_mode,
            "has_round_trips": False,
            "open_positions_count": open_positions,
            "total_fills": len(fills),
            "message": (
                "No completed round-trip trades (BUY + SELL pairs) found in this dataset yet. "
                "Open positions or one-sided delivery buys cannot be autopsied until closed — "
                "try uploading a multi-month Zerodha Console Tradebook CSV or exploring a Demo Persona."
            ),
            "fills_preview": [f.to_dict() for f in fills[:20]],
        }

    winners = [r for r in round_trips if r.is_winner]
    losers = [r for r in round_trips if not r.is_winner]
    gross_pnl = sum(r.gross_pnl for r in round_trips)
    win_rate = (len(winners) / total_rt) * 100.0
    total_wins_inr = sum(r.gross_pnl for r in winners)
    total_losses_inr = abs(sum(r.gross_pnl for r in losers))
    profit_factor = (total_wins_inr / total_losses_inr) if total_losses_inr > 0 else (9.99 if total_wins_inr > 0 else 0.0)
    avg_win = mean([r.gross_pnl for r in winners]) if winners else 0.0
    avg_loss = mean([r.gross_pnl for r in losers]) if losers else 0.0
    avg_win_hold = mean([r.holding_minutes for r in winners]) if winners else 0.0
    avg_loss_hold = mean([r.holding_minutes for r in losers]) if losers else 0.0
    total_turnover = sum((r.entry_price + r.exit_price) * r.quantity for r in round_trips)

    # --- Bias 1: Disposition Effect (Sold Too Early / Held Losers Too Long) ---
    hold_ratio = (avg_loss_hold / avg_win_hold) if avg_win_hold > 0 else 1.0
    total_left_on_table = sum(r.left_on_table_inr for r in winners)
    sold_early_trades = [r for r in winners if "Sold Too Early" in r.tags]
    win_post_1d = [r.post_exit_1d_pct for r in winners if r.post_exit_1d_pct is not None]
    avg_win_post_1d = mean(win_post_1d) if win_post_1d else 0.0
    disp_score = _clamp(
        (max(0.0, hold_ratio - 0.8) * 28.0)
        + (len(sold_early_trades) / max(1, len(winners)) * 45.0)
        + (max(0.0, avg_win_post_1d) * 8.0)
    )

    # --- Bias 2: Revenge Trading ---
    revenge_trades = [r for r in round_trips if r.is_revenge]
    revenge_pnl = sum(r.gross_pnl for r in revenge_trades)
    revenge_rate = (len(revenge_trades) / total_rt) * 100.0
    revenge_score = _clamp(revenge_rate * 4.2 + (25.0 if revenge_pnl < 0 and len(revenge_trades) >= 2 else 0.0))

    # --- Bias 3: FOMO Entry Chasing ---
    fomo_trades = [r for r in round_trips if r.is_fomo]
    calm_trades = [r for r in round_trips if not r.is_fomo]
    fomo_pnl = sum(r.gross_pnl for r in fomo_trades)
    calm_pnl = sum(r.gross_pnl for r in calm_trades)
    fomo_win_rate = (sum(1 for r in fomo_trades if r.is_winner) / len(fomo_trades) * 100.0) if fomo_trades else 0.0
    calm_win_rate = (sum(1 for r in calm_trades if r.is_winner) / len(calm_trades) * 100.0) if calm_trades else 0.0
    fomo_rate = (len(fomo_trades) / total_rt) * 100.0
    fomo_score = _clamp(fomo_rate * 3.0 + (22.0 if fomo_trades and fomo_pnl < 0 else 0.0))

    # --- Bias 4: Time-of-Day / Session Giveback ---
    session_stats = []
    for key, label, _, _ in SESSION_BUCKETS:
        bucket_rts = [r for r in round_trips if r.entry_session == key]
        b_pnl = sum(r.gross_pnl for r in bucket_rts)
        b_wr = (sum(1 for r in bucket_rts if r.is_winner) / len(bucket_rts) * 100.0) if bucket_rts else 0.0
        session_stats.append(
            {
                "window": key,
                "label": label,
                "trades": len(bucket_rts),
                "pnl": round(b_pnl, 2),
                "win_rate": round(b_wr, 1),
            }
        )
    positive_sessions_pnl = sum(s["pnl"] for s in session_stats if s["pnl"] > 0)
    worst_session = min(session_stats, key=lambda s: s["pnl"])
    best_session = max(session_stats, key=lambda s: s["pnl"])
    giveback_pct = (
        min(150.0, abs(worst_session["pnl"]) / positive_sessions_pnl * 100.0)
        if positive_sessions_pnl > 0 and worst_session["pnl"] < 0
        else 0.0
    )
    tod_score = _clamp(giveback_pct * 0.85 if worst_session["trades"] >= 2 else 10.0)

    # --- Bias 5: Overtrading / Tilt Fatigue ---
    trades_per_day: Dict[str, List[RoundTrip]] = defaultdict(list)
    for r in round_trips:
        trades_per_day[r.entry_time.strftime("%Y-%m-%d")].append(r)
    day_counts = [len(v) for v in trades_per_day.values()]
    med_daily = median(day_counts) if day_counts else 1.0
    late_day_trades = [r for r in round_trips if r.day_trade_number >= 4]
    early_day_trades = [r for r in round_trips if r.day_trade_number <= 3]
    late_day_pnl = sum(r.gross_pnl for r in late_day_trades)
    early_day_pnl = sum(r.gross_pnl for r in early_day_trades)
    overtrade_score = _clamp(
        (len(late_day_trades) / total_rt * 70.0) + (28.0 if late_day_trades and late_day_pnl < 0 else 0.0)
    )

    # --- Behavioral DNA Scores (higher = healthier!) ---
    dna_scores = {
        "Discipline": _clamp(100 - (revenge_score * 0.65 + overtrade_score * 0.35)),
        "Patience": _clamp(100 - disp_score),
        "Entry Timing": _clamp(100 - fomo_score),
        "Risk Control": _clamp(min(100.0, profit_factor * 42.0) if total_losses_inr > 0 else 85.0),
        "Consistency": _clamp(100 - tod_score * 0.85),
    }
    overall_health = int(round(mean(dna_scores.values())))

    # --- Archetype classification ---
    bias_rankings = [
        ("revenge", revenge_score, "The Tilt Sprinter", "Sharp early reads — undone by rapid post-loss revenge sizing."),
        ("fomo", fomo_score, "The Breakout Chaser", "Drawn to green candles and volume spikes right as momentum exhausts."),
        ("disposition", disp_score, "The Nervous Profit-Taker", "High win rate on paper, but cuts winners early and babysits losers."),
        ("overtrade", overtrade_score, "The Volume Junkie", "First 3 trades of the day work; trade #4+ leaks edge."),
        ("tod", tod_score, "The Afternoon Donor", "Builds gains early in the session and donates them back later."),
    ]
    top_bias_key, top_bias_score, arch_name, arch_sub = max(bias_rankings, key=lambda x: x[1])
    if top_bias_score < 32 and profit_factor >= 1.4:
        arch_name = "The Calm Operator"
        arch_sub = "Consistent sizing, patient winners, and low emotional leakage across sessions."
        top_bias_key = "calm"

    # --- Counterfactual Equity Curve ("Real vs Without Revenge & FOMO") ---
    ordered_exit = sorted(round_trips, key=lambda r: (r.exit_time, r.id))
    cum_real = 0.0
    cum_clean = 0.0
    equity_curve = []
    for idx, r in enumerate(ordered_exit, start=1):
        cum_real += r.gross_pnl
        if not r.is_revenge and not r.is_fomo:
            cum_clean += r.gross_pnl
        equity_curve.append(
            {
                "trade_num": idx,
                "label": f"#{idx} {r.symbol}",
                "date": r.exit_time.strftime("%d %b %H:%M"),
                "real_pnl": round(cum_real, 2),
                "clean_pnl": round(cum_clean, 2),
                "flagged": r.is_revenge or r.is_fomo,
            }
        )
    behavior_tax_inr = max(0.0, cum_clean - cum_real)

    # --- Post-Exit Drift Curve ---
    def _avg_attr(items: List[RoundTrip], attr: str) -> Optional[float]:
        vals = [getattr(x, attr) for x in items if getattr(x, attr) is not None]
        return round(mean(vals), 2) if vals else None

    post_exit_drift = {
        "labels": ["At Exit", "+1 Hour", "+1 Day", "+5 Days"],
        "winners": [
            0.0,
            _avg_attr(winners, "post_exit_1h_pct"),
            _avg_attr(winners, "post_exit_1d_pct"),
            _avg_attr(winners, "post_exit_5d_pct"),
        ],
        "losers": [
            0.0,
            _avg_attr(losers, "post_exit_1h_pct"),
            _avg_attr(losers, "post_exit_1d_pct"),
            _avg_attr(losers, "post_exit_5d_pct"),
        ],
    }

    # --- Diagnostic Bias Cards (strictly observational, zero advice) ---
    biases = [
        {
            "id": "disposition",
            "title": "Disposition Effect (Sold Too Early)",
            "severity": _severity(disp_score),
            "score": disp_score,
            "headline_metric": f"{hold_ratio:.1f}× longer on losers" if avg_win_hold > 0 else "N/A",
            "rupee_impact": round(-total_left_on_table, 2),
            "verdict": (
                f"Losers were held for {_fmt_duration(avg_loss_hold)} on average vs. {_fmt_duration(avg_win_hold)} for winners. "
                f"{len(sold_early_trades)} winning trades continued ≥1.8% after exit (~{_fmt_inr(total_left_on_table)} post-exit drift)."
            ),
            "observation_note": (
                f"Observed across {len(winners)} winning and {len(losers)} losing round-trips; "
                f"average +1d post-exit move on winners was {avg_win_post_1d:+.2f}%."
            ),
        },
        {
            "id": "revenge",
            "title": "Revenge Trading Detector",
            "severity": _severity(revenge_score),
            "score": revenge_score,
            "headline_metric": f"{len(revenge_trades)} revenge trades ({_fmt_inr(revenge_pnl)})",
            "rupee_impact": round(revenge_pnl, 2),
            "verdict": (
                f"Detected {len(revenge_trades)} rapid re-entries within 15m of a closed loss (upsized ≥1.25× or same symbol within 10m). "
                f"Net P&L on flagged trades: {_fmt_inr(revenge_pnl)}."
                if revenge_trades
                else "Zero rapid post-loss re-entry sequences detected in this dataset."
            ),
            "observation_note": (
                f"Flagged trades represent {revenge_rate:.1f}% of all {total_rt} completed round-trips "
                f"({total_rt - len(revenge_trades)} non-flagged trades)."
            ),
        },
        {
            "id": "fomo",
            "title": "FOMO Entry Chaser",
            "severity": _severity(fomo_score),
            "score": fomo_score,
            "headline_metric": f"{len(fomo_trades)} spike chases ({fomo_win_rate:.0f}% win rate)" if fomo_trades else "0 spike chases",
            "rupee_impact": round(fomo_pnl, 2),
            "verdict": (
                f"{len(fomo_trades)} entries occurred in the top 20% of a volume-spike candle (≥1.6× rolling volume). "
                f"Flagged entries had a {fomo_win_rate:.0f}% win rate ({_fmt_inr(fomo_pnl)}) vs. {calm_win_rate:.0f}% ({_fmt_inr(calm_pnl)}) on other entries."
                if fomo_trades
                else "No entries fell in the top 20% of a ≥1.6× volume-spike candle."
            ),
            "observation_note": (
                f"Measured against rolling 10-bar OHLCV volume and range windows across {len(fomo_trades)} flagged "
                f"vs. {len(calm_trades)} non-flagged entries."
            ),
        },
        {
            "id": "time_of_day",
            "title": "Session Giveback (Time-of-Day)",
            "severity": _severity(tod_score),
            "score": tod_score,
            "headline_metric": f"Worst: {worst_session['window']} ({_fmt_inr(worst_session['pnl'])})",
            "rupee_impact": round(min(0.0, worst_session["pnl"]), 2),
            "verdict": (
                f"Strongest window: {best_session['window']} ({_fmt_inr(best_session['pnl'])}). "
                f"Weakest window: {worst_session['window']} ({_fmt_inr(worst_session['pnl'])}, "
                f"offsetting {giveback_pct:.0f}% of green-session gains)."
                if worst_session["pnl"] < 0
                else f"Positive net P&L across active sessions, led by {best_session['window']} ({_fmt_inr(best_session['pnl'])})."
            ),
            "observation_note": (
                f"{best_session['label']} ({best_session['trades']} trades, {best_session['win_rate']:.0f}% WR) "
                f"vs. {worst_session['label']} ({worst_session['trades']} trades, {worst_session['win_rate']:.0f}% WR)."
            ),
        },
        {
            "id": "overtrading",
            "title": "Overtrading & Decision Fatigue",
            "severity": _severity(overtrade_score),
            "score": overtrade_score,
            "headline_metric": f"Trade #4+ P&L: {_fmt_inr(late_day_pnl)}" if late_day_trades else f"Median {med_daily:.0f} trades/day",
            "rupee_impact": round(min(0.0, late_day_pnl), 2),
            "verdict": (
                f"Trades #1–3 of each day totaled {_fmt_inr(early_day_pnl)}, while trade #4+ ({len(late_day_trades)} trades) "
                f"totaled {_fmt_inr(late_day_pnl)}."
                if late_day_trades
                else f"All executions stayed within 3 trades/day across {len(trades_per_day)} active trading days."
            ),
            "observation_note": (
                f"Median daily pace: {med_daily:.0f} round-trips/day across {len(trades_per_day)} active trading days "
                f"({len(early_day_trades)} early-day vs. {len(late_day_trades)} late-day trades)."
            ),
        },
    ]

    # --- Notable Spotlight Trades ---
    best_trade = max(round_trips, key=lambda r: r.gross_pnl)
    worst_trade = min(round_trips, key=lambda r: r.gross_pnl)
    biggest_regret = max(winners, key=lambda r: r.left_on_table_inr) if winners else None
    worst_revenge = min(revenge_trades, key=lambda r: r.gross_pnl) if revenge_trades else None

    # --- Spotify-Wrapped Story Slides ---
    wrapped_slides = [
        {
            "kicker": "YOUR TRADING DNA",
            "title": arch_name,
            "big_stat": f"{overall_health}/100",
            "stat_label": "Behavioral Health Score",
            "body": arch_sub,
            "accent": "emerald" if overall_health >= 70 else ("amber" if overall_health >= 45 else "rose"),
        },
        {
            "kicker": "THE REALITY CHECK",
            "title": f"{total_rt} Round-Trip Trades Autopsied",
            "big_stat": _fmt_inr(gross_pnl),
            "stat_label": f"{win_rate:.1f}% Win Rate · Profit Factor {profit_factor:.2f}",
            "body": (
                f"Average win was {_fmt_inr(avg_win)} vs average loss {_fmt_inr(avg_loss)}. "
                f"Best trade: {best_trade.symbol} ({_fmt_inr(best_trade.gross_pnl)})."
            ),
            "accent": "emerald" if gross_pnl >= 0 else "rose",
        },
        {
            "kicker": "THE BEHAVIORAL TAX",
            "title": "What Your Emotions Cost You",
            "big_stat": _fmt_inr(behavior_tax_inr) if behavior_tax_inr > 0 else "₹0",
            "stat_label": "Extra P&L if Revenge & FOMO trades were skipped",
            "body": (
                f"Without {len(revenge_trades)} revenge trades and {len(fomo_trades)} FOMO chases, "
                f"your equity curve would sit at {_fmt_inr(cum_clean)} instead of {_fmt_inr(cum_real)}."
                if behavior_tax_inr > 0
                else "Clean execution! Your flagged emotional trades did not drag down your equity curve."
            ),
            "accent": "rose" if behavior_tax_inr > 0 else "emerald",
        },
        {
            "kicker": "SOLD TOO EARLY?",
            "title": f"Losers Held {hold_ratio:.1f}× Longer Than Winners" if hold_ratio >= 1.2 else "Patient Winner Holding",
            "big_stat": _fmt_inr(total_left_on_table),
            "stat_label": "Estimated Post-Exit Continuation Left on Table",
            "body": (
                f"Winners averaged {_fmt_duration(avg_win_hold)} hold time vs {_fmt_duration(avg_loss_hold)} for losers."
                + (
                    f" Biggest regret: {biggest_regret.symbol} kept rallying after your exit (~{_fmt_inr(biggest_regret.left_on_table_inr)})."
                    if biggest_regret and biggest_regret.left_on_table_inr > 500
                    else ""
                )
            ),
            "accent": "amber" if disp_score >= 40 else "emerald",
        },
        {
            "kicker": "CLOCK WATCH",
            "title": f"Your Best Edge: {best_session['window']}",
            "big_stat": _fmt_inr(best_session["pnl"]),
            "stat_label": f"vs Worst Window {worst_session['window']} ({_fmt_inr(worst_session['pnl'])})",
            "body": (
                f"You made {_fmt_inr(best_session['pnl'])} in {best_session['label']} ({best_session['win_rate']:.0f}% WR), "
                f"while {worst_session['label']} was your weakest stretch ({worst_session['win_rate']:.0f}% WR)."
            ),
            "accent": "cyan",
        },
        {
            "kicker": "TOP PATTERN OBSERVED",
            "title": biases[
                [b["id"] for b in biases].index(
                    "time_of_day" if top_bias_key == "tod" else (top_bias_key if top_bias_key != "calm" else "disposition")
                )
            ]["title"],
            "big_stat": f"{len(revenge_trades) + len(fomo_trades)} Flagged",
            "stat_label": "Emotional Trades Out of " + str(total_rt),
            "body": biases[
                [b["id"] for b in biases].index(
                    "time_of_day" if top_bias_key == "tod" else (top_bias_key if top_bias_key != "calm" else "disposition")
                )
            ]["observation_note"],
            "accent": "violet",
        },
    ]

    return {
        "source_label": source_label,
        "source_mode": source_mode,
        "has_round_trips": True,
        "archetype": {
            "name": arch_name,
            "subtitle": arch_sub,
            "health_score": overall_health,
            "primary_bias": top_bias_key,
        },
        "summary": {
            "total_fills": len(fills),
            "total_round_trips": total_rt,
            "open_positions_count": open_positions,
            "winners": len(winners),
            "losers": len(losers),
            "win_rate": round(win_rate, 1),
            "gross_pnl": round(gross_pnl, 2),
            "clean_pnl": round(cum_clean, 2),
            "behavior_tax_inr": round(behavior_tax_inr, 2),
            "profit_factor": round(profit_factor, 2),
            "avg_win": round(avg_win, 2),
            "avg_loss": round(avg_loss, 2),
            "avg_win_hold_mins": round(avg_win_hold, 1),
            "avg_loss_hold_mins": round(avg_loss_hold, 1),
            "hold_ratio": round(hold_ratio, 2),
            "left_on_table_inr": round(total_left_on_table, 2),
            "total_turnover": round(total_turnover, 2),
            "revenge_count": len(revenge_trades),
            "fomo_count": len(fomo_trades),
            "candles_enriched": bool(candles_by_symbol),
        },
        "dna_scores": dna_scores,
        "biases": biases,
        "wrapped_slides": wrapped_slides,
        "charts": {
            "equity_curve": equity_curve,
            "time_of_day": session_stats,
            "post_exit_drift": post_exit_drift,
            "hold_time_comparison": {
                "winners_mins": round(avg_win_hold, 1),
                "losers_mins": round(avg_loss_hold, 1),
            },
            "dna_radar": {
                "labels": list(dna_scores.keys()),
                "values": list(dna_scores.values()),
            },
        },
        "spotlights": {
            "best_trade": best_trade.to_dict(),
            "worst_trade": worst_trade.to_dict(),
            "biggest_regret": biggest_regret.to_dict() if biggest_regret else None,
            "worst_revenge": worst_revenge.to_dict() if worst_revenge else None,
        },
        "round_trips": [r.to_dict() for r in reversed(ordered_exit)],
    }
