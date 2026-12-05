from datetime import datetime
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator

PositiveAmount = Annotated[float, Field(gt=0, allow_inf_nan=False, strict=True)]
NonnegativeAmount = Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)]


class OrderCreate(BaseModel):
    pair: str = "BTC/USDT"
    side: str = Field(..., pattern="^(buy|sell)$")
    order_type: str = Field("limit", pattern="^(limit|market)$")
    price: PositiveAmount
    amount: PositiveAmount


class FiatDepositCreate(BaseModel):
    method: str = "bank_transfer"
    amount: PositiveAmount
    currency: str = "USD"


class SwapQuoteRequest(BaseModel):
    from_token: str
    to_token: str
    amount: PositiveAmount


class SwapExecuteRequest(BaseModel):
    from_token: str
    to_token: str
    amount: PositiveAmount
    slippage: Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)] = 0.5


class StakeRequest(BaseModel):
    amount: PositiveAmount
    lock_days: int = Field(default=30, gt=0)


class VoteRequest(BaseModel):
    proposal_id: int
    support: bool


class BridgeRequest(BaseModel):
    direction: str = Field(..., pattern="^(cefi_to_defi|defi_to_cefi)$")
    amount: PositiveAmount


class RelicMintRequest(BaseModel):
    name: str
    description: str
    relic_type: str
    image_url: str = ""


class MarketListingCreate(BaseModel):
    title: str
    description: str
    price: PositiveAmount
    currency: str = "MGANGA"
    listing_type: str = "sale"


class AgentCreate(BaseModel):
    name: str
    agent_type: str
    description: str
    budget: NonnegativeAmount = 100.0


class CrossChainBridgeRequest(BaseModel):
    from_chain: str = "Ethereum"
    to_chain: str = "TribeChain"
    token: str = "USDC"
    amount: PositiveAmount


class PreferenceUpdate(BaseModel):
    kyc_visible: Optional[bool] = None
    anonymous_mode: Optional[bool] = None
    two_factor: Optional[bool] = None
    tor_routing: Optional[bool] = None
    zk_disclosure: Optional[bool] = None


class EarnStakeRequest(BaseModel):
    amount: PositiveAmount


class MultisigSetup(BaseModel):
    threshold: int = 2
    device_keys: list[str] = Field(default_factory=list)


class RecoverySetup(BaseModel):
    guardians: list[str] = Field(default_factory=list)


class AgentPluginsUpdate(BaseModel):
    pricebot: Optional[bool] = None
    rebalancer: Optional[bool] = None


class BatchTransaction(BaseModel):
    action: Literal["bridge", "stake", "earn", "swap", "transfer"]
    amount: PositiveAmount
    token: str = "MGANGA"
    target: str = "hybrid"

    @model_validator(mode="after")
    def validate_route(self):
        self.token = self.token.upper()
        if self.action == "bridge":
            expected = {"MGANGA": "cefi_to_defi", "MWANJESA": "defi_to_cefi"}.get(self.token)
            if self.target == "hybrid" and expected:
                self.target = expected
            if not expected or self.target != expected:
                raise ValueError("Bridge direction must match MGANGA or MWANJESA source token")
        expected_token = {"stake": "MWANJESA", "earn": "MGANGA", "transfer": "MGANGA"}.get(self.action)
        if expected_token and self.token != expected_token:
            raise ValueError(f"{self.action} uses {expected_token}")
        return self


class CasinoDepositRequest(BaseModel):
    amount: PositiveAmount
    currency: Literal["MGANGA", "MWANJESA"] = "MGANGA"
