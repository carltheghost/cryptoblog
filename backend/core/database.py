from collections.abc import AsyncGenerator
import math

from fastapi import Request
from sqlalchemy import Float, JSON, event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Session

from core.config import settings

class SimulationSession(Session):
    pass


class LedgerValueError(ValueError):
    pass


engine = create_async_engine(settings.database_url, echo=False)
async_session = async_sessionmaker(engine, class_=AsyncSession, sync_session_class=SimulationSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


@event.listens_for(SimulationSession, "before_flush")
def validate_finite_state(session, _flush_context, _instances):
    # Finite inputs can still overflow arithmetic. Validate the resulting
    # mapped state before SQL writes so an exception rolls back the whole
    # operation, including its related receipt rows.
    for record in session.new.union(session.dirty):
        for column in record.__mapper__.columns:
            value = getattr(record, column.key)
            if isinstance(column.type, Float) and value is not None:
                try:
                    finite = not isinstance(value, bool) and math.isfinite(value)
                except (TypeError, OverflowError):
                    finite = False
                if not finite:
                    raise LedgerValueError("Simulation ledger arithmetic must remain finite")
            elif isinstance(column.type, JSON):
                pending = [value]
                while pending:
                    item = pending.pop()
                    if isinstance(item, float) and not math.isfinite(item):
                        raise LedgerValueError("Simulation record values must remain finite")
                    if isinstance(item, dict):
                        pending.extend(item.values())
                    elif isinstance(item, list):
                        pending.extend(item)


async def get_db(request: Request) -> AsyncGenerator[AsyncSession, None]:
    async with async_session() as session:
        if request.method not in {"GET", "HEAD", "OPTIONS"} and engine.dialect.name == "sqlite":
            # Reserve SQLite's write transaction before reading balances. Two
            # tabs (or workers) must not both spend the same pre-update state.
            # The dependency rolls this back on an exception or validation
            # error; existing successful owners still commit once at the end.
            await session.execute(text("BEGIN IMMEDIATE"))
        elif request.method not in {"GET", "HEAD", "OPTIONS"} and engine.dialect.name == "postgresql":
            # Docker's existing PostgreSQL path uses the same transaction
            # boundary across workers; transaction locks release on rollback
            # or commit, including failed batches.
            await session.execute(text("SET LOCAL lock_timeout = '5s'"))
            await session.execute(text("SELECT pg_advisory_xact_lock(:ledger)"), {"ledger": 1413829459})
        yield session


async def init_db() -> None:
    from core import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
