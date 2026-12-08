"""Public market data.

STUB, same contract as chain.py: real class documents the shape, stub class
serves it from a fixture. Read-only; there is no venue client here and no
credential with trading scope anywhere in this package.
"""

from __future__ import annotations

import os
from typing import Any

from .base import ReadOnlyHTTPSource, load_fixture

#: What the scout reads out of a pair record.
PAIR_FIELDS = ("address", "symbol", "liquidity_usd", "age_minutes", "holders", "volume_24h_usd")


class MarketSource(ReadOnlyHTTPSource):
    """Real market reads against a public aggregator."""

    def __init__(self, base_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(
            name="market",
            base_url=base_url or os.environ.get("DESK_MARKET_URL", ""),
            api_key_env=kwargs.pop("api_key_env", "DESK_MARKET_API_KEY"),
            **kwargs,
        )

    def recent_pairs(self, limit: int = 50) -> list[dict[str, Any]]:
        """Recently listed pairs, newest first, mapped onto PAIR_FIELDS."""
        raise NotImplementedError(
            "MarketSource.recent_pairs is a stub. Map your aggregator's response onto "
            f"{PAIR_FIELDS}. Until then use StubMarketSource."
        )

    def social_activity(self, address: str) -> dict[str, Any]:
        """Mentions and authors for `address` over the last hour."""
        raise NotImplementedError(
            "MarketSource.social_activity is a stub. Expected keys: mentions_1h, "
            "unique_authors, bot_ratio, median_account_age_days, prior_mentions_1h."
        )


class StubMarketSource:
    """Fixture-backed market source. Enough leads to exercise the whole funnel."""

    name = "market"

    def __init__(self, pairs: list[dict[str, Any]] | None = None) -> None:
        self.pairs = pairs if pairs is not None else load_fixture("market.json")["pairs"]
        self.social = {} if pairs is not None else load_fixture("market.json").get("social", {})

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self.pairs

    def recent_pairs(self, limit: int = 50) -> list[dict[str, Any]]:
        return list(self.pairs[:limit])

    def social_activity(self, address: str) -> dict[str, Any]:
        return dict(
            self.social.get(
                address,
                {
                    "mentions_1h": 0,
                    "unique_authors": 0,
                    "bot_ratio": 1.0,
                    "median_account_age_days": 0,
                    "prior_mentions_1h": 0,
                },
            )
        )
