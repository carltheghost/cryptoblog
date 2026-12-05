from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from api import agents, analytics, casino, cefi, defi, identity, market, omniverse, rewards, storage, support, wallet, websocket
from core.config import settings
from core.database import LedgerValueError, async_session, init_db
from core.seed import seed_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    async with async_session() as session:
        await seed_database(session)
    yield


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)


@app.exception_handler(LedgerValueError)
async def invalid_ledger_value(_request, error):
    return JSONResponse(status_code=400, content={"detail": str(error)})


@app.exception_handler(RequestValidationError)
async def invalid_request(_request, error):
    # NaN/Infinity can reach Python's JSON decoder. Do not echo non-JSON values
    # (or entire submitted bodies) from validation errors into JSONResponse.
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": list(item["loc"]), "msg": item["msg"], "type": item["type"]}
        for item in error.errors()
    ]})

origins = [o.strip() for o in settings.cors_origins.split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(cefi.router)
app.include_router(defi.router)
app.include_router(identity.router)
app.include_router(market.router)
app.include_router(agents.router)
app.include_router(analytics.router)
app.include_router(storage.router)
app.include_router(rewards.router)
app.include_router(support.router)
app.include_router(wallet.router)
app.include_router(casino.router)
app.include_router(omniverse.router)
app.include_router(websocket.router)


@app.get("/api/health")
async def health():
    return {"status": "ok", "platform": "TessChain", "version": settings.app_version,
            "mode": "simulation", "live_trading": False}
