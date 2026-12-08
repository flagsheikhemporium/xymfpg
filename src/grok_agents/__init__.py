# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""grok-agents: a multi-agent research desk for crypto markets.

It scans, verifies, threads and reports. It does not trade, does not sign,
does not hold keys. See CLAUDE.md, section "What this project is NOT".
"""

__version__ = "0.1.0"

# The one sentence that has to survive every refactor.
BOUNDARY = (
    "This desk produces a threaded, sourced, scored research report. "
    "A human reads it and decides. No orders, no signing, no keys, no sizing."
)

__all__ = ["BOUNDARY", "__version__"]
