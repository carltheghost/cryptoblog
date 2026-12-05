import math
import random

from sqlalchemy import select

from core.models import CefiAccount, CustodyAllocation, Order, OrderReservation

PAIR_PRICES = {
    "BTC/USDT": 68432.18,
    "ETH/USDT": 3456.72,
    "TRD/USDT": 0.2457,
    "SOL/USDT": 178.34,
    "BNB/USDT": 612.50,
}


def pair_price(pair: str) -> float:
    return PAIR_PRICES.get(pair.upper(), 1.0)


def simulated_orderbook(pair, orders=()):
    pair = pair.upper()
    if pair not in PAIR_PRICES:
        raise ValueError("Unsupported simulation pair")
    base = PAIR_PRICES[pair]
    mid = base + random.uniform(-base * 0.00002, base * 0.00002)
    step = base * 0.00003
    sides = {}
    for side, direction in (("buy", -1), ("sell", 1)):
        rows = [{"price": order.price, "amount": round(order.amount - order.filled, 6)}
                for order in orders if order.side == side and order.amount > order.filled]
        rows += [{"price": round(mid + direction * step * (i + 1), 8),
                  "amount": round(random.uniform(0.1, 2.5), 4)} for i in range(5)]
        sides["bids" if side == "buy" else "asks"] = sorted(rows, key=lambda row: row["price"], reverse=side == "buy")[:8]
    return {"pair": pair, **sides, "last_price": round(mid, 8), "mode": "simulation"}


def order_notional(amount: float, price: float) -> float:
    value = round(amount * price, 4)
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Order notional must be finite and positive")
    return value


def apply_buy(account, amount: float, price: float, market: bool) -> float:
    cost = order_notional(amount, price)
    if account.mganga_balance < cost:
        raise ValueError("Insufficient MGANGA balance")
    account.mganga_balance -= cost
    return cost


def apply_sell(account, amount: float, price: float) -> float:
    proceeds = order_notional(amount, price)
    account.mganga_balance += proceeds
    return proceeds


async def custody_rows(session, user_id, asset):
    return (await session.execute(select(CustodyAllocation).where(
        CustodyAllocation.user_id == user_id, CustodyAllocation.asset == asset,
    ).order_by(CustodyAllocation.id))).scalars().all()


async def credit_asset(session, user_id, asset, amount):
    rows = await custody_rows(session, user_id, asset)
    if rows:
        rows[0].amount += amount
    else:
        session.add(CustodyAllocation(user_id=user_id, asset=asset, amount=amount, storage_type="paper"))


async def debit_asset(session, user_id, asset, amount):
    rows = await custody_rows(session, user_id, asset)
    if sum(row.amount for row in rows) < amount:
        raise ValueError(f"Insufficient {asset} inventory")
    remaining = amount
    for row in rows:
        taken = min(row.amount, remaining)
        row.amount -= taken
        remaining -= taken
        if remaining <= 0:
            break


async def create_paper_order(session, user_id, body):
    pair = body.pair.upper()
    if pair not in PAIR_PRICES:
        raise ValueError("Unsupported simulation pair")
    account = (await session.execute(select(CefiAccount).where(CefiAccount.user_id == user_id))).scalar_one()
    price = body.price if body.order_type == "limit" else pair_price(pair)
    cost = order_notional(body.amount, price)
    asset = pair.split("/")[0]
    market = body.order_type == "market"
    if body.side == "buy":
        apply_buy(account, body.amount, price, market)
        if market:
            await credit_asset(session, user_id, asset, body.amount)
    else:
        await debit_asset(session, user_id, asset, body.amount)
        if market:
            apply_sell(account, body.amount, price)
    order = Order(user_id=user_id, pair=pair, side=body.side, order_type=body.order_type,
                  price=price, amount=body.amount, status="filled" if market else "open",
                  filled=body.amount if market else 0.0)
    session.add(order)
    await session.flush()
    if not market:
        session.add(OrderReservation(order_id=order.id,
                                    asset="MGANGA" if body.side == "buy" else asset,
                                    amount=cost if body.side == "buy" else body.amount))
    return order


async def cancel_paper_order(session, user_id, order):
    reservation = (await session.execute(select(OrderReservation).where(OrderReservation.order_id == order.id))).scalar_one_or_none()
    if reservation is None:
        # Old snapshots contain unreserved ghost orders as well as reserved
        # limit buys. Guessing a refund would manufacture or destroy funds.
        raise ValueError("Legacy order has no reservation receipt; review its simulation history")
    if reservation.asset == "MGANGA":
        account = (await session.execute(select(CefiAccount).where(CefiAccount.user_id == user_id))).scalar_one()
        account.mganga_balance += reservation.amount
    else:
        await credit_asset(session, user_id, reservation.asset, reservation.amount)
    returned = reservation.amount
    reservation.amount = 0
    order.status = "cancelled"
    return returned
