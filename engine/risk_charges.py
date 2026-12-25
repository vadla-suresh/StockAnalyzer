"""Exact Indian NSE statutory charges, DP charge math, and concentrated ₹10k position sizing."""
from __future__ import annotations

from typing import Any

from config import settings


def calculate_charges(
    buy_price: float,
    sell_price: float,
    qty: int,
    mode: str = "DELIVERY",  # 'INTRADAY' or 'DELIVERY'/'SWING'
    intraday_brokerage_pct: float | None = None,
    intraday_brokerage_cap: float | None = None,
    delivery_brokerage_flat: float | None = None,
    dp_charge_with_gst: float | None = None,
) -> dict[str, float]:
    """Return itemized NSE equity round-trip brokerage & statutory charges (INR)."""
    if qty <= 0 or buy_price <= 0 or sell_price <= 0:
        return {
            "buy_value": 0.0, "sell_value": 0.0, "turnover": 0.0,
            "brokerage": 0.0, "stt": 0.0, "exchange_txn": 0.0,
            "sebi": 0.0, "stamp_duty": 0.0, "gst": 0.0,
            "dp_charge": 0.0, "total_charges": 0.0, "breakeven_pct": 0.0,
        }

    buy_val = buy_price * qty
    sell_val = sell_price * qty
    turnover = buy_val + sell_val
    is_intraday = mode.upper() == "INTRADAY"

    if is_intraday:
        b_pct = settings.intraday_brokerage_pct if intraday_brokerage_pct is None else intraday_brokerage_pct
        b_cap = settings.intraday_brokerage_cap if intraday_brokerage_cap is None else intraday_brokerage_cap
        brokerage = min(b_cap, buy_val * b_pct) + min(b_cap, sell_val * b_pct)
        stt = sell_val * 0.00025
        stamp = buy_val * 0.00003
        dp = 0.0
    else:
        flat = settings.delivery_brokerage_flat if delivery_brokerage_flat is None else delivery_brokerage_flat
        brokerage = flat * 2.0
        stt = (buy_val + sell_val) * 0.001
        stamp = buy_val * 0.00015
        dp = settings.dp_charge_with_gst if dp_charge_with_gst is None else dp_charge_with_gst

    exch_txn = turnover * 0.0000297  # NSE cash eq transaction charge
    sebi = turnover * 0.000001       # ₹10 per crore
    gst = 0.18 * (brokerage + exch_txn + sebi)
    total = brokerage + stt + exch_txn + sebi + stamp + gst + dp
    breakeven_pct = (total / buy_val) * 100.0 if buy_val > 0 else 0.0

    return {
        "buy_value": round(buy_val, 2),
        "sell_value": round(sell_val, 2),
        "turnover": round(turnover, 2),
        "brokerage": round(brokerage, 2),
        "stt": round(stt, 2),
        "exchange_txn": round(exch_txn, 2),
        "sebi": round(sebi, 2),
        "stamp_duty": round(stamp, 2),
        "gst": round(gst, 2),
        "dp_charge": round(dp, 2),
        "total_charges": round(total, 2),
        "breakeven_pct": round(breakeven_pct, 3),
    }


def size_position(
    capital_inr: float,
    entry_price: float,
    stop_loss: float,
    target_1: float,
    target_2: float,
    direction: str = "LONG",
    mode: str = "DELIVERY",
    risk_pct: float | None = None,
    regime_multiplier: float = 1.0,
    max_positions: int | None = None,
    allow_concentrated_delivery: bool = False,
) -> dict[str, Any]:
    """Calculate disciplined share quantity, exact charges, and net P&L in INR.

    For ₹10,000 delivery accounts, `allow_concentrated_delivery=True` allocates up to
    ~48% of capital (~₹4,800) per slot (2 core slots) so flat ₹15.93 DP charges stay
    around ~0.5% round-trip instead of 1.2%+ on tiny ₹1,600 positions!
    """
    is_intraday = mode.upper() == "INTRADAY"
    rp = settings.max_risk_pct if risk_pct is None else risk_pct
    if max_positions is None:
        max_positions = settings.max_intraday_positions if is_intraday else settings.max_swing_positions

    risk_per_share = abs(entry_price - stop_loss)
    if entry_price <= 0 or risk_per_share <= 0:
        return {"quantity": 0, "warning": "Invalid entry/SL"}

    # No leverage assumed — real cash capital only (safe for beginners)
    if allow_concentrated_delivery and not is_intraday:
        # Dual-momentum core position: size by slot allocation (~48%), keeping risk <= ~4.5% of total capital per slot
        max_alloc_budget = min(capital_inr * 0.48, capital_inr / max(1, max_positions))
        max_risk_budget = capital_inr * (max(rp, 3.8) / 100.0) * max(0.5, min(1.0, regime_multiplier))
    else:
        max_alloc_budget = min(capital_inr * 0.50, capital_inr / max(1, max_positions))
        max_risk_budget = capital_inr * (rp / 100.0) * max(0.25, min(1.0, regime_multiplier))

    qty_by_risk = int(max_risk_budget // risk_per_share)
    qty_by_alloc = int(max_alloc_budget // entry_price)
    qty = min(qty_by_risk, qty_by_alloc)

    warning = ""
    if qty <= 0:
        if entry_price > max_alloc_budget:
            warning = f"Share price (₹{entry_price:,.0f}) exceeds slot cap (₹{max_alloc_budget:,.0f}) for ₹{capital_inr:,.0f} capital."
        elif int(max_alloc_budget // entry_price) >= 1 and risk_per_share <= capital_inr * 0.045:
            qty = 1
            warning = "1-share minimum slightly above strict risk budget — size carefully."
        else:
            warning = f"Stop-loss risk/share (₹{risk_per_share:,.1f}) exceeds risk cap (₹{max_risk_budget:,.0f})."
        if qty <= 0:
            return {
                "quantity": 0, "position_value": 0.0, "max_risk_inr": 0.0,
                "est_charges_inr": 0.0, "breakeven_pct": 0.0, "charges_pct": 0.0,
                "net_t1_inr": 0.0, "net_t2_inr": 0.0, "net_sl_inr": 0.0,
                "warning": warning, "charges_breakdown": {},
            }

    is_long = direction.upper() == "LONG"
    sign = 1.0 if is_long else -1.0

    if is_long:
        ch_t1 = calculate_charges(entry_price, target_1, qty, mode=mode)
        ch_t2 = calculate_charges(entry_price, target_2, qty, mode=mode)
        ch_sl = calculate_charges(entry_price, stop_loss, qty, mode=mode)
    else:
        ch_t1 = calculate_charges(target_1, entry_price, qty, mode=mode)
        ch_t2 = calculate_charges(target_2, entry_price, qty, mode=mode)
        ch_sl = calculate_charges(stop_loss, entry_price, qty, mode=mode)

    net_t1 = sign * (target_1 - entry_price) * qty - ch_t1["total_charges"]
    net_t2 = sign * (target_2 - entry_price) * qty - ch_t2["total_charges"]
    net_sl = sign * (stop_loss - entry_price) * qty - ch_sl["total_charges"]

    pos_val = qty * entry_price
    charges_pct = round((ch_t1["total_charges"] / pos_val) * 100.0, 2) if pos_val > 0 else 0.0
    if not is_intraday and pos_val < 2800:
        dp_drag = (settings.dp_charge_with_gst / pos_val) * 100.0
        warning = f"Small delivery slot (₹{pos_val:,.0f}): DP charge adds {dp_drag:.2f}% drag — prefer ≥₹3,000 slots!"

    return {
        "quantity": qty,
        "position_value": round(pos_val, 2),
        "max_risk_inr": round(abs(net_sl), 2),
        "est_charges_inr": ch_t1["total_charges"],
        "breakeven_pct": ch_t1["breakeven_pct"],
        "charges_pct": charges_pct,
        "net_t1_inr": round(net_t1, 2),
        "net_t2_inr": round(net_t2, 2),
        "net_sl_inr": round(net_sl, 2),
        "warning": warning,
        "charges_breakdown": ch_t1,
    }


def size_intraday_leveraged(
    capital_inr: float,
    entry_price: float,
    sl_pct: float = 1.0,
    target_pct: float = 1.5,
    leverage: float = 5.0,
    direction: str = "LONG",
    split_positions: int = 1,
) -> dict[str, Any]:
    """Exact leveraged NSE intraday sizing (e.g., ₹10,000 × 5x = ₹50,000 buying power).

    Shows margin used, exact statutory + brokerage fees on the FULL leveraged notional,
    break-even % move, and net rupee P&L at +1%, +1.5%, +2%, and Stop-Loss!
    """
    lev = max(1.0, min(5.0, float(leverage)))
    slots = max(1, min(3, int(split_positions)))
    slot_cash = capital_inr / slots
    buying_power = slot_cash * lev * 0.96  # Leave 4% margin buffer against auto-square-off!
    if entry_price <= 0:
        return {"quantity": 0, "warning": "Invalid price"}
    qty = int(buying_power // entry_price)
    if qty <= 0:
        return {
            "quantity": 0,
            "position_value": 0.0,
            "margin_used": 0.0,
            "est_charges_inr": 0.0,
            "breakeven_pct": 0.0,
            "net_t1_inr": 0.0,
            "net_t2_inr": 0.0,
            "net_sl_inr": 0.0,
            "max_risk_inr": 0.0,
            "charges_pct": 0.0,
            "profit_table": {},
            "warning": f"Share price (₹{entry_price:,.0f}) exceeds ₹{buying_power:,.0f} leveraged slot.",
        }

    is_long = direction.upper() == "LONG"
    sign = 1.0 if is_long else -1.0
    pos_val = qty * entry_price
    margin_used = pos_val / lev

    stop_loss = entry_price * (1.0 - sign * sl_pct / 100.0)
    target_1 = entry_price * (1.0 + sign * target_pct / 100.0)
    target_2 = entry_price * (1.0 + sign * (target_pct + 0.8) / 100.0)

    def _net_at(pct_move: float) -> tuple[float, dict[str, float]]:
        exit_px = entry_price * (1.0 + sign * pct_move / 100.0)
        buy_p, sell_p = (entry_price, exit_px) if is_long else (exit_px, entry_price)
        ch = calculate_charges(buy_p, sell_p, qty, mode="INTRADAY")
        net = sign * (exit_px - entry_price) * qty - ch["total_charges"]
        return round(net, 2), ch

    net_sl, ch_sl = _net_at(-abs(sl_pct))
    net_t1, ch_t1 = _net_at(abs(target_pct))
    net_t2, _ = _net_at(abs(target_pct) + 0.8)
    net_p1, _ = _net_at(1.0)
    net_p15, _ = _net_at(1.5)
    net_p2, _ = _net_at(2.0)

    warning = ""
    if abs(net_sl) > capital_inr * 0.07:
        warning = f"High 5x risk! A {sl_pct:.1f}% stop loses ₹{abs(net_sl):,.0f} ({abs(net_sl)/capital_inr*100:.1f}% of your real ₹{capital_inr:,.0f})."

    return {
        "quantity": qty,
        "leverage": lev,
        "position_value": round(pos_val, 2),
        "margin_used": round(margin_used, 2),
        "stop_loss": round(stop_loss, 2),
        "target_1": round(target_1, 2),
        "target_2": round(target_2, 2),
        "est_charges_inr": ch_t1["total_charges"],
        "breakeven_pct": ch_t1["breakeven_pct"],
        "charges_pct": round((ch_t1["total_charges"] / pos_val) * 100.0, 3),
        "charges_pct_of_cash": round((ch_t1["total_charges"] / max(margin_used, 1.0)) * 100.0, 2),
        "net_t1_inr": net_t1,
        "net_t2_inr": net_t2,
        "net_sl_inr": net_sl,
        "max_risk_inr": round(abs(net_sl), 2),
        "profit_table": {
            "move_1_0": net_p1,
            "move_1_5": net_p15,
            "move_2_0": net_p2,
            "at_sl": net_sl,
        },
        "warning": warning,
        "charges_breakdown": ch_t1,
    }


def portfolio_guardrails(capital_inr: float) -> dict[str, float]:
    return {
        "capital_inr": capital_inr,
        "max_risk_per_trade_inr": round(capital_inr * (settings.max_risk_pct / 100.0), 2),
        "daily_max_loss_inr": round(capital_inr * (settings.daily_max_loss_pct / 100.0), 2),
        "weekly_dd_alert_inr": round(capital_inr * (settings.weekly_dd_alert_pct / 100.0), 2),
        "max_intraday_positions": settings.max_intraday_positions,
        "max_swing_positions": settings.max_swing_positions,
        "min_recommended_delivery_inr": 3000.0,
    }
