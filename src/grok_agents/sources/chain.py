"""Public chain reads.

STUB. The interface is fixed, the endpoint is not: whoever forks this points it
at their own RPC or indexer. `ChainSource.token_report` says exactly which
fields the auditor expects, and `StubChainSource` serves the same shape from a
bundled fixture so the desk and its tests run with no network and no keys.

Read-only by construction: it inherits `get` and nothing else. No signing, no
transaction submission, no simulation. See CLAUDE.md.
"""

from __future__ import annotations

import os
from typing import Any

from .base import ReadOnlyHTTPSource, load_fixture

#: What the auditor reads out of a token report. Anything missing is treated as
#: a defect, not as a pass: unknown fails closed.
TOKEN_REPORT_FIELDS = (
    "mint_authority",  # None or "revoked" is fine, an address is not
    "freeze_authority",
    "lp_locked",
    "lp_burned",
    "creator_share",  # fraction of supply, 0.0 - 1.0
    "liquidity_usd",
    "transfer_tax",
    "holders",
)

#: Returned for an address nobody can vouch for. Every flag is the bad one.
UNKNOWN_TOKEN_REPORT: dict[str, Any] = {
    "mint_authority": "unknown",
    "freeze_authority": "unknown",
    "lp_locked": False,
    "lp_burned": False,
    "creator_share": 1.0,
    "liquidity_usd": 0.0,
    "transfer_tax": 0.0,
    "holders": 0,
    "source": "unknown",
}


class ChainSource(ReadOnlyHTTPSource):
    """Real chain reads against an RPC or indexer of your choosing."""

    def __init__(self, base_url: str | None = None, **kwargs: Any) -> None:
        super().__init__(
            name="chain",
            base_url=base_url or os.environ.get("DESK_CHAIN_URL", ""),
            api_key_env=kwargs.pop("api_key_env", "DESK_CHAIN_API_KEY"),
            **kwargs,
        )

    def token_report(self, address: str) -> dict[str, Any]:
        """Return the fields in TOKEN_REPORT_FIELDS for `address`.

        Not implemented on purpose: the response shape differs per provider, and
        a wrong mapping here would silently clear tokens that should be rejected.
        Map your provider's fields onto TOKEN_REPORT_FIELDS and keep unknown
        failing closed.
        """
        raise NotImplementedError(
            "ChainSource.token_report is a stub. Point it at your indexer and map its "
            f"response onto {TOKEN_REPORT_FIELDS}. Until then use StubChainSource."
        )

    def holder_distribution(self, address: str) -> dict[str, Any]:
        """Holder counts and top-N concentration, as the flow analyst expects."""
        raise NotImplementedError(
            "ChainSource.holder_distribution is a stub. Expected keys: holders, "
            "top10_share, creator_share, sniper_share, bundled_wallets."
        )


class StubChainSource:
    """Fixture-backed chain source. No network, no keys, fails closed."""

    name = "chain"

    def __init__(self, reports: dict[str, dict[str, Any]] | None = None) -> None:
        self.reports = reports if reports is not None else load_fixture("chain.json")

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self.reports.get(path, dict(UNKNOWN_TOKEN_REPORT))

    def token_report(self, address: str) -> dict[str, Any]:
        report = self.reports.get(address)
        if report is None:
            return dict(UNKNOWN_TOKEN_REPORT)
        return {**UNKNOWN_TOKEN_REPORT, **report.get("token", report)}

    def holder_distribution(self, address: str) -> dict[str, Any]:
        report = self.reports.get(address, {})
        return report.get(
            "holders_detail",
            {
                "holders": 0,
                "top10_share": 1.0,
                "creator_share": 1.0,
                "sniper_share": 1.0,
                "bundled_wallets": 0,
            },
        )
