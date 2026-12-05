"""Live PAPER trading loop: real Kalshi market data in, simulated fills out.

No real orders are ever placed. This connects to Kalshi's read-only market-data
endpoints, runs the momentum strategy against live prices, and books fills in a
PaperAccount so you can watch real-world P&L accrue without risking funds.

Run:  python -m kalshibot.run_paper --series KXBTC --minutes 30

If Kalshi returns 403 from your network, run it from your own machine. No API
key is required for paper mode (market data is public).
"""

from __future__ import annotations

import argparse
import os
import time

from .kalshi_client import KalshiClient
from .paper_account import PaperAccount
from .strategy import StrategyContext, make_strategy


def book_imbalance(orderbook: dict, depth: int = 5) -> float:
    """Order-book imbalance in [-1, 1]: +1 = all buy-yes depth, -1 = all no depth."""
    yes = sum(sz for _, sz in (orderbook.get("yes") or [])[:depth])
    no = sum(sz for _, sz in (orderbook.get("no") or [])[:depth])
    total = yes + no
    return 0.0 if total == 0 else (yes - no) / total


def pick_market(client: KalshiClient, series: str) -> dict | None:
    markets = client.list_markets(series_ticker=series, status="open", limit=50)
    # prefer the soonest-closing open market with a live quote
    markets = [m for m in markets if (lambda prices: 0 < prices[0] <= prices[1] < 1)(client.best_bid_ask(m))]
    markets.sort(key=lambda m: m.get("close_time", ""))
    return markets[0] if markets else None


def settle_finalized_positions(client: KalshiClient, account: PaperAccount) -> None:
    """Use the provider's final binary result, never a closing time or quote.

    Kalshi's Market schema calls its final REST status `finalized` (the
    lifecycle event is named `settled`). Closed/determined/provisional markets
    still need a later read; a failed read leaves the paper position pending.
    """
    for ticker in {position.market for position in account.positions.values()}:
        try:
            market = client.get_market(ticker)
        except Exception:
            continue
        if (not isinstance(market, dict) or market.get("ticker") != ticker
                or market.get("status") != "finalized"
                or market.get("market_type") != "binary"
                or market.get("is_provisional", False) is not False
                or market.get("result") not in ("yes", "no")):
            continue
        for side in ("yes", "no"):
            account.settle(ticker, side, won=market["result"] == side)


def run(series: str, minutes: int, contracts: int, poll: float,
        strategy: str = "momentum", record_csv: str | None = None) -> None:
    client = KalshiClient()
    acct = PaperAccount(cash=21.0)
    strat = make_strategy(strategy)

    csv_w = csv_f = None
    if record_csv:
        import csv as _csv
        new = not os.path.exists(record_csv)
        csv_f = open(record_csv, "a", newline="")
        csv_w = _csv.writer(csv_f)
        if new:
            csv_w.writerow(["ts", "ticker", "yes_bid", "yes_ask", "mid", "imbalance",
                            "velocity", "action", "reason", "cash", "realized_pnl",
                            "fees", "trades"])

    print(f"[paper] connecting to {client.base_url}")
    try:
        print(f"[paper] exchange status: {client.exchange_status()}")
    except Exception as e:
        print(f"[paper] could not read exchange status ({e}). "
              f"If this is a 403, run from your own machine.")
        if csv_f:
            csv_f.close()
        return

    deadline = time.time() + minutes * 60
    last_mid = None
    last_ticker = None

    while time.time() < deadline:
        settle_finalized_positions(client, acct)
        market = pick_market(client, series)
        if not market:
            print(f"[paper] no open {series} market right now; waiting...")
            time.sleep(poll)
            continue

        ticker = market["ticker"]
        m = client.get_market(ticker)
        yes_bid, yes_ask = KalshiClient.best_bid_ask(m)
        if not 0 < yes_bid <= yes_ask < 1:
            print(f"[paper] {ticker} has no valid two-sided quote; skipping tick")
            time.sleep(poll)
            continue
        if ticker != last_ticker:
            last_mid = None
            last_ticker = ticker
        try:
            imbalance = book_imbalance(client.get_orderbook(ticker))
        except Exception:
            imbalance = 0.0
        mid = (yes_bid + yes_ask) / 2 if (yes_bid and yes_ask) else (yes_bid or yes_ask)
        velocity = 0.0 if last_mid is None else (mid - last_mid) * 1000  # cents->signal
        last_mid = mid

        key_yes, key_no = f"{ticker}:yes", f"{ticker}:no"
        have_yes, have_no = key_yes in acct.positions, key_no in acct.positions
        side_held = "yes" if have_yes else "no" if have_no else None
        if have_yes:
            unreal = yes_bid - acct.positions[key_yes].avg_price
        elif have_no:
            unreal = (1 - yes_ask) - acct.positions[key_no].avg_price
        else:
            unreal = 0.0

        ctx = StrategyContext(velocity=velocity, seconds_left=999,
                              have_position=side_held is not None, side_held=side_held,
                              unrealized=unreal, fair=mid, spread=max(0.0, yes_ask - yes_bid),
                              imbalance=imbalance)
        sig = strat.decide(ctx)
        n = max(1, int(round(contracts * sig.size_frac)))

        if sig.action == "buy_yes" and yes_ask:
            acct.buy(ticker, "yes", n, yes_ask, sig.reason)
        elif sig.action == "buy_no" and yes_bid:
            acct.buy(ticker, "no", n, 1 - yes_bid, sig.reason)
        elif sig.action == "take_profit":
            if key_yes in acct.positions:
                acct.sell(ticker, "yes", acct.positions[key_yes].contracts, yes_bid, sig.reason)
            elif key_no in acct.positions:
                acct.sell(ticker, "no", acct.positions[key_no].contracts, max(0.01, 1 - yes_ask), sig.reason)

        if csv_w:
            csv_w.writerow([time.strftime("%Y-%m-%dT%H:%M:%S"), ticker,
                            f"{yes_bid:.2f}", f"{yes_ask:.2f}", f"{mid:.3f}",
                            f"{imbalance:.3f}", f"{velocity:.2f}", sig.action,
                            sig.reason, f"{acct.cash:.2f}", f"{acct.realized_pnl:.2f}",
                            f"{acct.total_fees_paid:.2f}", len(acct.fills)])
            csv_f.flush()

        print(f"[paper] {ticker} yes {yes_bid:.2f}/{yes_ask:.2f} | {sig.action:11s} "
              f"| {sig.reason:24s} | {acct.summary()}")
        time.sleep(poll)

    if csv_f:
        csv_f.close()
        print(f"[paper] recorded ticks -> {record_csv}")
    print("\n[paper] session over.")
    print(f"[paper] FINAL: {acct.summary()}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Live paper-trade Kalshi crypto markets (no real money).")
    ap.add_argument("--series", default="KXBTC", help="series ticker, e.g. KXBTC")
    ap.add_argument("--minutes", type=int, default=30, help="how long to run")
    ap.add_argument("--contracts", type=int, default=10, help="contracts per trade")
    ap.add_argument("--poll", type=float, default=2.0, help="seconds between polls")
    ap.add_argument("--strategy", default="momentum",
                    choices=["momentum", "fade", "spread", "imbalance", "chronos"])
    ap.add_argument("--record", default=None, help="CSV file to log every tick to")
    args = ap.parse_args()
    run(args.series, args.minutes, args.contracts, args.poll, args.strategy, args.record)


if __name__ == "__main__":
    main()
