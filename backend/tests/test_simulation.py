"""Offline REST/WS regressions against an isolated seeded simulation database."""

from __future__ import annotations

import json
import base64
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sys
import tempfile
import unittest

TEMP = tempfile.TemporaryDirectory(prefix="tesschain-test-")
# Only the explicit test-only setting may opt into an ephemeral CI database.
# Never reset the user's normal DATABASE_URL.
os.environ["DATABASE_URL"] = os.environ.get("TESSCHAIN_TEST_DATABASE_URL") or "sqlite+aiosqlite:///" + str(Path(TEMP.name) / "test.db")
os.environ["STORAGE_DIR"] = str(Path(TEMP.name) / "media")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from core.database import Base, async_session, engine
from core.seed import seed_database
from core.models import Order
from main import app


async def reset_database():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    async with async_session() as session:
        await seed_database(session)


class SimulationApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app, raise_server_exceptions=False)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.portal.call(engine.dispose)
        cls.client.__exit__(None, None, None)
        TEMP.cleanup()

    def setUp(self):
        self.client.portal.call(reset_database)

    def read(self, path):
        result = self.client.get(path)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    def post(self, path, payload=None):
        return self.client.post(path, content=json.dumps(payload) if payload is not None else None,
                                headers={"Content-Type": "application/json"})

    def balances(self):
        cefi = self.read("/api/cefi/account")
        defi = self.read("/api/defi/wallet/TRD-8F7C-29D1")
        casino = self.read("/api/casino/wallet")
        return {"cefi": cefi["mganga_balance"], "usd": cefi["usd_balance"],
                "defi": defi["mwanjesa_balance"], "tokens": defi["tokens"],
                "chips": casino["mganga_chips"], "nonce": casino["nonce"]}

    def test_health_explicitly_identifies_simulation(self):
        health = self.read("/api/health")
        self.assertEqual(health.get("mode"), "simulation")
        self.assertIs(health.get("live_trading"), False)

    def test_pair_with_slash_works_for_http_chart_and_websocket(self):
        for pair, base in (("BTC/USDT", 68432.18), ("ETH/USDT", 3456.72), ("TRD/USDT", 0.2457)):
            with self.subTest(pair=pair):
                book = self.read("/api/cefi/orderbook/" + pair)
                self.assertEqual(book["pair"], pair)
                self.assertTrue(book["bids"])
                self.assertTrue(book["asks"])
                for row in book["bids"] + book["asks"]:
                    self.assertLess(abs(row["price"] / base - 1), 0.05)
                chart = self.read("/api/cefi/chart/" + pair)
                self.assertEqual(chart["pair"], pair)
                for candle in chart["candles"]:
                    for key in ("open", "high", "low", "close"):
                        self.assertLess(abs(candle[key] / base - 1), 0.05)
                with self.client.websocket_connect("/ws/orderbook/" + pair.replace("/", "%2F")) as ws:
                    data = ws.receive_json()
                    self.assertEqual(data["pair"], pair)
                    self.assertTrue(data["bids"])
                    for row in data["bids"] + data["asks"]:
                        self.assertLess(abs(row["price"] / base - 1), 0.05)

    def test_invalid_mutating_amounts_return_json_and_preserve_balances(self):
        requests = [
            ("/api/cefi/fiat/deposit", {"method": "card"}),
            ("/api/defi/stake", {}),
            ("/api/defi/swap/execute", {"from_token": "USDC", "to_token": "TRD"}),
            ("/api/casino/deposit", {"currency": "MGANGA"}),
            ("/api/wallet/batch", {"action": "earn"}),
        ]
        for path, payload in requests:
            for amount in (-1, 0, float("nan"), float("inf"), True, []):
                with self.subTest(path=path, amount=repr(amount)):
                    self.client.portal.call(reset_database)
                    before = self.balances()
                    result = self.post(path, {**payload, "amount": amount})
                    self.assertIn(result.status_code, (400, 422), result.text)
                    self.assertIn("detail", result.json())
                    self.assertEqual(self.balances(), before)

    def test_wallet_batch_rolls_back_all_actions_and_retains_queue_on_failure(self):
        for action in ({"action": "bridge", "amount": 100, "target": "cefi_to_defi"},
                       {"action": "earn", "amount": 1_000_000}):
            self.assertEqual(self.post("/api/wallet/batch", action).status_code, 200)
        before = self.balances()
        queue = self.read("/api/wallet/config")["batch_queue"]
        result = self.post("/api/wallet/batch/execute")
        self.assertEqual(result.status_code, 400, result.text)
        self.assertEqual(self.balances(), before)
        self.assertEqual(self.read("/api/wallet/config")["batch_queue"], queue)
        self.assertEqual(self.read("/api/defi/transactions"), [])

    def test_valid_batch_commits_once_with_explicit_simulation_receipt(self):
        before = self.balances()
        for action in ({"action": "bridge", "amount": 100, "target": "cefi_to_defi"},
                       {"action": "earn", "amount": 50}):
            self.assertEqual(self.post("/api/wallet/batch", action).status_code, 200)
        result = self.post("/api/wallet/batch/execute")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["executed"], 2)
        self.assertEqual(result.json().get("mode"), "simulation")
        after = self.balances()
        self.assertAlmostEqual(after["cefi"], before["cefi"] - 150)
        self.assertAlmostEqual(after["defi"], before["defi"] + 98)
        self.assertEqual(self.read("/api/wallet/config")["batch_queue"], [])
        self.assertEqual(self.post("/api/wallet/batch/execute").status_code, 400)

    def test_unknown_batch_action_or_bridge_direction_is_rejected_before_queueing(self):
        for body in ({"action": "unknown", "amount": 5},
                     {"action": "bridge", "amount": 5, "target": "typo"}):
            with self.subTest(body=body):
                self.assertEqual(self.post("/api/wallet/batch", body).status_code, 422)
                self.assertEqual(self.read("/api/wallet/config")["batch_queue"], [])

    def test_market_buy_and_sell_use_the_existing_custody_inventory(self):
        before = self.balances()["cefi"]
        def btc():
            return sum(row["amount"] for row in self.read("/api/cefi/custody")["allocations"] if row["asset"] == "BTC")
        held = btc()
        purchase = self.post("/api/cefi/orders", {"pair": "BTC/USDT", "side": "buy", "order_type": "market", "price": 1, "amount": 0.01})
        self.assertEqual(purchase.status_code, 200, purchase.text)
        self.assertAlmostEqual(btc(), held + 0.01)
        sale = self.post("/api/cefi/orders", {"pair": "BTC/USDT", "side": "sell", "order_type": "market", "price": 1, "amount": 0.01})
        self.assertEqual(sale.status_code, 200, sale.text)
        self.assertAlmostEqual(btc(), held)
        self.assertAlmostEqual(self.balances()["cefi"], before)
        oversized = self.post("/api/cefi/orders", {"pair": "BTC/USDT", "side": "sell", "price": 10, "amount": held + 1, "order_type": "market"})
        self.assertEqual(oversized.status_code, 400)
        self.assertAlmostEqual(self.balances()["cefi"], before)

    def test_limit_buy_reservation_is_returned_only_once(self):
        before = self.balances()["cefi"]
        placed = self.post("/api/cefi/orders", {"pair": "BTC/USDT", "side": "buy", "price": 100, "amount": 2}).json()
        self.assertAlmostEqual(self.balances()["cefi"], before - 200)
        cancel = self.post(f"/api/cefi/orders/{placed['id']}/cancel")
        self.assertEqual(cancel.status_code, 200, cancel.text)
        self.assertAlmostEqual(self.balances()["cefi"], before)
        self.assertEqual(self.post(f"/api/cefi/orders/{placed['id']}/cancel").status_code, 400)
        self.assertAlmostEqual(self.balances()["cefi"], before)

    def test_limit_sell_returns_locked_inventory_and_legacy_orders_never_invent_a_refund(self):
        def btc():
            return sum(row["amount"] for row in self.read("/api/cefi/custody")["allocations"] if row["asset"] == "BTC")
        held, cash = btc(), self.balances()["cefi"]
        placed = self.post("/api/cefi/orders", {"pair": "BTC/USDT", "side": "sell", "price": 100, "amount": 0.01}).json()
        self.assertAlmostEqual(btc(), held - 0.01)
        self.assertAlmostEqual(self.balances()["cefi"], cash)
        self.assertEqual(self.post(f"/api/cefi/orders/{placed['id']}/cancel").status_code, 200)
        self.assertAlmostEqual(btc(), held)
        async def legacy():
            async with async_session() as session:
                order = Order(user_id=1, pair="BTC/USDT", side="buy", order_type="limit", price=100, amount=1, status="open")
                session.add(order)
                await session.commit()
                return order.id
        legacy_id = self.client.portal.call(legacy)
        self.assertEqual(self.post(f"/api/cefi/orders/{legacy_id}/cancel").status_code, 409)
        self.assertAlmostEqual(self.balances()["cefi"], cash)
        self.assertEqual(self.post(f"/api/cefi/orders/{placed['id']}/cancel").status_code, 400)
        self.assertAlmostEqual(self.balances()["cefi"], cash)

    def test_reward_claim_cannot_regenerate_the_same_pool(self):
        offered = self.read("/api/rewards/")["total_claimable"]
        first = self.post("/api/rewards/claim")
        self.assertEqual(first.status_code, 200, first.text)
        self.assertAlmostEqual(first.json()["total_claimed"], offered)
        second = self.post("/api/rewards/claim")
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["total_claimed"], 0)
        self.assertEqual(self.read("/api/rewards/")["total_claimable"], 0)
        self.assertEqual(self.post("/api/cefi/earn/claim").json()["claimed"], 0)

    def test_concurrent_claims_share_one_local_ledger_transition(self):
        offered = self.read("/api/rewards/")["total_claimable"]
        with ThreadPoolExecutor(max_workers=2) as workers:
            replies = list(workers.map(lambda _: self.post("/api/rewards/claim"), range(2)))
        self.assertTrue(all(reply.status_code == 200 for reply in replies), [reply.text for reply in replies])
        self.assertAlmostEqual(sum(reply.json()["total_claimed"] for reply in replies), offered)

    def test_reward_claim_after_bridge_does_not_create_rounding_dust(self):
        self.assertEqual(self.post("/api/wallet/batch", {
            "action": "bridge", "amount": 100, "target": "cefi_to_defi",
        }).status_code, 200)
        self.assertEqual(self.post("/api/wallet/batch/execute").status_code, 200)
        offered = self.read("/api/rewards/")["total_claimable"]
        first = self.post("/api/rewards/claim")
        self.assertEqual(first.status_code, 200, first.text)
        self.assertAlmostEqual(first.json()["total_claimed"], offered)
        after = self.read("/api/rewards/")
        self.assertEqual(after["total_claimable"], 0, after)
        self.assertEqual(self.post("/api/rewards/claim").json()["total_claimed"], 0)

    def test_collecting_already_earned_mganga_preserves_trade_entitlement(self):
        self.assertEqual(self.post("/api/wallet/batch", {
            "action": "bridge", "amount": 100, "target": "cefi_to_defi",
        }).status_code, 200)
        self.assertEqual(self.post("/api/wallet/batch/execute").status_code, 200)
        before = self.read("/api/rewards/")
        earned = self.post("/api/cefi/earn/claim")
        self.assertEqual(earned.status_code, 200, earned.text)
        self.assertGreater(earned.json()["claimed"], 0)
        after = self.read("/api/rewards/")
        self.assertEqual(after["pools"][1], before["pools"][1])
        self.assertAlmostEqual(after["total_claimable"],
                               before["total_claimable"] - earned.json()["claimed"])

    def test_finite_inputs_cannot_overflow_a_committed_balance(self):
        first = self.post("/api/cefi/fiat/deposit", {"method": "card", "amount": 1e308})
        self.assertEqual(first.status_code, 200, first.text)
        before = self.read("/api/cefi/account")
        second = self.post("/api/cefi/fiat/deposit", {"method": "card", "amount": 1e308})
        self.assertIn(second.status_code, (400, 422), second.text)
        self.assertEqual(self.read("/api/cefi/account"), before)

    def test_omni_order_reservation_rewinds_once_and_failed_batch_preserves_state(self):
        before = self.balances()
        self.assertEqual(self.post("/api/omniverse/omni/execute", {"actions": [{"dapp": "trade"}]}).status_code, 200)
        order = self.read("/api/cefi/orders")[0]
        self.assertLess(self.balances()["cefi"], before["cefi"])
        rewind = {"event_id": order["id"], "event_type": "trade", "dapp": "cefi"}
        self.assertEqual(self.post("/api/omniverse/chrono/rewind", rewind).status_code, 200)
        self.assertEqual(self.balances(), before)
        self.assertEqual(self.post("/api/omniverse/chrono/rewind", rewind).status_code, 400)
        self.post("/api/rewards/claim")
        before = self.balances()
        orders = self.read("/api/cefi/orders")
        failed = self.post("/api/omniverse/omni/execute", {"actions": [{"dapp": "trade"}, {"dapp": "rewards"}]})
        self.assertEqual(failed.status_code, 400, failed.text)
        self.assertEqual(self.balances(), before)
        self.assertEqual(self.read("/api/cefi/orders"), orders)

    def test_invalid_casino_choices_do_not_consume_a_nonce_or_chips(self):
        before = self.balances()
        for game, choice in (("hyper-dice", "abc"), ("crash-orbit", "NaN"),
                             ("crash-orbit", "-2"), ("quantum-roulette", "unknown")):
            with self.subTest(game=game, choice=choice):
                result = self.post("/api/casino/bet", {"game": game, "amount": 5, "choice": choice})
                self.assertIn(result.status_code, (400, 422), result.text)
                self.assertEqual(self.balances(), before)

    def test_uploaded_image_is_retrievable_without_an_invented_ipfs_receipt(self):
        image = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")
        uploaded = self.client.post("/api/storage/upload", files={"file": ("../pixel.png", image, "image/png")})
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        receipt = uploaded.json()
        self.assertEqual(receipt.get("storage"), "local")
        self.assertEqual(receipt.get("status"), "stored")
        self.assertEqual(receipt["size"], len(image))
        returned = self.client.get(receipt["url"])
        self.assertEqual(returned.status_code, 200)
        self.assertEqual(returned.content, image)
        self.assertEqual(returned.headers["content-type"], "image/png")
        self.assertEqual(returned.headers["x-content-type-options"], "nosniff")
        repeated = self.client.post("/api/storage/upload", files={"file": ("renamed.png", image, "image/png")}).json()
        self.assertEqual(repeated["url"], receipt["url"])
        for content, status in ((b"", 400), (b"<svg onload='alert(1)'/>", 415), (b"x" * (5 * 1024 * 1024 + 1), 413)):
            rejected = self.client.post("/api/storage/upload", files={"file": ("bad.png", content, "image/png")})
            self.assertEqual(rejected.status_code, status, rejected.text)

    def test_vault_hash_receipt_does_not_claim_unperformed_encryption_or_storage(self):
        receipt = self.post("/api/storage/vault/store", {"field": "fixture", "value": "not-a-secret"}).json()
        self.assertIs(receipt["encrypted"], False)
        self.assertIs(receipt["persistent"], False)
        self.assertEqual(receipt["status"], "hash_only")
        self.assertEqual(len(receipt["vault_hash"]), 64)


if __name__ == "__main__":
    unittest.main()
