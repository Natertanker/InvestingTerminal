"""Investing Terminal: watchlist, live chart, chart types and drawing tools.

Run from source (fast, no packing):
    .venv\\Scripts\\python.exe app.py
Check without a window:
    .venv\\Scripts\\python.exe app.py --selftest
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

APP_NAME = "Investing Terminal"
DEFAULT_WATCHLIST = ["SPY", "AAPL", "MSFT", "NVDA", "TSLA"]
PERIOD = "5d"
# Every student starts a paper account with this much cash.
START_CASH = 100000.0
FETCH_TIMEOUT_S = 60
CHART_TIMEOUT_S = 60
# The app refreshes itself. No refresh button and no live switch.
AUTO_QUOTE_SECONDS = 15
AUTO_CHART_SECONDS = 60

# Bloomberg look: amber text on a near-black ground.
GROUND = "#0a0e1a"
SURFACE = "#11172a"
SURFACE2 = "#1a2138"
BORDER = "#26304a"
AMBER = "#ffa02f"
TEXT = "#e8ecf4"
MUTED = "#5e6680"
GREEN = "#00b96b"
RED = "#f23645"
BLUE = "#4a9eff"

# (button text, Yahoo period, step between points, words for the title)
RANGES = [
    ("1D", "1d", "5m", "1 day"),
    ("5D", "5d", "30m", "5 days"),
    ("1M", "1mo", "1d", "1 month"),
    ("3M", "3mo", "1d", "3 months"),
    ("6M", "6mo", "1d", "6 months"),
    ("YTD", "ytd", "1d", "this year"),
    ("1Y", "1y", "1d", "1 year"),
    ("2Y", "2y", "1d", "2 years"),
    ("5Y", "5y", "1d", "5 years"),
    ("10Y", "10y", "1d", "10 years"),
    ("MAX", "max", "1d", "all data"),
]
RANGE_BY_LABEL = {label: (period, step, words) for label, period, step, words in RANGES}
DEFAULT_RANGE = "6M"

# (button text, drawing style)
CHART_KINDS = [
    ("LINE", "line"),
    ("MOUNTAIN", "mountain"),
    ("CANDLE", "candle"),
    ("BARS", "bars"),
]
KIND_WORDS = {
    "line": "close",
    "mountain": "close",
    "candle": "candles",
    "bars": "open, high, low, close",
}
DEFAULT_KIND = "line"

# Bars for the chart. AUTO keeps the range's own step. Yahoo gives 1-minute data for
# 7 days and 5-minute data for 60 days, so each choice has a fitting period.
# text, period, interval, (yfinance interval, rows to join), words
BARS = [
    ("AUTO", "", "", ""),
    ("1m", "1d", "1m", "1-minute bars"),
    ("3m", "5d", "3m", "3-minute bars"),
    ("5m", "5d", "5m", "5-minute bars"),
    ("15m", "1mo", "15m", "15-minute bars"),
    ("30m", "1mo", "30m", "30-minute bars"),
    ("60m", "1mo", "60m", "60-minute bars"),
]
# text: (period, period label, step, words, rows to join, interval to download)
BAR_SETTINGS = {}
for _text, _period, _step, _words in BARS[1:]:
    _label = "1D" if _period == "1d" else ("5D" if _period == "5d" else "1M")
    if _step == "3m":
        # Yahoo has no 3-minute bars. Build them from three 1-minute bars.
        BAR_SETTINGS[_text] = (_period, _label, "3m", _words, 3, "1m")
    else:
        BAR_SETTINGS[_text] = (_period, _label, _step, _words, 1, _step)
DEFAULT_BARS = "AUTO"

# (button text, order type) for the order ticket
ORDER_TYPES = [
    ("MARKET", "market"),
    ("LIMIT", "limit"),
    ("STOP", "stop"),
    ("STOP LIMIT", "stop limit"),
]
ORDER_KINDS = {kind for _text, kind in ORDER_TYPES}

WORK_DIR = Path(tempfile.gettempdir()) / "investing_terminal"
LOG_PATH = WORK_DIR / "run.log"
# Saved symbols, range, chart type and trend lines. This folder survives a restart.
STATE_PATH = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "InvestingTerminal" / "state.json"

_cache_root = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir())
os.environ.setdefault("MPLCONFIGDIR", str(_cache_root / "InvestingTerminal" / "matplotlib"))


def close_splash() -> None:
    """Close the start-up picture of the packed app. It exists only in the exe."""
    try:
        import pyi_splash  # type: ignore[import-not-found]
    except Exception:
        return
    try:
        pyi_splash.close()
    except Exception:
        pass


def log(message: str) -> None:
    """Write one line to the log file and to the console when there is one."""
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}"
    try:
        WORK_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except Exception:
        pass
    try:
        print(line, flush=True)
    except Exception:
        pass


def fresh_state() -> dict:
    """The view the app shows when nothing is saved."""
    return {
        "symbols": list(DEFAULT_WATCHLIST),
        "range": DEFAULT_RANGE,
        "kind": DEFAULT_KIND,
        "lines": {},
        "portfolio": {},
        "orders": [],
        "realised": 0.0,
        "cash": START_CASH,
        "bars": DEFAULT_BARS,
    }


def load_state(path: Path | None = None) -> dict:
    """Read the saved view. Bad or missing data gives the start view."""
    target = path or STATE_PATH
    state = fresh_state()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return state
    except Exception:
        log("STATE read error\n" + traceback.format_exc())
        return state
    if not isinstance(raw, dict):
        return state

    names: list[str] = []
    items = raw.get("symbols")
    if isinstance(items, list):
        for item in items:
            if isinstance(item, str):
                name = item.strip().upper()
                if name and name not in names:
                    names.append(name)
    if names:
        state["symbols"] = names[:60]

    if raw.get("range") in RANGE_BY_LABEL:
        state["range"] = raw["range"]
    if raw.get("kind") in {kind for _text, kind in CHART_KINDS}:
        state["kind"] = raw["kind"]
    if raw.get("bars") in {text for text, _p, _s, _w in BARS}:
        state["bars"] = raw["bars"]

    saved_lines = raw.get("lines")
    if isinstance(saved_lines, dict):
        for name, items in saved_lines.items():
            if not isinstance(items, list):
                continue
            keep = []
            for item in items:
                if (
                    isinstance(item, list)
                    and len(item) == 4
                    and all(isinstance(value, (int, float)) for value in item)
                ):
                    keep.append([float(value) for value in item])
            if keep:
                state["lines"][str(name).upper()] = keep

    saved_portfolio = raw.get("portfolio")
    if isinstance(saved_portfolio, dict):
        for name, item in saved_portfolio.items():
            if not isinstance(item, dict):
                continue
            shares = item.get("shares")
            cost = item.get("cost")
            if not isinstance(shares, (int, float)) or not isinstance(cost, (int, float)):
                continue
            if isinstance(shares, bool) or isinstance(cost, bool):
                continue
            shares, cost = float(shares), float(cost)
            if shares <= 0 or cost < 0:
                continue
            label = str(name).strip().upper()
            if label:
                state["portfolio"][label] = {"shares": shares, "cost": cost}

    saved_orders = raw.get("orders")
    if isinstance(saved_orders, list):
        keep_orders = []
        for item in saved_orders:
            if not isinstance(item, dict):
                continue
            symbol = str(item.get("symbol", "")).strip().upper()
            side = item.get("side")
            kind = item.get("kind")
            status = item.get("status")
            shares = item.get("shares")
            if not symbol or side not in ("BUY", "SELL") or kind not in ORDER_KINDS:
                continue
            if status not in ("WORKING", "FILLED", "CANCELLED", "REJECTED"):
                continue
            if isinstance(shares, bool) or not isinstance(shares, (int, float)) or shares <= 0:
                continue
            limit = item.get("limit")
            stop = item.get("stop")
            fill = item.get("fill")
            limit = float(limit) if isinstance(limit, (int, float)) and not isinstance(limit, bool) and limit > 0 else None
            stop = float(stop) if isinstance(stop, (int, float)) and not isinstance(stop, bool) and stop > 0 else None
            fill = float(fill) if isinstance(fill, (int, float)) and not isinstance(fill, bool) else None
            if kind in ("limit", "stop limit") and limit is None:
                continue
            if kind in ("stop", "stop limit") and stop is None:
                continue
            keep_orders.append({
                "symbol": symbol, "side": side, "kind": kind, "shares": float(shares),
                "limit": limit, "stop": stop, "status": status, "fill": fill,
                "triggered": bool(item.get("triggered")),
                "created": str(item.get("created") or ""),
            })
        state["orders"] = keep_orders[-40:]

    realised = raw.get("realised")
    if isinstance(realised, (int, float)) and not isinstance(realised, bool):
        state["realised"] = float(realised)
    # An older save has no cash. It then keeps the full starting cash.
    cash = raw.get("cash")
    if isinstance(cash, (int, float)) and not isinstance(cash, bool) and cash >= 0:
        state["cash"] = float(cash)
    return state


def save_state(state: dict, path: Path | None = None) -> bool:
    """Write the view to the state file. Returns True when it worked."""
    target = path or STATE_PATH
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(state, indent=1), encoding="utf-8")
        return True
    except Exception:
        log("STATE write error\n" + traceback.format_exc())
        return False


def clear_state(path: Path | None = None) -> bool:
    """Delete the state file. Returns True when the file is gone."""
    target = path or STATE_PATH
    try:
        target.unlink()
        log("STATE cleared %s" % target)
        return True
    except FileNotFoundError:
        return True
    except Exception:
        log("STATE clear error\n" + traceback.format_exc())
        return False


def order_price_text(order: dict) -> str:
    """The price line of an order, short enough for the table."""
    kind = order["kind"]
    if kind == "market":
        return "MKT"
    if kind == "limit":
        return "L%.2f" % order["limit"]
    if kind == "stop":
        return "S%.2f" % order["stop"]
    return "%.2f / %.2f" % (order["stop"], order["limit"])


def order_fills(order: dict, price: float) -> float | None:
    """Return the price at which this order fills at the quote price, or None.

    A stop order turns into a market order when the stop is touched.
    A stop limit order also needs the limit price after the stop is touched.
    """
    kind = order["kind"]
    side = order["side"]
    if kind == "market":
        return price
    if kind == "limit":
        limit = order["limit"]
        if side == "BUY":
            return price if price <= limit else None
        return price if price >= limit else None
    stop = order["stop"]
    if kind == "stop":
        if side == "BUY":
            return price if price >= stop else None
        return price if price <= stop else None
    if not order.get("triggered"):
        hit = price >= stop if side == "BUY" else price <= stop
        if not hit:
            return None
        order["triggered"] = True
    limit = order["limit"]
    if side == "BUY":
        return price if price <= limit else None
    return price if price >= limit else None


def fill_holding(
    portfolio: dict, order: dict, price: float, account: dict | None = None
) -> float:
    """Change the book for one filled order. Returns the profit of a sale.

    With an account, the cash goes down on a buy and up on a sell. A buy that
    needs more cash than the account holds is refused.
    """
    name = order["symbol"]
    shares = float(order["shares"])
    if order["side"] == "BUY":
        cost_of_order = shares * price
        if account is not None and cost_of_order > account["cash"] + 1e-9:
            raise ValueError(
                "Not enough cash. This buy needs %.2f." % cost_of_order
            )
        held = portfolio.get(name)
        if held:
            total = held["shares"] + shares
            cost = (held["shares"] * held["cost"] + shares * price) / total
            portfolio[name] = {"shares": total, "cost": cost}
        else:
            portfolio[name] = {"shares": shares, "cost": price}
        if account is not None:
            account["cash"] = account["cash"] - cost_of_order
        return 0.0
    held = portfolio.get(name)
    if not held or held["shares"] < shares - 1e-9:
        raise ValueError("You do not own that many shares.")
    profit = (price - held["cost"]) * shares
    if account is not None:
        account["cash"] = account["cash"] + shares * price
    left = held["shares"] - shares
    if left <= 1e-9:
        portfolio.pop(name, None)
    else:
        portfolio[name] = {"shares": left, "cost": held["cost"]}
    return profit


def order_reserve(order: dict, quotes: dict) -> float:
    """The cash a working BUY order must keep aside."""
    if order.get("side") != "BUY" or order.get("status") != "WORKING":
        return 0.0
    kind = order.get("kind")
    if kind == "limit" and order.get("limit"):
        price = float(order["limit"])
    elif kind in ("stop", "stop limit") and order.get("stop"):
        price = float(order["stop"])
    else:
        quote = (quotes or {}).get(order.get("symbol"))
        price = float(quote["price"]) if quote else 0.0
    return float(order.get("shares", 0.0)) * price


def buying_power(cash: float, orders: list[dict], quotes: dict) -> float:
    """Cash that is free to spend. Working BUY orders keep their own money."""
    reserved = sum(order_reserve(order, quotes) for order in orders)
    return float(cash) - reserved


def _closes(frame, symbol: str):
    """Pull the close prices of one symbol out of a download frame."""
    try:
        columns = frame.columns
        if getattr(columns, "nlevels", 1) > 1 and symbol in columns.get_level_values(0):
            closes = frame[symbol]["Close"]
        else:
            closes = frame["Close"]
        return closes.dropna()
    except Exception:
        return None


def fetch_quotes(tickers: list[str]) -> tuple[dict, dict]:
    """Get price and day change for each ticker. Returns (quotes, errors)."""
    import yfinance as yf

    symbols = [t.strip().upper() for t in tickers if t.strip()]
    quotes: dict[str, dict] = {}
    errors: dict[str, str] = {}
    if not symbols:
        return quotes, errors

    try:
        frame = yf.download(
            tickers=symbols,
            period=PERIOD,
            interval="1d",
            auto_adjust=False,
            progress=False,
            threads=True,
            group_by="ticker",
            timeout=20,
        )
    except Exception as exc:
        log("FETCH download error\n" + traceback.format_exc())
        for symbol in symbols:
            errors[symbol] = str(exc)
        return quotes, errors

    if frame is None or getattr(frame, "empty", True):
        for symbol in symbols:
            errors[symbol] = "Yahoo Finance returned no rows."
        return quotes, errors

    # A second download gives today's minute prices. That is the live price.
    intraday = None
    try:
        intraday = yf.download(
            tickers=symbols,
            period="1d",
            interval="1m",
            auto_adjust=False,
            progress=False,
            threads=True,
            group_by="ticker",
            timeout=20,
        )
    except Exception:
        log("FETCH intraday error\n" + traceback.format_exc())

    for symbol in symbols:
        closes = _closes(frame, symbol)
        if closes is None or len(closes) == 0:
            errors[symbol] = "No close prices."
            continue
        price = float(closes.iloc[-1])
        previous = float(closes.iloc[-2]) if len(closes) > 1 else price
        if intraday is not None and not getattr(intraday, "empty", True):
            minutes = _closes(intraday, symbol)
            if minutes is not None and len(minutes):
                price = float(minutes.iloc[-1])
                today = minutes.index[-1].date()
                older = closes[[stamp.date() != today for stamp in closes.index]]
                if len(older):
                    previous = float(older.iloc[-1])
        change = price - previous
        percent = (change / previous * 100.0) if previous else 0.0
        quotes[symbol] = {"price": price, "change": change, "percent": percent}
    return quotes, errors


def fetch_history(
    symbol: str,
    period: str = "6mo",
    step: str = "1d",
    words: str = "6 months",
    merge: int = 1,
    download_step: str | None = None,
) -> dict:
    """Get the prices for one symbol and range, for the chart.

    merge joins several downloaded rows into one bar. That makes 3-minute bars
    from 1-minute bars, because Yahoo has no 3-minute interval.
    """
    import yfinance as yf

    use_step = download_step or step

    def download(use_period: str, use_interval: str):
        return yf.Ticker(symbol).history(
            period=use_period, interval=use_interval, auto_adjust=False, timeout=20
        )

    history = download(period, use_step)
    if (history is None or history.empty) and period == "1d":
        # Before the first trade of the day Yahoo has no data for "1 day".
        # Use the last session from the last 5 days instead.
        history = download("5d", use_step)
        if history is not None and not history.empty:
            last_day = history.index[-1].date()
            history = history[[stamp.date() == last_day for stamp in history.index]]
    if history is None or history.empty or "Close" not in history:
        raise RuntimeError("No rows for %s." % symbol)

    needed = [name for name in ("Open", "High", "Low", "Close") if name in history.columns]
    if needed:
        history = history.dropna(subset=needed)

    if merge > 1 and len(history) >= merge and {"Open", "High", "Low", "Close"} <= set(history.columns):
        stamps, opens, highs, lows, closes = [], [], [], [], []
        for start in range(0, len(history), merge):
            chunk = history.iloc[start:start + merge]
            if chunk.empty:
                continue
            stamps.append(chunk.index[0])
            opens.append(float(chunk["Open"].iloc[0]))
            highs.append(float(chunk["High"].max()))
            lows.append(float(chunk["Low"].min()))
            closes.append(float(chunk["Close"].iloc[-1]))
        if not closes:
            raise RuntimeError("No close prices for %s." % symbol)
        return {
            "symbol": symbol.upper(),
            "period": period,
            "step": step,
            "words": words,
            "dates": stamps,
            "values": closes,
            "opens": opens,
            "highs": highs,
            "lows": lows,
        }

    closes = history["Close"].dropna()
    if closes.empty:
        raise RuntimeError("No close prices for %s." % symbol)

    def column(name: str) -> list[float]:
        if name not in history.columns:
            return [float(value) for value in closes.to_numpy()]
        return [float(value) for value in history[name].to_numpy()]

    return {
        "symbol": symbol.upper(),
        "period": period,
        "step": step,
        "words": words,
        "dates": list(closes.index),
        "values": [float(value) for value in closes.to_numpy()],
        "opens": column("Open"),
        "highs": column("High"),
        "lows": column("Low"),
    }


def _draw_ohlc(axes, data: dict, kind: str) -> None:
    """Draw candles or open/high/low/close bars."""
    import numpy as np
    import matplotlib.dates as mdates
    from matplotlib.collections import LineCollection, PatchCollection
    from matplotlib.patches import Rectangle

    dates = data["dates"]
    closes = np.array(data["values"], dtype=float)
    opens = np.array(data["opens"], dtype=float)
    highs = np.array(data["highs"], dtype=float)
    lows = np.array(data["lows"], dtype=float)
    xs = np.array(mdates.date2num(dates), dtype=float)

    # An invisible line sets the date axis, so ticks show dates, not numbers.
    axes.plot(dates, closes, alpha=0)

    width = float(np.median(np.diff(xs))) * 0.62 if len(xs) > 1 else 1.0
    colors = np.where(closes >= opens, GREEN, RED)
    wicks = [[(x, lo), (x, hi)] for x, lo, hi in zip(xs, lows, highs)]
    axes.add_collection(LineCollection(wicks, colors=colors, linewidths=0.8))

    if kind == "candle":
        span = float(np.nanmax(highs)) - float(np.nanmin(lows))
        floor = (span * 0.001) if span > 0 else 1e-6
        rects = [
            Rectangle(
                (x - width / 2.0, min(o, c)),
                width,
                max(abs(c - o), floor),
            )
            for x, o, c in zip(xs, opens, closes)
        ]
        axes.add_collection(
            PatchCollection(rects, facecolors=colors, edgecolors=colors, linewidths=0.4)
        )
        axes.set_ylim(float(np.nanmin(lows)) * 0.995, float(np.nanmax(highs)) * 1.005)
    else:
        tick = width * 0.5
        segs = []
        for x, o, c in zip(xs, opens, closes):
            segs.append([(x - tick, o), (x, o)])
            segs.append([(x, c), (x + tick, c)])
        axes.add_collection(LineCollection(segs, colors=colors, linewidths=0.9))
        axes.set_ylim(float(np.nanmin(lows)) * 0.995, float(np.nanmax(highs)) * 1.005)

    axes.set_xlim(xs[0] - width, xs[-1] + width)


def draw_chart(
    figure,
    data: dict,
    kind: str = "line",
    lines: list | None = None,
    pending: tuple | None = None,
):
    """Draw one chart. Returns the axes."""
    figure.clear()
    figure.patch.set_facecolor(GROUND)
    axes = figure.add_subplot(111)
    axes.set_facecolor(GROUND)
    dates = data["dates"]
    values = data["values"]

    if kind in ("candle", "bars"):
        _draw_ohlc(axes, data, kind)
    else:
        axes.plot(dates, values, color=AMBER, linewidth=1.4)
        if kind == "mountain":
            axes.fill_between(
                dates, values, min(values) * 0.998, color=AMBER, alpha=0.22, linewidth=0
            )

    for x0, y0, x1, y1 in lines or []:
        axes.plot([x0, x1], [y0, y1], color=BLUE, linewidth=1.4, linestyle="--")
    if pending is not None:
        axes.plot([pending[0]], [pending[1]], marker="o", color=BLUE)

    axes.grid(True, color=BORDER, linewidth=0.5)
    axes.tick_params(labelsize=8, colors=MUTED)
    for side in ("top", "right"):
        axes.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axes.spines[side].set_color(BORDER)
    try:
        figure.autofmt_xdate(rotation=20)
    except Exception:
        pass
    figure.tight_layout()
    return axes


def selftest() -> int:
    """Fetch the watchlist, every range, and every chart type. No window."""
    try:
        log("SELFTEST start tickers=%s" % ",".join(DEFAULT_WATCHLIST))
        log("SELFTEST state file %s" % STATE_PATH)
        quotes, errors = fetch_quotes(DEFAULT_WATCHLIST)
        for symbol in DEFAULT_WATCHLIST:
            if symbol in quotes:
                q = quotes[symbol]
                log(
                    "SELFTEST %-6s price=%.2f change=%+.2f (%+.2f%%)"
                    % (symbol, q["price"], q["change"], q["percent"])
                )
            else:
                log("SELFTEST %-6s FAILED %s" % (symbol, errors.get(symbol, "?")))
        if not quotes:
            log("SELFTEST FAIL no quotes")
            return 1

        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        empty = []
        default_data = None
        for label, period, step, words in RANGES:
            started = time.time()
            try:
                data = fetch_history(DEFAULT_WATCHLIST[0], period, step, words)
            except Exception as exc:
                log("SELFTEST range %-4s FAILED %s" % (label, exc))
                empty.append(label)
                continue
            log(
                "SELFTEST range %-4s rows=%4d last=%.2f took=%.1fs"
                % (label, len(data["values"]), data["values"][-1], time.time() - started)
            )
            if label == DEFAULT_RANGE:
                default_data = data
        if empty:
            log("SELFTEST FAIL empty ranges %s" % empty)
            return 1
        if default_data is None:
            log("SELFTEST FAIL no data for %s" % DEFAULT_RANGE)
            return 1

        first = default_data["dates"][0]
        last = default_data["dates"][-1]
        straight = [
            (first, default_data["values"][0], last, default_data["values"][-1]),
        ]
        for text, kind in CHART_KINDS:
            started = time.time()
            figure = plt.figure(figsize=(7, 3.5), dpi=100)
            draw_chart(figure, default_data, kind, straight, None)
            picture = WORK_DIR / ("chart_%s.png" % kind)
            figure.savefig(picture)
            plt.close(figure)
            log(
                "SELFTEST kind %-8s ok bytes=%d took=%.1fs"
                % (text, picture.stat().st_size, time.time() - started)
            )

        started = time.time()
        big = fetch_history(DEFAULT_WATCHLIST[0], "max", "1d", "all data")
        figure = plt.figure(figsize=(7, 3.5), dpi=100)
        draw_chart(figure, big, "candle")
        figure.savefig(WORK_DIR / "chart_max_candle.png")
        plt.close(figure)
        log("SELFTEST max candles rows=%d took=%.1fs" % (len(big["values"]), time.time() - started))

        bars_ok = True
        for text in ("1m", "3m", "5m"):
            period, _label, step, words, merge, download = BAR_SETTINGS[text]
            started = time.time()
            intra = fetch_history(DEFAULT_WATCHLIST[0], period, step, words, merge, download)
            log(
                "SELFTEST bars %-3s rows=%d step=%s took=%.1fs"
                % (text, len(intra["values"]), intra["step"], time.time() - started)
            )
            if not intra["values"] or intra["step"] != step:
                bars_ok = False
            if text == "3m" and intra["values"]:
                last = len(intra["values"]) - 1
                if not (intra["lows"][last] <= intra["values"][last] <= intra["highs"][last]):
                    bars_ok = False
                    log("SELFTEST bars 3m bad bar")
        if not bars_ok:
            log("SELFTEST FAIL bars")
            return 1

        order_ok = True
        cases = [
            ("market", "BUY", None, None, 30.0, 30.0),
            ("limit", "BUY", 25.0, None, 26.0, None),
            ("limit", "BUY", 25.0, None, 24.0, 24.0),
            ("limit", "SELL", 27.0, None, 26.0, None),
            ("stop", "SELL", None, 24.0, 25.0, None),
            ("stop", "SELL", None, 24.0, 23.5, 23.5),
            ("stop", "BUY", None, 30.0, 31.0, 31.0),
            ("stop limit", "SELL", 20.0, 24.0, 23.5, 23.5),
            ("stop limit", "SELL", 25.0, 24.0, 23.5, None),
            ("stop limit", "SELL", 20.0, 24.0, 24.5, None),
        ]
        for kind, side, limit, stop, price, want in cases:
            order = {"side": side, "kind": kind, "limit": limit, "stop": stop, "triggered": False}
            got = order_fills(order, price)
            if got != want:
                order_ok = False
                log(
                    "SELFTEST order FAIL %s %s price=%.2f got=%r want=%r"
                    % (kind, side, price, got, want)
                )
        book = {"AAA": {"shares": 10.0, "cost": 20.0}}
        gain = fill_holding(book, {"symbol": "AAA", "side": "SELL", "shares": 4.0}, 25.0)
        try:
            fill_holding(book, {"symbol": "AAA", "side": "SELL", "shares": 40.0}, 25.0)
            refused = False
        except ValueError:
            refused = True
        fill_holding(book, {"symbol": "AAA", "side": "BUY", "shares": 2.0}, 30.0)
        book_ok = (
            abs(book["AAA"]["shares"] - 8.0) < 1e-9
            and abs(book["AAA"]["cost"] - 22.5) < 1e-9
            and abs(gain - 20.0) < 1e-9
            and refused
        )
        # Cash and buying power: a buy costs cash, a sell adds it, a buy over the
        # cash is refused, and a working buy order keeps its money aside.
        purse = {"cash": 1000.0}
        fill_holding({}, {"symbol": "BBB", "side": "BUY", "shares": 4.0}, 100.0, purse)
        bought_cash = purse["cash"]
        purse_book = {"BBB": {"shares": 4.0, "cost": 100.0}}
        fill_holding(
            purse_book, {"symbol": "BBB", "side": "SELL", "shares": 4.0}, 110.0, purse
        )
        sold_cash = purse["cash"]
        poor = {"cash": 50.0}
        try:
            fill_holding({}, {"symbol": "BBB", "side": "BUY", "shares": 1.0}, 100.0, poor)
            cash_refused = False
        except ValueError:
            cash_refused = True
        working = [{
            "symbol": "BBB", "side": "BUY", "kind": "market", "shares": 5.0,
            "limit": None, "stop": None, "status": "WORKING",
        }]
        free = buying_power(100.0, working, {"BBB": {"price": 10.0}})
        cash_ok = (
            abs(bought_cash - 600.0) < 1e-9
            and abs(sold_cash - 1040.0) < 1e-9
            and cash_refused
            and abs(poor["cash"] - 50.0) < 1e-9
            and abs(free - 50.0) < 1e-9
            and abs(buying_power(100.0, [], {}) - 100.0) < 1e-9
        )
        log("SELFTEST orders fills=%s book=%s cash=%s" % (order_ok, book_ok, cash_ok))
        if not (order_ok and book_ok and cash_ok):
            log("SELFTEST FAIL orders")
            return 1

        test_path = WORK_DIR / "state_test.json"
        sample = {
            "symbols": ["AAA", "BBB"],
            "range": "1Y",
            "kind": "candle",
            "lines": {"AAA": [[1.0, 2.0, 3.0, 4.0]]},
            "portfolio": {"AAA": {"shares": 10.0, "cost": 25.5}},
            "orders": [
                {
                    "symbol": "AAA", "side": "BUY", "kind": "limit", "shares": 5.0,
                    "limit": 20.0, "stop": None, "status": "WORKING", "fill": None,
                    "triggered": False, "created": "test",
                }
            ],
            "realised": 12.5,
            "cash": 50000.0,
        }
        wrote = save_state(sample, test_path)
        back = load_state(test_path)
        same = (
            back["symbols"] == sample["symbols"]
            and back["range"] == "1Y"
            and back["kind"] == "candle"
            and back["lines"].get("AAA") == [[1.0, 2.0, 3.0, 4.0]]
            and back["portfolio"].get("AAA") == {"shares": 10.0, "cost": 25.5}
            and len(back["orders"]) == 1
            and back["orders"][0]["limit"] == 20.0
            and back["orders"][0]["status"] == "WORKING"
            and back["realised"] == 12.5
            and back["cash"] == 50000.0
        )
        log("SELFTEST state round trip wrote=%s same=%s" % (wrote, same))
        clear_state(test_path)
        gone = not test_path.exists()
        start = load_state(test_path)
        default_ok = (
            start["symbols"] == DEFAULT_WATCHLIST
            and start["range"] == DEFAULT_RANGE
            and start["kind"] == DEFAULT_KIND
            and start["portfolio"] == {}
            and start["orders"] == []
            and start["realised"] == 0.0
            and start["cash"] == START_CASH
        )
        log("SELFTEST state clear gone=%s defaults=%s" % (gone, default_ok))
        if not (wrote and same and gone and default_ok):
            log("SELFTEST FAIL state")
            return 1

        log("SELFTEST PASS quotes=%d" % len(quotes))
        return 0
    except Exception:
        log("SELFTEST FAIL\n" + traceback.format_exc())
        return 1


def run_window() -> int:
    """Bloomberg-style watchlist, portfolio and chart in one window."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    import matplotlib

    matplotlib.use("TkAgg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.patches import Rectangle

    root = tk.Tk()
    root.title(APP_NAME)
    root.geometry("1180x720")
    root.minsize(960, 600)
    root.configure(bg=GROUND)

    saved = load_state()
    start_label = saved["range"]
    start_kind = saved["kind"]
    log("STATE loaded symbols=%s range=%s kind=%s lines=%d" % (
        ",".join(saved["symbols"]), start_label, start_kind, sum(len(v) for v in saved["lines"].values())
    ))

    symbols: list[str] = list(saved["symbols"])
    portfolio: dict[str, dict] = saved["portfolio"]
    orders: list[dict] = saved["orders"]
    hold = {"realised": float(saved["realised"]), "cash": float(saved["cash"])}
    lines_by_symbol: dict[str, list] = saved["lines"]

    def all_symbols() -> list[str]:
        """Watchlist symbols and holding symbols, each one once."""
        names = list(symbols)
        for name in portfolio:
            if name not in names:
                names.append(name)
        return names

    state: dict = {"quotes": None, "errors": None, "busy": False, "generation": 0}
    chart_state: dict = {
        "symbol": None,
        "current": None,
        "shown": None,
        "data": None,
        "error": None,
        "generation": 0,
        "cache": {},
        "label": start_label,
        "period": RANGE_BY_LABEL[start_label][0],
        "step": RANGE_BY_LABEL[start_label][1],
        "words": RANGE_BY_LABEL[start_label][2],
        "bars": saved["bars"],
        "kind": start_kind,
        "lines": [],
        "lines_by_symbol": lines_by_symbol,
        "pending": None,
        "draw": False,
        "axes": None,
    }

    style = ttk.Style()
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure(
        "Treeview", background=GROUND, fieldbackground=GROUND, foreground=TEXT,
        font=("Consolas", 10), rowheight=22, borderwidth=0,
    )
    style.map("Treeview", background=[("selected", AMBER)], foreground=[("selected", GROUND)])
    style.configure(
        "Treeview.Heading", background=SURFACE2, foreground=AMBER,
        font=("Consolas", 8, "bold"), relief="flat", borderwidth=0,
    )
    style.map("Treeview.Heading", background=[("active", SURFACE2)])
    style.configure("TNotebook", background=GROUND, borderwidth=0)
    style.configure(
        "TNotebook.Tab", background=SURFACE2, foreground=MUTED,
        font=("Consolas", 8, "bold"), padding=(12, 5), borderwidth=0,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", GROUND)],
        foreground=[("selected", AMBER)],
    )
    style.configure(
        "TEntry", fieldbackground=SURFACE, foreground=AMBER, insertcolor=AMBER,
        borderwidth=0,
    )
    style.configure("TButton", background=SURFACE2, foreground=TEXT, borderwidth=0,
                    font=("Consolas", 8))
    style.map("TButton", background=[("active", AMBER)], foreground=[("active", GROUND)])
    style.configure(
        "Vertical.TScrollbar", background=SURFACE2, troughcolor=GROUND,
        arrowcolor=MUTED, borderwidth=0,
    )

    header = tk.Frame(root, bg=GROUND, padx=10, pady=6)
    header.pack(fill="x")
    tk.Label(
        header, text="\u25a0", bg=GROUND, fg=AMBER, font=("Consolas", 13, "bold")
    ).pack(side="left")
    tk.Label(
        header, text="INVESTING TERMINAL", bg=GROUND, fg=AMBER,
        font=("Consolas", 13, "bold"),
    ).pack(side="left", padx=(6, 0))
    tk.Label(
        header, text="STUDENT EDITION", bg=GROUND, fg=MUTED, font=("Consolas", 8)
    ).pack(side="left", padx=(10, 0))
    clock = tk.Label(header, text="", bg=GROUND, fg=TEXT, font=("Consolas", 9))
    clock.pack(side="right")
    tk.Label(
        header, text="\u25cf LIVE", bg=GROUND, fg=GREEN, font=("Consolas", 9, "bold")
    ).pack(side="right", padx=(0, 14))
    cash_label = tk.Label(
        header, text="", bg=GROUND, fg=TEXT, font=("Consolas", 9, "bold")
    )
    cash_label.pack(side="right", padx=(0, 18))

    def show_account() -> None:
        """Cash, buying power and equity, at the top of the window."""
        quotes = state["quotes"] or {}
        held_value = 0.0
        for name, item in portfolio.items():
            quote = quotes.get(name)
            if quote is not None:
                held_value += item["shares"] * quote["price"]
        free = buying_power(hold["cash"], orders, quotes)
        equity = hold["cash"] + held_value
        cash_label.config(
            text="CASH %.2f  \u00b7  BUYING POWER %.2f  \u00b7  EQUITY %.2f"
            % (hold["cash"], free, equity),
            fg=AMBER if free < 0 else TEXT,
        )

    tape = tk.Frame(root, bg=SURFACE2)
    tape.pack(fill="x")

    footer = tk.Frame(root, bg=SURFACE2, padx=10, pady=6)
    footer.pack(side="bottom", fill="x")
    tk.Label(
        footer, text="TICKER", bg=SURFACE2, fg=AMBER, font=("Consolas", 9, "bold")
    ).pack(side="left")
    entry = tk.Entry(
        footer, width=12, bg=GROUND, fg=AMBER, insertbackground=AMBER, relief="flat",
        font=("Consolas", 10), highlightthickness=1,
        highlightbackground=BORDER, highlightcolor=AMBER,
    )
    entry.pack(side="left", padx=(6, 6), ipady=2)
    tk.Button(
        footer, text="<GO>", command=lambda: add_symbol(),
        bg=AMBER, fg=GROUND, activebackground="#ffc46b", activeforeground=GROUND,
        relief="flat", bd=0, padx=10, pady=2, font=("Consolas", 9, "bold"),
        cursor="hand2",
    ).pack(side="left")
    tk.Label(
        footer, text="ADD TO WATCHLIST", bg=SURFACE2, fg=MUTED, font=("Consolas", 8)
    ).pack(side="left", padx=(10, 0))

    tk.Button(
        footer, text="CLEAR SAVED", command=lambda: reset_saved(),
        bg=SURFACE, fg=MUTED, activebackground=RED, activeforeground=TEXT,
        relief="flat", bd=0, padx=8, pady=2, font=("Consolas", 8), cursor="hand2",
    ).pack(side="right")
    tk.Button(
        footer, text="REMOVE", command=lambda: remove_selected(),
        bg=SURFACE, fg=MUTED, activebackground=RED, activeforeground=TEXT,
        relief="flat", bd=0, padx=8, pady=2, font=("Consolas", 8), cursor="hand2",
    ).pack(side="right", padx=(0, 6))
    status = tk.Label(
        footer, text="STARTING...", bg=SURFACE2, fg=MUTED, font=("Consolas", 8),
        anchor="e",
    )
    status.pack(side="right", fill="x", expand=True, padx=(0, 12))

    body = tk.Frame(root, bg=GROUND)
    body.pack(fill="both", expand=True, padx=10, pady=(8, 6))

    left = tk.Frame(body, bg=GROUND, width=480)
    left.pack(side="left", fill="y")
    # Keep the left width, so every portfolio column has room.
    left.pack_propagate(False)
    right = tk.Frame(body, bg=GROUND)
    right.pack(side="left", fill="both", expand=True, padx=(10, 0))

    left_bar = tk.Frame(left, bg=SURFACE2)
    left_bar.pack(fill="x")
    tk.Label(
        left_bar, text="MARKET MONITOR", bg=SURFACE2, fg=AMBER,
        font=("Consolas", 9, "bold"), padx=8, pady=3,
    ).pack(side="left")
    tk.Label(
        left_bar, text="AUTO %dS \u00b7 YAHOO DELAYED" % AUTO_QUOTE_SECONDS,
        bg=SURFACE2, fg=MUTED, font=("Consolas", 8), padx=8,
    ).pack(side="right")

    notebook = ttk.Notebook(left)
    notebook.pack(fill="both", expand=True, pady=(3, 0))
    watch_tab = tk.Frame(notebook, bg=GROUND)
    hold_tab = tk.Frame(notebook, bg=GROUND)
    notebook.add(watch_tab, text=" WATCHLIST ")
    notebook.add(hold_tab, text=" PORTFOLIO ")

    def make_table(parent, specs, height):
        """A dark table with a scroll bar and green/red/grey rows."""
        frame = tk.Frame(parent, bg=GROUND)
        frame.pack(fill="both", expand=True)
        grid = ttk.Treeview(
            frame, columns=[item[0] for item in specs], show="headings",
            selectmode="browse", height=height,
        )
        for name, text, width, anchor in specs:
            grid.heading(name, text=text, anchor=anchor)
            grid.column(name, width=width, anchor=anchor, stretch=True)
        bar = ttk.Scrollbar(frame, orient="vertical", command=grid.yview)
        grid.configure(yscrollcommand=bar.set)
        grid.pack(side="left", fill="both", expand=True)
        bar.pack(side="left", fill="y")
        grid.tag_configure("up", foreground=GREEN)
        grid.tag_configure("down", foreground=RED)
        grid.tag_configure("err", foreground=MUTED)
        return grid

    table = make_table(watch_tab, [
        ("ticker", "SYMBOL", 84, "w"),
        ("price", "LAST", 92, "e"),
        ("change", "CHG", 88, "e"),
        ("percent", "%CHG", 88, "e"),
    ], 14)

    holdings_table = make_table(hold_tab, [
        ("ticker", "SYMBOL", 54, "w"),
        ("shares", "SHARES", 54, "e"),
        ("cost", "BUY", 56, "e"),
        ("price", "LAST", 56, "e"),
        ("value", "VALUE", 58, "e"),
        ("profit", "P/L", 112, "e"),
    ], 12)

    hold_box = tk.Frame(hold_tab, bg=GROUND, padx=2, pady=6)
    hold_box.pack(side="bottom", fill="x")
    hold_row = tk.Frame(hold_box, bg=GROUND)
    hold_row.pack(fill="x", pady=(0, 4))

    def hold_entry(width: int):
        return tk.Entry(
            hold_row, width=width, bg=SURFACE, fg=AMBER, insertbackground=AMBER,
            relief="flat", font=("Consolas", 9), highlightthickness=1,
            highlightbackground=BORDER, highlightcolor=AMBER,
        )

    def hold_label(text: str) -> None:
        tk.Label(
            hold_row, text=text, bg=GROUND, fg=MUTED, font=("Consolas", 8)
        ).pack(side="left", padx=(0, 3))

    hold_label("SYM")
    hold_symbol = hold_entry(6)
    hold_symbol.pack(side="left", padx=(0, 7))
    hold_label("SHARES")
    hold_shares = hold_entry(6)
    hold_shares.pack(side="left", padx=(0, 7))
    hold_label("BUY")
    hold_cost = hold_entry(7)
    hold_cost.pack(side="left", padx=(0, 7))
    tk.Button(
        hold_row, text="ADD", command=lambda: add_holding(),
        bg=AMBER, fg=GROUND, activebackground="#ffc46b", activeforeground=GROUND,
        relief="flat", bd=0, padx=10, pady=1, font=("Consolas", 8, "bold"),
        cursor="hand2",
    ).pack(side="left")

    hold_row2 = tk.Frame(hold_box, bg=GROUND)
    hold_row2.pack(fill="x")
    totals = tk.Label(
        hold_row2, text="NO HOLDINGS YET.", bg=GROUND, fg=MUTED,
        font=("Consolas", 8), anchor="w",
    )
    totals.pack(side="left", fill="x", expand=True)
    tk.Button(
        hold_row2, text="REMOVE HOLDING", command=lambda: remove_holding(),
        bg=SURFACE2, fg=MUTED, activebackground=RED, activeforeground=TEXT,
        relief="flat", bd=0, padx=8, pady=1, font=("Consolas", 8), cursor="hand2",
    ).pack(side="right")

    orders_tab = tk.Frame(notebook, bg=GROUND)
    notebook.add(orders_tab, text=" ORDERS ")

    orders_table = make_table(orders_tab, [
        ("ticker", "SYMBOL", 54, "w"),
        ("side", "SIDE", 46, "w"),
        ("kind", "TYPE", 74, "w"),
        ("shares", "QTY", 40, "e"),
        ("price", "PRICE", 70, "e"),
        ("state", "STATUS", 70, "e"),
    ], 12)
    orders_table.tag_configure("work", foreground=AMBER)
    orders_table.tag_configure("muted", foreground=MUTED)

    order_box = tk.Frame(orders_tab, bg=GROUND, padx=2, pady=6)
    order_box.pack(side="bottom", fill="x")
    order_note = tk.Label(
        order_box, text="NO ORDERS YET.", bg=GROUND, fg=MUTED,
        font=("Consolas", 8), anchor="w",
    )
    order_note.pack(side="left", fill="x", expand=True)
    tk.Button(
        order_box, text="CANCEL ORDER", command=lambda: cancel_order(),
        bg=SURFACE2, fg=MUTED, activebackground=RED, activeforeground=TEXT,
        relief="flat", bd=0, padx=8, pady=1, font=("Consolas", 8), cursor="hand2",
    ).pack(side="right")

    chart_bar = tk.Frame(right, bg=SURFACE2)
    chart_bar.pack(fill="x")
    tk.Label(
        chart_bar, text="CHART", bg=SURFACE2, fg=AMBER,
        font=("Consolas", 9, "bold"), padx=8, pady=3,
    ).pack(side="left")
    chart_title = tk.Label(
        chart_bar, text="PICK A SYMBOL", bg=SURFACE2, fg=TEXT,
        font=("Consolas", 9, "bold"), padx=4,
    )
    chart_title.pack(side="left")
    chart_info = tk.Label(
        chart_bar, text="", bg=SURFACE2, fg=MUTED, font=("Consolas", 8), padx=8
    )
    chart_info.pack(side="right")
    tk.Button(
        chart_bar, text="SELL", command=lambda: open_order("SELL"),
        bg=RED, fg=TEXT, activebackground="#ff6b7a", activeforeground=GROUND,
        relief="flat", bd=0, padx=10, pady=2, font=("Consolas", 8, "bold"),
        cursor="hand2",
    ).pack(side="right", padx=(4, 4))
    tk.Button(
        chart_bar, text="BUY", command=lambda: open_order("BUY"),
        bg=GREEN, fg=GROUND, activebackground="#3ad695", activeforeground=GROUND,
        relief="flat", bd=0, padx=10, pady=2, font=("Consolas", 8, "bold"),
        cursor="hand2",
    ).pack(side="right", padx=(4, 0))

    ranges_box = tk.Frame(right, bg=GROUND)
    ranges_box.pack(fill="x", pady=(4, 2))
    range_buttons: dict[str, tk.Button] = {}
    row = ranges_box
    for index, (label, _period, _step, _words) in enumerate(RANGES):
        if index % 6 == 0:
            row = tk.Frame(ranges_box, bg=GROUND)
            row.pack(fill="x", pady=(0, 2))
        button = tk.Button(
            row, text=label, command=lambda name=label: choose_range(name),
            font=("Consolas", 8, "bold"), relief="flat", bd=0, padx=8, pady=2,
            bg=SURFACE2, fg=MUTED,
            activebackground=AMBER, activeforeground=GROUND, cursor="hand2",
        )
        button.pack(side="left", padx=(0, 3))
        range_buttons[label] = button

    bars_row = tk.Frame(ranges_box, bg=GROUND)
    bars_row.pack(fill="x", pady=(2, 0))
    tk.Label(
        bars_row, text="BARS", bg=GROUND, fg=MUTED, font=("Consolas", 8)
    ).pack(side="left", padx=(0, 6))
    bar_buttons: dict[str, tk.Button] = {}
    for text, _period, _step, _words in BARS:
        button = tk.Button(
            bars_row, text=text, command=lambda name=text: choose_bars(name),
            font=("Consolas", 8, "bold"), relief="flat", bd=0, padx=8, pady=2,
            bg=SURFACE2, fg=MUTED,
            activebackground=AMBER, activeforeground=GROUND, cursor="hand2",
        )
        button.pack(side="left", padx=(0, 3))
        bar_buttons[text] = button

    figure = plt.Figure(figsize=(7, 4), dpi=100, facecolor=GROUND)
    canvas = FigureCanvasTkAgg(figure, master=right)
    canvas.get_tk_widget().pack(fill="both", expand=True)
    axes = figure.add_subplot(111)
    axes.set_axis_off()

    nav = {
        "mode": None, "home": None, "start": None, "base": None,
        "rect": None, "view": None,
    }
    nav_bar = tk.Frame(right, bg=GROUND, pady=3)
    nav_bar.pack(fill="x")
    nav_buttons: dict[str, tk.Button] = {}
    for text, mode in (("HOME", "home"), ("ZOOM", "zoom"), ("PAN", "pan"), ("SAVE", "save")):
        button = tk.Button(
            nav_bar, text=text, command=lambda name=mode: nav_command(name),
            font=("Consolas", 8, "bold"), relief="flat", bd=0, padx=8, pady=2,
            bg=SURFACE2, fg=MUTED,
            activebackground=AMBER, activeforeground=GROUND, cursor="hand2",
        )
        button.pack(side="left", padx=(0, 3))
        nav_buttons[mode] = button
    tk.Label(
        nav_bar, text="DRAG IN THE CHART", bg=GROUND, fg=MUTED,
        font=("Consolas", 8), padx=8,
    ).pack(side="right")

    tools = tk.Frame(right, bg=GROUND)
    tools.pack(fill="x", pady=(2, 0))
    kind_buttons: dict[str, tk.Button] = {}
    for text, kind in CHART_KINDS:
        button = tk.Button(
            tools, text=text, command=lambda name=kind: choose_kind(name),
            font=("Consolas", 8, "bold"), relief="flat", bd=0, padx=8, pady=2,
            bg=SURFACE2, fg=MUTED,
            activebackground=AMBER, activeforeground=GROUND, cursor="hand2",
        )
        button.pack(side="left", padx=(0, 3))
        kind_buttons[kind] = button

    tk.Frame(tools, bg=BORDER, width=1, height=16).pack(side="left", padx=8, fill="y")

    def paint_draw() -> None:
        on = chart_state["draw"]
        draw_button.config(bg=AMBER if on else SURFACE2, fg=GROUND if on else MUTED)

    def toggle_draw() -> None:
        chart_state["draw"] = not chart_state["draw"]
        chart_state["pending"] = None
        paint_draw()
        render()
        log("WINDOW draw %s" % ("on" if chart_state["draw"] else "off"))

    def clear_lines() -> None:
        chart_state["lines"] = []
        chart_state["pending"] = None
        render()
        log("WINDOW lines cleared")

    draw_button = tk.Button(
        tools, text="TREND LINE", command=toggle_draw,
        font=("Consolas", 8, "bold"), relief="flat", bd=0, padx=8, pady=2,
        bg=SURFACE2, fg=MUTED,
        activebackground=AMBER, activeforeground=GROUND, cursor="hand2",
    )
    draw_button.pack(side="left", padx=(0, 3))
    tk.Button(
        tools, text="CLEAR", command=clear_lines,
        font=("Consolas", 8, "bold"), relief="flat", bd=0, padx=8, pady=2,
        bg=SURFACE2, fg=MUTED,
        activebackground=AMBER, activeforeground=GROUND, cursor="hand2",
    ).pack(side="left", padx=(0, 3))
    tk.Label(
        tools, text="TREND LINE: 2 CLICKS", bg=GROUND, fg=MUTED,
        font=("Consolas", 8), padx=8,
    ).pack(side="right")

    cross: dict = {"v": None, "h": None, "text": None}

    def add_crosshair(new_axes) -> None:
        """New chart, new crosshair lines. Old ones die with the old chart."""
        # The crosshair starts at 0, which is 1970 on a date axis. Keep the
        # chart limits as they are, or the chart would show 50 years of nothing.
        xlim = new_axes.get_xlim()
        ylim = new_axes.get_ylim()
        cross["v"] = new_axes.axvline(
            0, color=MUTED, linewidth=0.7, linestyle="--", visible=False
        )
        cross["h"] = new_axes.axhline(
            0, color=MUTED, linewidth=0.7, linestyle="--", visible=False
        )
        cross["text"] = new_axes.text(
            0.01, 0.99, "", transform=new_axes.transAxes, va="top", ha="left",
            fontsize=8, color=AMBER, family="Consolas",
            bbox={"boxstyle": "round,pad=0.3", "facecolor": SURFACE, "edgecolor": BORDER},
            visible=False,
        )
        new_axes.set_xlim(xlim)
        new_axes.set_ylim(ylim)

    def render() -> None:
        """Draw the current chart data, kinds and lines."""
        data = chart_state["shown"]
        if data is None:
            return
        new_axes = draw_chart(
            figure, data, chart_state["kind"], chart_state["lines"], chart_state["pending"]
        )
        add_crosshair(new_axes)
        chart_state["axes"] = new_axes
        # The full view of the data. HOME goes back to it.
        nav["home"] = (new_axes.get_xlim(), new_axes.get_ylim())
        if nav.get("view") is not None:
            new_axes.set_xlim(nav["view"][0])
            new_axes.set_ylim(nav["view"][1])
        canvas.draw_idle()

    def save_now() -> None:
        """Keep the symbols, range, chart type and lines for the next start."""
        save_state(
            {
                "symbols": symbols,
                "range": chart_state["label"],
                "kind": chart_state["kind"],
                "bars": chart_state["bars"],
                "lines": {
                    name: rows for name, rows in lines_by_symbol.items() if rows
                },
                "portfolio": portfolio,
                "orders": orders,
                "realised": hold["realised"],
                "cash": hold["cash"],
            }
        )

    def show_tape() -> None:
        """The market tape under the top bar."""
        for widget in tape.winfo_children():
            widget.destroy()
        quotes = state["quotes"] or {}
        for symbol in symbols[:8]:
            quote = quotes.get(symbol)
            if quote is None:
                text, color = "%s ..." % symbol, MUTED
            else:
                arrow = "\u25b2" if quote["change"] >= 0 else "\u25bc"
                text = "%s %.2f %s%.2f%%" % (
                    symbol, quote["price"], arrow, abs(quote["percent"])
                )
                color = GREEN if quote["change"] >= 0 else RED
            label = tk.Label(
                tape, text=text, bg=SURFACE2, fg=color, font=("Consolas", 9),
                padx=10, pady=3, cursor="hand2",
            )
            label.pack(side="left")
            label.bind("<Button-1>", lambda _event, name=symbol: pick_symbol(name))

    def pick_symbol(name: str) -> None:
        if table.exists(name):
            table.selection_set(name)
            table.see(name)
        else:
            load_chart(name)

    def show_holdings() -> None:
        """Fill the portfolio table and show the totals."""
        quotes = state["quotes"] or {}
        errors = state["errors"] or {}
        total_value = 0.0
        total_spent = 0.0
        for name, holding in portfolio.items():
            shares = holding["shares"]
            cost = holding["cost"]
            spent = shares * cost
            quote = quotes.get(name)
            if quote is not None:
                value = shares * quote["price"]
                profit = value - spent
                percent = (profit / spent * 100.0) if spent else 0.0
                tag = "up" if profit >= 0 else "down"
                values = (
                    name,
                    "%g" % shares,
                    "%.2f" % cost,
                    "%.2f" % quote["price"],
                    "%.2f" % value,
                    "%+.2f (%+.0f%%)" % (profit, percent),
                )
                total_value += value
                total_spent += spent
            elif name in errors:
                values, tag = (name, "%g" % shares, "%.2f" % cost, "--", "--", "--"), "err"
            else:
                values, tag = (name, "%g" % shares, "%.2f" % cost, "...", "...", "..."), "err"

            if holdings_table.exists(name):
                holdings_table.item(name, values=values, tags=(tag,))
            else:
                holdings_table.insert("", "end", iid=name, values=values, tags=(tag,))

        for iid in holdings_table.get_children():
            if iid not in portfolio:
                holdings_table.delete(iid)

        realised = hold["realised"]
        free = buying_power(hold["cash"], orders, quotes)
        equity = hold["cash"] + total_value
        parts = [
            "CASH %.2f" % hold["cash"],
            "BUYING POWER %.2f" % free,
            "HOLDINGS %.2f" % total_value,
            "EQUITY %.2f" % equity,
        ]
        if portfolio:
            held_profit = total_value - total_spent
            percent = (held_profit / total_spent * 100.0) if total_spent else 0.0
            parts.append("OPEN P/L %+.2f (%+.1f%%)" % (held_profit, percent))
        if realised:
            parts.append("REALISED %+.2f" % realised)
        totals.config(
            text="   ".join(parts), fg=GREEN if equity >= START_CASH else RED
        )
        show_account()

    orders_view: dict[str, dict] = {}

    def show_orders() -> None:
        """Fill the orders table: working orders first, then the last results."""
        for iid in orders_table.get_children():
            orders_table.delete(iid)
        orders_view.clear()
        rows = orders[-30:]
        for index, order in enumerate(rows):
            iid = "o%d" % index
            price = order_price_text(order)
            if order["status"] == "FILLED" and order.get("fill"):
                price = "@ %.2f" % order["fill"]
            if order["status"] == "WORKING":
                tag = "work"
            elif order["status"] == "FILLED":
                tag = "up" if order["side"] == "BUY" else "down"
            else:
                tag = "muted"
            orders_table.insert("", "end", iid=iid, values=(
                order["symbol"], order["side"], order["kind"].upper(),
                "%g" % order["shares"], price, order["status"],
            ), tags=(tag,))
            orders_view[iid] = order
        working = sum(1 for order in orders if order["status"] == "WORKING")
        if not rows:
            order_note.config(
                text="NO ORDERS YET. USE THE BUY OR SELL BUTTON ON THE CHART.", fg=MUTED
            )
        else:
            order_note.config(
                text="%d WORKING \u00b7 %d IN THE LIST \u00b7 PRESS DELETE TO CANCEL"
                % (working, len(rows)),
                fg=MUTED,
            )

    def cancel_order() -> None:
        """Cancel the working order picked in the table."""
        choice = orders_table.selection()
        if not choice:
            order_note.config(text="PICK A WORKING ORDER FIRST.", fg=RED)
            return
        order = orders_view.get(choice[0])
        if order is None or order["status"] != "WORKING":
            order_note.config(text="ONLY A WORKING ORDER CAN BE CANCELLED.", fg=RED)
            return
        order["status"] = "CANCELLED"
        save_now()
        show_orders()
        log("WINDOW order cancelled %s %s" % (order["side"], order["symbol"]))

    def check_orders() -> None:
        """Fill working orders against the newest quotes."""
        quotes = state["quotes"] or {}
        if not quotes:
            return
        filled = False
        moved = False
        for order in orders:
            if order["status"] != "WORKING":
                continue
            quote = quotes.get(order["symbol"])
            if quote is None:
                continue
            price = quote["price"]
            before = order.get("triggered")
            fill = order_fills(order, price)
            if order.get("triggered") != before:
                moved = True
                log("WINDOW order triggered %s %s" % (order["side"], order["symbol"]))
            if fill is None:
                continue
            try:
                gain = fill_holding(portfolio, order, fill, hold)
            except ValueError as exc:
                order["status"] = "REJECTED"
                order["fill"] = None
                filled = True
                log("WINDOW order rejected %s %s: %s" % (order["side"], order["symbol"], exc))
                continue
            order["status"] = "FILLED"
            order["fill"] = float(fill)
            hold["realised"] += gain
            filled = True
            log(
                "WINDOW order filled %s %s %s %g at %.2f"
                % (order["side"], order["symbol"], order["kind"], order["shares"], fill)
            )
        if filled:
            save_now()
            show_orders()
            show_holdings()
            status.config(text="ORDER FILLED \u00b7 BOOK UPDATED", fg=AMBER)
            load()
        elif moved:
            save_now()
            show_orders()

    def open_order(side: str) -> None:
        """The order ticket. The symbol comes from the chart, so nobody types it."""
        symbol = chart_state.get("current")
        if not symbol:
            status.config(text="SHOW A CHART FIRST, THEN PRESS BUY OR SELL.", fg=RED)
            return
        quote = (state["quotes"] or {}).get(symbol)
        data = chart_state.get("shown")
        if quote is not None:
            last = quote["price"]
        elif data is not None and data["symbol"] == symbol:
            last = data["values"][-1]
        else:
            last = None

        win = tk.Toplevel(root)
        win.title("%s %s" % (side, symbol))
        win.configure(bg=GROUND)
        win.transient(root)
        win.resizable(False, False)
        win.geometry("+%d+%d" % (root.winfo_rootx() + 210, root.winfo_rooty() + 100))

        top = tk.Frame(win, bg=SURFACE2, padx=10, pady=6)
        top.pack(fill="x")
        tk.Label(
            top, text="%s %s" % (side, symbol), bg=SURFACE2,
            fg=GREEN if side == "BUY" else RED, font=("Consolas", 12, "bold"),
        ).pack(side="left")
        free_cash = buying_power(hold["cash"], orders, state["quotes"] or {})
        tk.Label(
            top,
            text=(
                ("LAST %.2f" % last) if last is not None else "LAST ..."
            ) + "  \u00b7  BUYING POWER %.2f" % free_cash,
            bg=SURFACE2, fg=TEXT, font=("Consolas", 9),
        ).pack(side="right")

        body = tk.Frame(win, bg=GROUND, padx=12, pady=10)
        body.pack(fill="both", expand=True)
        tk.Label(
            body, text="ORDER TYPE", bg=GROUND, fg=MUTED, font=("Consolas", 8)
        ).grid(row=0, column=0, columnspan=3, sticky="w")
        type_box = tk.Frame(body, bg=GROUND)
        type_box.grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 8))

        def make_entry(width: int):
            return tk.Entry(
                body, width=width, bg=SURFACE, fg=AMBER, insertbackground=AMBER,
                relief="flat", font=("Consolas", 10), highlightthickness=1,
                highlightbackground=BORDER, highlightcolor=AMBER,
                disabledbackground=GROUND, disabledforeground=MUTED,
            )

        label_qty = tk.Label(body, text="QTY", bg=GROUND, fg=AMBER, font=("Consolas", 8))
        label_qty.grid(row=2, column=0, sticky="w")
        label_limit = tk.Label(body, text="LIMIT", bg=GROUND, fg=MUTED, font=("Consolas", 8))
        label_limit.grid(row=2, column=1, sticky="w", padx=(8, 0))
        label_stop = tk.Label(body, text="STOP", bg=GROUND, fg=MUTED, font=("Consolas", 8))
        label_stop.grid(row=2, column=2, sticky="w", padx=(8, 0))

        qty = make_entry(7)
        qty.grid(row=3, column=0, sticky="w", pady=(0, 8))
        qty.insert(0, "1")
        limit_box = make_entry(9)
        limit_box.grid(row=3, column=1, sticky="w", padx=(8, 0), pady=(0, 8))
        stop_box = make_entry(9)
        stop_box.grid(row=3, column=2, sticky="w", padx=(8, 0), pady=(0, 8))
        if last is not None:
            limit_box.insert(0, "%.2f" % last)
            stop_box.insert(0, "%.2f" % last)

        note = tk.Label(
            body, text="", bg=GROUND, fg=MUTED, font=("Consolas", 8), anchor="w",
            wraplength=330, justify="left",
        )
        note.grid(row=4, column=0, columnspan=3, sticky="w", pady=(0, 8))

        chosen = {"kind": "market"}
        type_buttons: dict[str, tk.Button] = {}

        def use_limit() -> bool:
            return chosen["kind"] in ("limit", "stop limit")

        def use_stop() -> bool:
            return chosen["kind"] in ("stop", "stop limit")

        def read_price(box) -> float | None:
            try:
                value = float(box.get().strip().replace(",", "."))
            except ValueError:
                return None
            return value if value > 0 else None

        def estimate(_event=None) -> None:
            reference = last
            if use_limit() and read_price(limit_box) is not None:
                reference = read_price(limit_box)
            elif chosen["kind"] == "stop" and read_price(stop_box) is not None:
                reference = read_price(stop_box)
            try:
                size = float(qty.get().strip().replace(",", "."))
            except ValueError:
                size = 0.0
            if reference is None or size <= 0:
                note.config(text="", fg=MUTED)
                return
            note.config(
                text="%s %g AT ABOUT %.2f = %.2f" % (side, size, reference, size * reference),
                fg=MUTED,
            )

        def paint_types() -> None:
            for name, button in type_buttons.items():
                on = name == chosen["kind"]
                button.config(bg=AMBER if on else SURFACE2, fg=GROUND if on else MUTED)

        def pick_kind(kind: str) -> None:
            chosen["kind"] = kind
            paint_types()
            limit_box.config(state="normal" if use_limit() else "disabled")
            stop_box.config(state="normal" if use_stop() else "disabled")
            label_limit.config(fg=AMBER if use_limit() else MUTED)
            label_stop.config(fg=AMBER if use_stop() else MUTED)
            estimate()

        for text, kind in ORDER_TYPES:
            button = tk.Button(
                type_box, text=text, command=lambda name=kind: pick_kind(name),
                font=("Consolas", 8, "bold"), relief="flat", bd=0, padx=7, pady=2,
                bg=SURFACE2, fg=MUTED, activebackground=AMBER, activeforeground=GROUND,
                cursor="hand2",
            )
            button.pack(side="left", padx=(0, 4))
            type_buttons[kind] = button

        def submit(_event=None) -> None:
            kind = chosen["kind"]
            try:
                size = float(qty.get().strip().replace(",", "."))
            except ValueError:
                note.config(text="QTY MUST BE A NUMBER.", fg=RED)
                return
            if size <= 0:
                note.config(text="QTY MUST BE ABOVE 0.", fg=RED)
                return
            limit_price = None
            stop_price = None
            if use_limit():
                limit_price = read_price(limit_box)
                if limit_price is None:
                    note.config(text="TYPE A LIMIT PRICE ABOVE 0.", fg=RED)
                    return
            if use_stop():
                stop_price = read_price(stop_box)
                if stop_price is None:
                    note.config(text="TYPE A STOP PRICE ABOVE 0.", fg=RED)
                    return
            if side == "SELL":
                held = float(portfolio.get(symbol, {}).get("shares", 0.0))
                waiting = sum(
                    o["shares"] for o in orders
                    if o["status"] == "WORKING" and o["side"] == "SELL" and o["symbol"] == symbol
                )
                free = held - waiting
                if size > free + 1e-9:
                    note.config(
                        text="YOU HAVE %g SHARES FREE TO SELL. %g ARE IN WORKING ORDERS."
                        % (max(free, 0.0), waiting),
                        fg=RED,
                    )
                    return
            if side == "BUY":
                quotes_now = state["quotes"] or {}
                reserve = sum(order_reserve(o, quotes_now) for o in orders)
                reference = limit_price or stop_price or last or 0.0
                need = size * reference
                if need + reserve > hold["cash"] + 1e-9:
                    note.config(
                        text=(
                            "NOT ENOUGH CASH. THIS BUY NEEDS %.2f. "
                            "BUYING POWER IS %.2f."
                        )
                        % (need, hold["cash"] - reserve),
                        fg=RED,
                    )
                    return
            orders.append({
                "symbol": symbol, "side": side, "kind": kind, "shares": size,
                "limit": limit_price, "stop": stop_price, "status": "WORKING",
                "fill": None, "triggered": False,
                "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
            })
            win.destroy()
            save_now()
            show_orders()
            notebook.select(orders_tab)
            status.config(
                text="%s %s %g SHARES SENT" % (side, symbol, size),
                fg=GREEN if side == "BUY" else RED,
            )
            log(
                "WINDOW order %s %s %s shares=%g limit=%s stop=%s"
                % (side, symbol, kind, size, limit_price, stop_price)
            )
            check_orders()

        buttons = tk.Frame(body, bg=GROUND)
        buttons.grid(row=5, column=0, columnspan=3, sticky="we")
        tk.Button(
            buttons, text="PLACE ORDER", command=lambda: submit(),
            bg=AMBER, fg=GROUND, activebackground="#ffc46b", activeforeground=GROUND,
            relief="flat", bd=0, padx=12, pady=3, font=("Consolas", 9, "bold"),
            cursor="hand2",
        ).pack(side="left")
        tk.Button(
            buttons, text="CANCEL", command=win.destroy,
            bg=SURFACE2, fg=MUTED, activebackground=RED, activeforeground=TEXT,
            relief="flat", bd=0, padx=12, pady=3, font=("Consolas", 9), cursor="hand2",
        ).pack(side="left", padx=(6, 0))

        for box in (qty, limit_box, stop_box):
            box.bind("<Return>", submit)
            box.bind("<KeyRelease>", estimate)
        win.bind("<Return>", submit)
        win.bind("<Escape>", lambda _event: win.destroy())
        pick_kind("market")
        qty.focus_set()

    def show_rows() -> None:
        quotes = state["quotes"] or {}
        errors = state["errors"] or {}
        for symbol in symbols:
            if symbol in quotes:
                q = quotes[symbol]
                tag = "up" if q["change"] >= 0 else "down"
                values = (
                    symbol,
                    "%.2f" % q["price"],
                    "%+.2f" % q["change"],
                    "%+.2f%%" % q["percent"],
                )
            elif symbol in errors:
                values, tag = (symbol, "--", "NO DATA", ""), "err"
            else:
                values, tag = (symbol, "...", "", ""), "err"

            if table.exists(symbol):
                table.item(symbol, values=values, tags=(tag,))
            else:
                table.insert("", "end", iid=symbol, values=values, tags=(tag,))

        for iid in table.get_children():
            if iid not in symbols:
                table.delete(iid)
        show_tape()
        show_holdings()

    def apply_result() -> None:
        state["busy"] = False
        errors = state["errors"] or {}
        quotes = state["quotes"] or {}
        show_rows()
        show_header()
        check_orders()
        if state.get("again"):
            # A symbol was added while this load was running. Load again.
            state["again"] = False
            load()
        if quotes:
            text = "UPDATED %s \u00b7 %d SYMBOLS" % (datetime.now().strftime("%H:%M:%S"), len(quotes))
            if errors:
                text += " \u00b7 %d FAILED" % len(errors)
            status.config(text=text, fg=MUTED)
        else:
            status.config(text="NO DATA \u00b7 CHECK THE INTERNET", fg=RED)
        log("WINDOW result quotes=%d errors=%s" % (len(quotes), sorted(errors)))

    def poll(generation: int) -> None:
        if generation != state["generation"]:
            return
        if state["quotes"] is not None or state["errors"] is not None:
            apply_result()
            return
        root.after(150, poll, generation)

    def worker(generation: int, wanted: list[str]) -> None:
        try:
            quotes, errors = fetch_quotes(wanted)
        except BaseException as exc:
            quotes, errors = {}, {s: str(exc) for s in wanted}
            log("WINDOW fetch error\n" + traceback.format_exc())
        if generation != state["generation"]:
            log("WINDOW late result dropped")
            return
        state["quotes"], state["errors"] = quotes, errors

    def give_up(generation: int) -> None:
        if generation != state["generation"] or not state["busy"]:
            return
        if state["quotes"] is not None or state["errors"] is not None:
            return
        state["quotes"] = {}
        state["errors"] = {
            s: "No answer from Yahoo Finance." for s in state.get("wanted") or symbols
        }
        apply_result()
        log("WINDOW gave up after %d s" % FETCH_TIMEOUT_S)

    def load() -> None:
        if state["busy"]:
            state["again"] = True
            return
        show_rows()
        state["busy"] = True
        state["quotes"] = None
        state["errors"] = None
        generation = state["generation"] = state["generation"] + 1
        wanted = all_symbols()
        state["wanted"] = wanted
        status.config(text="REFRESHING %d SYMBOLS..." % len(wanted), fg=MUTED)
        threading.Thread(target=worker, args=(generation, wanted), daemon=True).start()
        root.after(150, poll, generation)
        root.after(FETCH_TIMEOUT_S * 1000, give_up, generation)

    def show_header() -> None:
        """Write the chart header. The last price is the same one the quotes use."""
        data = chart_state.get("shown")
        if data is None:
            return
        quote = (state["quotes"] or {}).get(data["symbol"])
        if quote is not None:
            price = quote["price"]
        else:
            price = data["values"][-1]
        points = len(data["values"])
        chart_title.config(text=data["symbol"], fg=TEXT)
        chart_info.config(
            text="LAST %.2f \u00b7 %d %s \u00b7 %s"
            % (
                price, points,
                "PRICES" if data["step"] == "1d" else "POINTS",
                data["words"].upper(),
            )
        )

    def show_chart() -> None:
        data = chart_state["data"]
        error = chart_state["error"]
        chart_state["symbol"] = None
        if error is not None:
            chart_title.config(text="NO CHART", fg=RED)
            chart_info.config(text="CHECK THE INTERNET")
            figure.clear()
            bad = figure.add_subplot(111)
            bad.set_axis_off()
            bad.set_facecolor(GROUND)
            canvas.draw_idle()
            chart_state["shown"] = None
            log("WINDOW chart failed: %r" % (error,))
            return
        if data is None:
            return
        chart_state["shown"] = data
        chart_state["current"] = data["symbol"]
        chart_state["lines"] = lines_by_symbol.setdefault(data["symbol"], [])
        render()
        new_axes = chart_state.get("axes")
        if new_axes is not None:
            nav["home"] = (new_axes.get_xlim(), new_axes.get_ylim())
        show_header()
        log(
            "WINDOW chart shown symbol=%s rows=%d kind=%s"
            % (data["symbol"], len(data["values"]), chart_state["kind"])
        )

    def chart_poll(generation: int, symbol: str) -> None:
        if generation != chart_state["generation"] or symbol != chart_state["symbol"]:
            return
        if chart_state["data"] is not None or chart_state["error"] is not None:
            if generation == chart_state["generation"]:
                show_chart()
            return
        root.after(150, chart_poll, generation, symbol)

    def chart_worker(
        generation: int,
        symbol: str,
        period: str,
        step: str,
        words: str,
        merge: int = 1,
        download_step: str | None = None,
    ) -> None:
        started = time.time()
        try:
            data, error = fetch_history(
                symbol, period, step, words, merge, download_step
            ), None
        except BaseException as exc:
            data, error = None, exc
            log("WINDOW chart error\n" + traceback.format_exc())
        if generation != chart_state["generation"] or symbol != chart_state["symbol"]:
            log("WINDOW late chart dropped %s" % symbol)
            return
        if data is not None:
            chart_state["cache"][(symbol, period, step)] = data
        chart_state["data"], chart_state["error"] = data, error
        log("WINDOW chart fetched %s in %.1fs" % (symbol, time.time() - started))

    def chart_give_up(generation: int, symbol: str) -> None:
        if generation != chart_state["generation"] or symbol != chart_state["symbol"]:
            return
        if chart_state["data"] is not None or chart_state["error"] is not None:
            return
        chart_state["error"] = TimeoutError("No answer from Yahoo Finance.")
        show_chart()

    def load_chart(symbol: str, force: bool = False) -> None:
        """Show the chart of one symbol. The cache is used unless force is set."""
        if not symbol:
            return
        chart_state["symbol"] = symbol
        chart_state["data"] = None
        chart_state["shown"] = None
        chart_state["error"] = None
        chart_state["generation"] = chart_state["generation"] + 1
        generation = chart_state["generation"]
        period = chart_state["period"]
        step = chart_state["step"]
        words = chart_state["words"]
        merge, download_step = 1, step
        bars = chart_state.get("bars", DEFAULT_BARS)
        if bars != DEFAULT_BARS:
            period, _label, step, words, merge, download_step = BAR_SETTINGS[bars]

        if not force:
            cached = chart_state["cache"].get((symbol, period, step))
            if cached is not None:
                chart_state["data"] = cached
                show_chart()
                return

        chart_title.config(text="LOADING %s..." % symbol, fg=MUTED)
        chart_info.config(text="")
        threading.Thread(
            target=chart_worker,
            args=(generation, symbol, period, step, words, merge, download_step),
            daemon=True,
        ).start()
        root.after(150, chart_poll, generation, symbol)
        root.after(CHART_TIMEOUT_S * 1000, chart_give_up, generation, symbol)

    def paint_range(label: str) -> None:
        for name, button in range_buttons.items():
            active = name == label
            button.config(
                bg=AMBER if active else SURFACE2,
                fg=GROUND if active else MUTED,
            )

    def paint_kind(kind: str) -> None:
        for name, button in kind_buttons.items():
            active = name == kind
            button.config(
                bg=AMBER if active else SURFACE2,
                fg=GROUND if active else MUTED,
            )

    def paint_bars(text: str) -> None:
        for name, button in bar_buttons.items():
            active = name == text
            button.config(
                bg=AMBER if active else SURFACE2,
                fg=GROUND if active else MUTED,
            )

    def choose_bars(text: str) -> None:
        """Pick the bar size. A minute bar brings its own fit range."""
        chart_state["bars"] = text
        paint_bars(text)
        if text == DEFAULT_BARS:
            period, step, words = RANGE_BY_LABEL[chart_state["label"]]
            chart_state.update(period=period, step=step, words=words)
            paint_range(chart_state["label"])
        else:
            period, label, step, words, _merge, _download = BAR_SETTINGS[text]
            chart_state.update(label=label, period=period, step=step, words=words)
            paint_range(label)
        save_now()
        log("WINDOW bars %s range=%s" % (text, chart_state["label"]))
        nav["view"] = None
        choice = table.selection()
        if choice:
            load_chart(choice[0], force=True)

    def choose_range(label: str) -> None:
        period, step, words = RANGE_BY_LABEL[label]
        chart_state.update(
            label=label, period=period, step=step, words=words, bars=DEFAULT_BARS
        )
        paint_range(label)
        paint_bars(DEFAULT_BARS)
        save_now()
        log("WINDOW range %s" % label)
        nav["view"] = None
        choice = table.selection()
        if choice:
            load_chart(choice[0])
        else:
            chart_title.config(text="PICK A SYMBOL", fg=TEXT)
            chart_info.config(text="")

    def choose_kind(kind: str) -> None:
        chart_state["kind"] = kind
        paint_kind(kind)
        save_now()
        render()
        log("WINDOW kind %s" % kind)

    def paint_nav() -> None:
        for name, button in nav_buttons.items():
            active = nav["mode"] == name
            button.config(
                bg=AMBER if active else SURFACE2,
                fg=GROUND if active else MUTED,
            )

    def drop_rect() -> None:
        rect = nav.get("rect")
        if rect is not None:
            try:
                rect.remove()
            except Exception:
                pass
            nav["rect"] = None

    def nav_command(mode: str) -> None:
        """Home resets the view. Zoom, pan and save work on the chart."""
        if mode == "home":
            if nav["home"] is not None:
                axes_view = chart_state.get("axes")
                if axes_view is not None:
                    axes_view.set_xlim(nav["home"][0])
                    axes_view.set_ylim(nav["home"][1])
                    canvas.draw_idle()
            nav["view"] = None
            log("WINDOW chart home")
            return
        if mode == "save":
            if chart_state["shown"] is None:
                return
            name = (chart_state["current"] or "chart").replace("/", "_")
            path = filedialog.asksaveasfilename(
                title="Save chart", defaultextension=".png",
                initialfile=name + ".png", filetypes=[("PNG image", "*.png")],
            )
            if path:
                figure.savefig(path, facecolor=figure.get_facecolor(), dpi=150)
                status.config(text="SAVED " + os.path.basename(path).upper(), fg=GREEN)
                log("WINDOW chart saved %s" % path)
            return
        nav["mode"] = None if nav["mode"] == mode else mode
        nav["start"] = None
        nav["base"] = None
        drop_rect()
        paint_nav()
        log("WINDOW chart mode %s" % (nav["mode"] or "off"))

    def on_move(event) -> None:
        """Zoom box, pan, and the crosshair under the mouse."""
        view = chart_state.get("axes")
        if view is None:
            return
        if nav["mode"] == "zoom" and nav["start"] is not None:
            if event.inaxes is not None and event.xdata is not None:
                x0, y0 = nav["start"]
                rect = nav["rect"]
                if rect is not None:
                    rect.set_width(float(event.xdata) - x0)
                    rect.set_height(float(event.ydata) - y0)
                    canvas.draw_idle()
            return
        if nav["mode"] == "pan" and nav["start"] is not None and nav["base"] is not None:
            if event.inaxes is not None and event.xdata is not None:
                dx = nav["start"][0] - float(event.xdata)
                dy = nav["start"][1] - float(event.ydata)
                (x0, x1), (y0, y1) = nav["base"]
                view.set_xlim(x0 + dx, x1 + dx)
                view.set_ylim(y0 + dy, y1 + dy)
                canvas.draw_idle()
            return

        if event.inaxes is None or event.xdata is None or chart_state["shown"] is None:
            for name in ("v", "h", "text"):
                if cross[name] is not None:
                    cross[name].set_visible(False)
            canvas.draw_idle()
            return
        data = chart_state["shown"]
        stamp = mdates.num2date(event.xdata)
        when = stamp.strftime("%d %b %Y") if data["step"] == "1d" else stamp.strftime("%d %b %H:%M")
        cross["v"].set_xdata([event.xdata, event.xdata])
        cross["h"].set_ydata([event.ydata, event.ydata])
        cross["text"].set_text("%s   %.2f" % (when, event.ydata))
        for name in ("v", "h", "text"):
            cross[name].set_visible(True)
        canvas.draw_idle()

    def on_press(event) -> None:
        """Start a zoom box or a pan, or put a point of a trend line."""
        view = chart_state.get("axes")
        if view is None or event.inaxes is None or event.xdata is None:
            return
        if nav["mode"] == "zoom":
            nav["start"] = (float(event.xdata), float(event.ydata))
            rect = Rectangle(
                (event.xdata, event.ydata), 0, 0, facecolor=AMBER, alpha=0.15,
                edgecolor=AMBER, linewidth=1,
            )
            view.add_patch(rect)
            nav["rect"] = rect
            return
        if nav["mode"] == "pan":
            nav["start"] = (float(event.xdata), float(event.ydata))
            nav["base"] = (view.get_xlim(), view.get_ylim())
            return
        if not chart_state["draw"]:
            return
        point = (float(event.xdata), float(event.ydata))
        pending = chart_state["pending"]
        if pending is None:
            chart_state["pending"] = point
            log("WINDOW line start %.2f" % point[1])
        else:
            chart_state["lines"].append((pending[0], pending[1], point[0], point[1]))
            chart_state["pending"] = None
            save_now()
            log("WINDOW line done %.2f to %.2f" % (pending[1], point[1]))
        render()

    def on_release(event) -> None:
        """Finish a zoom box or a pan."""
        view = chart_state.get("axes")
        if view is None:
            return
        if nav["mode"] == "pan":
            if nav["start"] is not None:
                nav["view"] = (view.get_xlim(), view.get_ylim())
            nav["start"] = None
            nav["base"] = None
            return
        if nav["mode"] != "zoom" or nav["start"] is None:
            return
        x0, y0 = nav["start"]
        nav["start"] = None
        drop_rect()
        if event.inaxes is None or event.xdata is None:
            return
        x1, y1 = float(event.xdata), float(event.ydata)
        if abs(x1 - x0) < 1e-9 or abs(y1 - y0) < 1e-9:
            return
        view.set_xlim(min(x0, x1), max(x0, x1))
        view.set_ylim(min(y0, y1), max(y0, y1))
        nav["view"] = (view.get_xlim(), view.get_ylim())
        canvas.draw_idle()
        log("WINDOW chart zoom")

    def on_select(_event=None) -> None:
        choice = table.selection()
        if choice:
            nav["view"] = None
            load_chart(choice[0])

    def add_symbol(explicit: str | None = None) -> None:
        text = (explicit if explicit is not None else entry.get()).strip().upper()
        if not text:
            return
        entry.delete(0, "end")
        if text in symbols:
            pick_symbol(text)
            return
        symbols.append(text)
        save_now()
        show_rows()
        pick_symbol(text)
        load()
        nav["view"] = None
        load_chart(text)

    def remove_selected() -> None:
        choice = table.selection()
        if not choice:
            return
        symbol = choice[0]
        if symbol in symbols:
            symbols.remove(symbol)
        if table.exists(symbol):
            table.delete(symbol)
        chart_state["lines"] = []
        lines_by_symbol.pop(symbol, None)
        save_now()
        show_tape()
        show_holdings()
        log("WINDOW removed %s" % symbol)

    def add_holding() -> None:
        """Add or change one holding from the three boxes."""
        name = hold_symbol.get().strip().upper()
        shares_text = hold_shares.get().strip().replace(",", ".")
        cost_text = hold_cost.get().strip().replace(",", ".")
        if not name:
            totals.config(text="TYPE A SYMBOL FIRST.", fg=RED)
            return
        try:
            shares = float(shares_text)
            cost = float(cost_text)
        except ValueError:
            totals.config(text="SHARES AND BUY PRICE MUST BE NUMBERS.", fg=RED)
            return
        if shares <= 0 or cost < 0:
            totals.config(text="SHARES MUST BE ABOVE 0. BUY PRICE CANNOT BE BELOW 0.", fg=RED)
            return

        portfolio[name] = {"shares": shares, "cost": cost}
        for box in (hold_symbol, hold_shares, hold_cost):
            box.delete(0, "end")
        save_now()
        show_holdings()
        notebook.select(hold_tab)
        load()
        log("WINDOW holding %s shares=%g buy=%.2f" % (name, shares, cost))

    def remove_holding() -> None:
        """Remove the holding picked in the portfolio table."""
        choice = holdings_table.selection()
        if not choice:
            return
        name = choice[0]
        portfolio.pop(name, None)
        save_now()
        show_holdings()
        log("WINDOW holding removed %s" % name)

    def on_hold_select(_event=None) -> None:
        choice = holdings_table.selection()
        if choice:
            nav["view"] = None
            load_chart(choice[0])

    def reset_saved() -> None:
        """Delete the saved view and go back to the start symbols and settings."""
        if not messagebox.askyesno(
            "Clear saved data",
            "Remove the saved symbols, holdings, range, chart type and trend lines?\n"
            "The app goes back to the start view.",
        ):
            return
        clear_state()
        symbols[:] = list(DEFAULT_WATCHLIST)
        lines_by_symbol.clear()
        portfolio.clear()
        orders.clear()
        hold["realised"] = 0.0
        hold["cash"] = START_CASH
        show_holdings()
        show_orders()
        chart_state.update(
            label=DEFAULT_RANGE,
            period=RANGE_BY_LABEL[DEFAULT_RANGE][0],
            step=RANGE_BY_LABEL[DEFAULT_RANGE][1],
            words=RANGE_BY_LABEL[DEFAULT_RANGE][2],
            kind=DEFAULT_KIND,
            lines=[],
            pending=None,
            draw=False,
            current=None,
            shown=None,
        )
        chart_state["bars"] = DEFAULT_BARS
        paint_range(DEFAULT_RANGE)
        paint_bars(DEFAULT_BARS)
        paint_kind(DEFAULT_KIND)
        paint_draw()
        nav["mode"] = None
        nav["home"] = None
        nav["view"] = None
        drop_rect()
        paint_nav()
        show_rows()
        load()
        load_chart(symbols[0], force=True)
        table.selection_set(symbols[0])
        table.focus(symbols[0])
        log("WINDOW state cleared")

    def tick_clock() -> None:
        clock.config(text=datetime.now().strftime("%a %d %b %Y   %H:%M:%S"))
        root.after(1000, tick_clock)

    def quote_tick() -> None:
        """Prices refresh on their own. The user does not press a button."""
        load()
        root.after(AUTO_QUOTE_SECONDS * 1000, quote_tick)

    def chart_tick() -> None:
        """The selected chart refreshes on its own, at a slower pace."""
        if chart_state["current"]:
            load_chart(chart_state["current"], force=True)
        root.after(AUTO_CHART_SECONDS * 1000, chart_tick)

    entry.bind("<Return>", lambda _event: add_symbol())
    table.bind("<Delete>", lambda _event: remove_selected())
    table.bind("<<TreeviewSelect>>", on_select)
    holdings_table.bind("<<TreeviewSelect>>", on_hold_select)
    holdings_table.bind("<Delete>", lambda _event: remove_holding())
    orders_table.bind("<Delete>", lambda _event: cancel_order())
    for box in (hold_symbol, hold_shares, hold_cost):
        box.bind("<Return>", lambda _event: add_holding())
    canvas.mpl_connect("motion_notify_event", on_move)
    canvas.mpl_connect("button_press_event", on_press)
    canvas.mpl_connect("button_release_event", on_release)

    def on_close() -> None:
        save_now()
        log("WINDOW closed")
        plt.close("all")
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)

    def report_error(exc_type, exc_value, exc_tb) -> None:
        """A button or mouse error goes to the log, not into the console only."""
        log(
            "TK callback error\n"
            + "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        )

    root.report_callback_exception = report_error

    def after_start() -> None:
        close_splash()
        log("WINDOW shown")
        if chart_state["bars"] != DEFAULT_BARS:
            chart_state["label"] = BAR_SETTINGS[chart_state["bars"]][1]
        paint_range(chart_state["label"])
        paint_bars(chart_state["bars"])
        paint_kind(chart_state["kind"])
        paint_draw()
        tick_clock()
        show_rows()
        show_orders()
        load()
        if symbols:
            table.selection_set(symbols[0])
            table.focus(symbols[0])
        root.after(AUTO_QUOTE_SECONDS * 1000, quote_tick)
        root.after(AUTO_CHART_SECONDS * 1000, chart_tick)

    root.after(200, after_start)
    root.mainloop()
    return 0



def main() -> int:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    log("APP start mode=%s" % sys.argv[1:])
    if "--selftest" in sys.argv:
        return selftest()
    try:
        return run_window()
    except Exception:
        log("APP FAIL\n" + traceback.format_exc())
        return 1


if __name__ == "__main__":
    sys.exit(main())
