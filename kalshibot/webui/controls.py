"""Validate the dashboard's existing bounded simulation controls atomically."""

import math

BOUNDS = {
    "entry_velocity": (5, 80), "take_profit": (0.01, 0.25),
    "contracts": (1, 50), "spread": (0.01, 0.08),
    "speed": (1, 40), "signal_edge": (0, 1), "agents": (1, 25),
}


def validated_controls(values, current, *, strategies=(), agents=False):
    allowed = set(current) | ({"strategy"} if strategies else set()) | ({"agents"} if agents else set())
    result = {}
    for name, value in values.items():
        if name not in allowed:
            raise ValueError(f"Unknown simulation control: {name}")
        if name == "strategy":
            if value not in strategies:
                raise ValueError("Unknown simulation strategy")
            result[name] = value
            continue
        try:
            if isinstance(value, bool):
                raise ValueError()
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"{name} must be a finite number") from None
        low, high = BOUNDS[name]
        if not math.isfinite(number) or not low <= number <= high:
            raise ValueError(f"{name} must be between {low} and {high}")
        if name in ("contracts", "agents"):
            if not number.is_integer():
                raise ValueError(f"{name} must be a whole number")
            number = int(number)
        result[name] = number
    return result
