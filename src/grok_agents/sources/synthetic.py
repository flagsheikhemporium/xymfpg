"""A labelled universe: fake tokens, honest statistics.

The desk cannot be scored against real markets in a unit test, and a league
scored on a universe with no ground truth is a beauty contest. So this module
plants the truth: every token gets a `good` label drawn at a base rate you
choose, and the readable features are generated to overlap the way they overlap
in life.

The overlap is the whole point. A fraction of the bad tokens are **impostors**:
they read clean on every axis this desk can see -- revoked authorities, locked
LP, a wide holder table, real-looking accounts talking about them. At a 0.63%
base rate with 8% impostors, the best conceivable filter that keeps every good
token confirms about 0.0063 / (0.0063 + 0.0795) -- roughly 7% precision. No
agent, no committee, and no amount of threshold tuning gets above that line,
because the information needed is not in the data.

Read-only, deterministic given a seed, and it never touches the network.
"""

from __future__ import annotations

import random
from typing import Any

#: Share of bad tokens that are indistinguishable from good ones on every
#: feature the desk can read. This is the ceiling on precision, not a bug.
IMPOSTOR_RATE = 0.08


class SyntheticUniverse:
    """A market that knows which of its tokens were actually any good.

    Serves the market and chain interfaces at once, so one object can be handed
    to a desk as both sources:

        universe = SyntheticUniverse(n=800, base_rate=0.0063, seed=17)
        sources = {"market": universe, "chain": universe}
    """

    name = "synthetic"

    def __init__(
        self,
        n: int = 800,
        base_rate: float = 0.0063,
        seed: int = 17,
        impostor_rate: float = IMPOSTOR_RATE,
    ) -> None:
        if n < 1:
            raise ValueError(f"a universe needs at least one token, got {n}")
        if not (0.0 <= base_rate <= 1.0):
            raise ValueError(f"base_rate must be between 0 and 1, got {base_rate!r}")
        self.n = n
        self.base_rate = base_rate
        self.seed = seed
        self.impostor_rate = impostor_rate

        rng = random.Random(seed)
        self._pairs: list[dict[str, Any]] = []
        self._chain: dict[str, dict[str, Any]] = {}
        self._social: dict[str, dict[str, Any]] = {}
        self._truth: dict[str, bool] = {}
        self._outcome: dict[str, float] = {}

        for index in range(n):
            address = _address(rng, index)
            good = rng.random() < base_rate
            clean = good or rng.random() < impostor_rate
            self._truth[address] = good
            self._pairs.append(_pair(rng, address, clean))
            self._chain[address] = _chain(rng, clean)
            self._social[address] = _social(rng, clean)
            self._outcome[address] = _outcome(rng, good)

        rng.shuffle(self._pairs)

    # -- ground truth ---------------------------------------------------

    def truth(self, address: str) -> bool:
        """Was this token actually any good? Only the scorer may ask."""
        return self._truth.get(address, False)

    @property
    def good_addresses(self) -> set[str]:
        return {address for address, good in self._truth.items() if good}

    @property
    def planted(self) -> int:
        return len(self.good_addresses)

    def outcome(self, address: str) -> float:
        """A recorded return in percent, for feeding `desk backtest`."""
        return self._outcome.get(address, -100.0)

    def outcomes(self, confirmed: set[str]) -> list[dict[str, Any]]:
        """Outcome records for every token, flagged by whether a desk confirmed it."""
        return [
            {
                "lead_id": pair["address"][:8],
                "ts": float(index),
                "confirmed": pair["address"] in confirmed,
                "return_pct": self.outcome(pair["address"]),
            }
            for index, pair in enumerate(self._pairs)
        ]

    # -- the market interface -------------------------------------------

    def recent_pairs(self, limit: int = 50) -> list[dict[str, Any]]:
        return [dict(pair) for pair in self._pairs[:limit]]

    def social_activity(self, address: str) -> dict[str, Any]:
        return dict(self._social.get(address, _blank_social()))

    # -- the chain interface --------------------------------------------

    def token_report(self, address: str) -> dict[str, Any]:
        report = self._chain.get(address)
        return dict(report["token"]) if report else _blank_token()

    def holder_distribution(self, address: str) -> dict[str, Any]:
        report = self._chain.get(address)
        return dict(report["holders_detail"]) if report else _blank_holders()

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:  # pragma: no cover
        raise NotImplementedError("the synthetic universe is not an HTTP source")


def _address(rng: random.Random, index: int) -> str:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    body = "".join(rng.choice(alphabet) for _ in range(36))
    return f"{index:04d}{body}"


def _pair(rng: random.Random, address: str, clean: bool) -> dict[str, Any]:
    if clean:
        return {
            "address": address,
            "symbol": "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(3)),
            "liquidity_usd": rng.uniform(18_000, 220_000),
            "age_minutes": rng.uniform(30, 3_000),
            "holders": int(rng.uniform(280, 3_000)),
            "volume_24h_usd": rng.uniform(30_000, 900_000),
            "source": "synthetic",
        }
    return {
        "address": address,
        "symbol": "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(3)),
        "liquidity_usd": rng.uniform(200, 40_000),
        "age_minutes": rng.uniform(2, 6_000),
        "holders": int(rng.uniform(5, 700)),
        "volume_24h_usd": rng.uniform(100, 120_000),
        "source": "synthetic",
    }


def _chain(rng: random.Random, clean: bool) -> dict[str, Any]:
    if clean:
        holders = int(rng.uniform(280, 3_000))
        return {
            "token": {
                "mint_authority": "revoked",
                "freeze_authority": "revoked",
                "lp_locked": True,
                "lp_burned": rng.random() < 0.5,
                "creator_share": rng.uniform(0.005, 0.11),
                "liquidity_usd": rng.uniform(18_000, 220_000),
                "transfer_tax": 0.0,
                "holders": holders,
            },
            "holders_detail": {
                "holders": holders,
                "top10_share": rng.uniform(0.10, 0.37),
                "creator_share": rng.uniform(0.005, 0.11),
                "sniper_share": rng.uniform(0.02, 0.24),
                "bundled_wallets": 0,
            },
        }
    holders = int(rng.uniform(5, 700))
    return {
        "token": {
            "mint_authority": "revoked" if rng.random() < 0.55 else _address(rng, 9999),
            "freeze_authority": "revoked" if rng.random() < 0.7 else _address(rng, 9998),
            "lp_locked": rng.random() < 0.45,
            "lp_burned": rng.random() < 0.2,
            "creator_share": rng.uniform(0.02, 0.75),
            "liquidity_usd": rng.uniform(200, 40_000),
            "transfer_tax": 0.0 if rng.random() < 0.85 else rng.uniform(0.01, 0.1),
            "holders": holders,
        },
        "holders_detail": {
            "holders": holders,
            "top10_share": rng.uniform(0.30, 0.95),
            "creator_share": rng.uniform(0.02, 0.75),
            "sniper_share": rng.uniform(0.10, 0.80),
            "bundled_wallets": 0 if rng.random() < 0.5 else int(rng.uniform(1, 20)),
        },
    }


def _social(rng: random.Random, clean: bool) -> dict[str, Any]:
    if clean:
        prior = rng.uniform(10, 200)
        return {
            "mentions_1h": prior * rng.uniform(1.4, 7.0),
            "unique_authors": int(rng.uniform(45, 400)),
            "bot_ratio": rng.uniform(0.04, 0.42),
            "median_account_age_days": rng.uniform(45, 900),
            "prior_mentions_1h": prior,
        }
    prior = rng.uniform(1, 120)
    return {
        "mentions_1h": prior * rng.uniform(0.3, 9.0),
        "unique_authors": int(rng.uniform(2, 120)),
        "bot_ratio": rng.uniform(0.20, 0.97),
        "median_account_age_days": rng.uniform(1, 200),
        "prior_mentions_1h": prior,
    }


def _outcome(rng: random.Random, good: bool) -> float:
    """Recorded return. Good tokens are not free money either -- they are a
    lottery with better odds, which is exactly what the backtest has to see."""
    if good:
        return rng.choice([-100.0, -60.0, -20.0, 30.0, 120.0, 400.0, 900.0])
    return rng.choice([-100.0, -100.0, -95.0, -80.0, -55.0, -20.0, 15.0, 60.0])


def _blank_token() -> dict[str, Any]:
    from .chain import UNKNOWN_TOKEN_REPORT

    return dict(UNKNOWN_TOKEN_REPORT)


def _blank_holders() -> dict[str, Any]:
    return {
        "holders": 0,
        "top10_share": 1.0,
        "creator_share": 1.0,
        "sniper_share": 1.0,
        "bundled_wallets": 0,
    }


def _blank_social() -> dict[str, Any]:
    return {
        "mentions_1h": 0,
        "unique_authors": 0,
        "bot_ratio": 1.0,
        "median_account_age_days": 0,
        "prior_mentions_1h": 0,
    }
