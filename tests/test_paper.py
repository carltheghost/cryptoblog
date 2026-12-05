"""Offline paper ledger and live-quote boundary regressions; no exchange calls."""

import math
import contextlib
import io
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kalshibot.kalshi_client import KalshiClient
from kalshibot.paper_account import PaperAccount
from kalshibot.run_paper import pick_market, run


class PaperLedgerTests(unittest.TestCase):
    def test_closed_position_pnl_matches_cash_change_including_both_fees(self):
        account = PaperAccount(cash=21)
        self.assertTrue(account.buy("fixture", "yes", 10, 0.5))
        self.assertTrue(account.sell("fixture", "yes", 10, 0.5))
        self.assertAlmostEqual(account.realized_pnl, account.cash - 21)
        self.assertAlmostEqual(account.realized_pnl, -account.total_fees_paid)

    def test_settlement_pnl_includes_entry_fee_and_settles_once(self):
        account = PaperAccount(cash=21)
        account.buy("fixture", "no", 10, 0.4)
        account.settle("fixture", "no", won=True)
        self.assertAlmostEqual(account.realized_pnl, account.cash - 21)
        after = account.cash
        account.settle("fixture", "no", won=True)
        self.assertEqual(account.cash, after)

    def test_invalid_fills_cannot_create_cash_or_poison_positions(self):
        for amount, quote, side in ((-2, 0.5, "yes"), (0, 0.5, "yes"), (True, 0.5, "yes"),
                                    (2, -0.1, "yes"), (2, 1.2, "yes"), (2, math.nan, "yes"),
                                    (2, math.inf, "yes"), (2, 0.5, "other")):
            with self.subTest(amount=amount, quote=quote, side=side):
                account = PaperAccount(cash=21)
                with self.assertRaises(ValueError):
                    account.buy("fixture", side, amount, quote)
                self.assertEqual(account.cash, 21)
                self.assertEqual(account.positions, {})
                self.assertEqual(account.fills, [])

    def test_current_dollar_quotes_are_selected_without_legacy_fields(self):
        client = KalshiClient()
        with patch.object(client, "list_markets", return_value=[
            {"ticker": "BAD", "yes_bid_dollars": "NaN", "yes_ask_dollars": "0.6", "close_time": "1"},
            {"ticker": "LIVE", "yes_bid_dollars": "0.4", "yes_ask_dollars": "0.5", "close_time": "2"},
        ]):
            self.assertEqual(pick_market(client, "fixture")["ticker"], "LIVE")

    def test_invalid_quote_values_are_not_treatable_as_live_prices(self):
        for value in ("NaN", "Infinity", -1, 2, True):
            with self.subTest(value=value):
                bid, ask = KalshiClient.best_bid_ask({"yes_bid_dollars": value, "yes_ask_dollars": "0.6"})
                self.assertTrue(math.isfinite(bid) and math.isfinite(ask))
                self.assertFalse(0 < bid <= ask < 1)

    def test_live_order_entry_point_remains_disabled_without_network(self):
        client = KalshiClient()
        with patch.object(client.session, "request", side_effect=AssertionError("network forbidden")):
            with self.assertRaises(PermissionError):
                client.place_order(ticker="fixture", side="yes", count=1)

    def test_live_paper_no_buy_crosses_the_actual_complement_ask(self):
        client = KalshiClient()
        account = PaperAccount(cash=21)
        market = {"ticker": "fixture", "yes_bid_dollars": "0.4", "yes_ask_dollars": "0.6", "yes_ask": 60}
        strategy = SimpleNamespace(decide=lambda context: SimpleNamespace(action="buy_no", size_frac=1, reason="fixture"))
        with patch("kalshibot.run_paper.KalshiClient", return_value=client) as factory, \
             patch.object(client, "exchange_status", return_value={"exchange_active": True}), \
             patch.object(client, "list_markets", return_value=[market]), \
             patch.object(client, "get_market", return_value=market), \
             patch.object(client, "get_orderbook", return_value={}), \
             patch("kalshibot.run_paper.PaperAccount", return_value=account), \
             patch("kalshibot.run_paper.make_strategy", return_value=strategy), \
             patch("kalshibot.run_paper.time.time", side_effect=[0, 0, 61]), \
             patch("kalshibot.run_paper.time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            factory.best_bid_ask.side_effect = KalshiClient.best_bid_ask
            run("fixture", 1, 1, 1)
        self.assertEqual(len(account.fills), 1)
        self.assertAlmostEqual(account.fills[0].price, 0.6)

    def test_switching_markets_does_not_invent_a_velocity_signal(self):
        client = KalshiClient()
        markets = [{"ticker": "A", "yes_bid_dollars": "0.4", "yes_ask_dollars": "0.5", "yes_ask": 50},
                   {"ticker": "B", "yes_bid_dollars": "0.7", "yes_ask_dollars": "0.8", "yes_ask": 80}]
        observed = []
        def decide(context):
            observed.append(context.velocity)
            return SimpleNamespace(action="hold", size_frac=1, reason="fixture")
        with patch("kalshibot.run_paper.KalshiClient", return_value=client) as factory, \
             patch.object(client, "exchange_status", return_value={"exchange_active": True}), \
             patch.object(client, "list_markets", side_effect=[[markets[0]], [markets[1]]]), \
             patch.object(client, "get_market", side_effect=markets), \
             patch.object(client, "get_orderbook", return_value={}), \
             patch("kalshibot.run_paper.make_strategy", return_value=SimpleNamespace(decide=decide)), \
             patch("kalshibot.run_paper.time.time", side_effect=[0, 0, 1, 61]), \
             patch("kalshibot.run_paper.time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            factory.best_bid_ask.side_effect = KalshiClient.best_bid_ask
            run("fixture", 1, 1, 1)
        self.assertEqual(observed, [0.0, 0.0])

    def test_live_paper_settles_held_markets_only_from_matching_final_binary_results(self):
        final = {"ticker": "EXPIRED", "status": "finalized", "market_type": "binary", "result": "no", "is_provisional": False}
        variants = [(final, True),
                    ({**final, "status": "closed"}, False),
                    ({**final, "status": "determined"}, False),
                    ({**final, "is_provisional": True}, False),
                    ({**final, "ticker": "OTHER"}, False),
                    ({**final, "market_type": "scalar"}, False),
                    ({**final, "result": ""}, False)]
        for response, expected_settlement in variants:
            with self.subTest(response=response):
                account = PaperAccount(cash=21)
                account.buy("EXPIRED", "no", 2, 0.4)
                client = KalshiClient()
                with patch("kalshibot.run_paper.KalshiClient", return_value=client), \
                     patch.object(client, "exchange_status", return_value={}), \
                     patch.object(client, "list_markets", return_value=[]), \
                     patch.object(client, "get_market", return_value=response), \
                     patch("kalshibot.run_paper.PaperAccount", return_value=account), \
                     patch("kalshibot.run_paper.time.time", side_effect=[0, 0, 61]), \
                     patch("kalshibot.run_paper.time.sleep"), contextlib.redirect_stdout(io.StringIO()):
                    run("fixture", 1, 1, 1)
                self.assertEqual(not account.positions, expected_settlement)
                if expected_settlement:
                    self.assertAlmostEqual(account.realized_pnl, account.cash - 21)
                    self.assertEqual(account.fills[-1].action, "settle")


if __name__ == "__main__":
    unittest.main()
