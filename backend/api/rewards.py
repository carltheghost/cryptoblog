from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db
from core.models import CefiAccount, DefiTransaction, DefiWallet, User

router = APIRouter(prefix="/api/rewards", tags=["rewards"])


async def claimed_pools(session, user_id):
    rows = (await session.execute(select(DefiTransaction.from_token, func.sum(DefiTransaction.amount)).where(
        DefiTransaction.user_id == user_id, DefiTransaction.tx_type == "reward_claim",
        DefiTransaction.status == "confirmed",
    ).group_by(DefiTransaction.from_token))).all()
    return dict(rows)


def compute_pools(cefi: CefiAccount, defi: DefiWallet, claimed=None) -> dict:
    claimed = claimed or {}
    activity = round(2450.0 + cefi.fraud_score * 2, 2)
    # Earn rewards are already owned MGANGA. Claiming only moves them into the
    # liquid balance; that internal move must not create a second entitlement.
    trade = round(890.0 + (cefi.mganga_balance + cefi.earn_rewards) * 0.001, 2)
    legacy = round(defi.staking_rewards, 2)
    earn = round(cefi.earn_rewards, 2)
    activity_claim = round(max(0, round(activity * 0.1, 2) - claimed.get("ACTIVITY", 0)), 2)
    trade_claim = round(max(0, round(trade * 0.05, 2) - claimed.get("TRADE", 0)), 2)
    total = round(activity_claim + trade_claim + legacy + earn, 2)
    return {
        "pools": [
            {"name": "Activity Pool", "amount": activity, "claimable": activity_claim, "token": "MWANJESA", "description": "Illustrative demo engagement pool"},
            {"name": "Trade Pool", "amount": trade, "claimable": trade_claim, "token": "MWANJESA", "description": "Illustrative demo trading pool"},
            {"name": "Legacy Pool", "amount": legacy, "claimable": legacy, "token": "MWANJESA", "description": "Staking rewards"},
            {"name": "CeFi Earn Pool", "amount": earn, "claimable": earn, "token": "MGANGA", "description": "CeFi earn accrued"},
        ],
        "total_claimable": total,
    }


@router.get("/")
async def get_rewards(session: AsyncSession = Depends(get_db)):
    result = await session.execute(select(User).where(User.username == "traderone"))
    user = result.scalar_one()
    cefi = (await session.execute(select(CefiAccount).where(CefiAccount.user_id == user.id))).scalar_one()
    defi = (await session.execute(select(DefiWallet).where(DefiWallet.user_id == user.id))).scalar_one()
    data = compute_pools(cefi, defi, await claimed_pools(session, user.id))
    return {
        **data,
        "cefi_earn_apy": 6.5,
        "defi_staking_apy": 12.84,
    }


@router.post("/claim")
async def claim_rewards(session: AsyncSession = Depends(get_db)):
    result = await session.execute(select(User).where(User.username == "traderone"))
    user = result.scalar_one()
    cefi = (await session.execute(select(CefiAccount).where(CefiAccount.user_id == user.id))).scalar_one()
    defi = (await session.execute(select(DefiWallet).where(DefiWallet.user_id == user.id))).scalar_one()

    pools = compute_pools(cefi, defi, await claimed_pools(session, user.id))
    trd_claim = round(pools["pools"][0]["claimable"] + pools["pools"][1]["claimable"] + pools["pools"][2]["claimable"], 2)
    mganga_claim = pools["pools"][3]["claimable"]

    for name, pool in zip(("ACTIVITY", "TRADE"), pools["pools"][:2]):
        if pool["claimable"] > 0:
            session.add(DefiTransaction(user_id=user.id, tx_type="reward_claim", from_token=name,
                                       to_token="MWANJESA", amount=pool["claimable"], output_amount=pool["claimable"]))

    defi.mwanjesa_balance += trd_claim
    defi.staking_rewards = 0.0
    cefi.mganga_balance += mganga_claim
    cefi.earn_rewards = 0.0

    total = round(trd_claim + mganga_claim, 2)
    await session.commit()
    return {
        "claimed_trd": trd_claim,
        "claimed_mwanjesa": trd_claim,
        "claimed_mganga": mganga_claim,
        "total_claimed": total,
        "mode": "simulation",
        "new_defi_balance": defi.mwanjesa_balance,
        "new_cefi_balance": cefi.mganga_balance,
    }
