# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""The constraint from CLAUDE.md, enforced by a test instead of by good intentions.

If a future change adds a signing library, a wallet, or a private key path, this
is where it fails. Deleting this file is not a fix.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "grok_agents"
PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"

#: Anything that can sign a transaction or hold a key does not belong here.
FORBIDDEN_DEPENDENCIES = (
    "solana",
    "solders",
    "web3",
    "eth-account",
    "ccxt",
    "bitcoinlib",
    "hdwallet",
    "mnemonic",
    "bip32",
)

#: Words that would mean this package grew a write path.
FORBIDDEN_CALLS = (
    "send_transaction",
    "sign_transaction",
    "signAndSend",
    "private_key",
    "seed_phrase",
    "mnemonic",
    "keypair",
)


def _python_files() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def test_no_dependency_can_sign_a_transaction() -> None:
    config = tomllib.loads(PYPROJECT.read_text())
    declared = config["project"]["dependencies"] + [
        item
        for extra in config["project"].get("optional-dependencies", {}).values()
        for item in extra
    ]
    lowered = " ".join(declared).lower()
    for name in FORBIDDEN_DEPENDENCIES:
        assert name not in lowered, f"{name} can sign transactions; it does not belong here"


def test_no_module_reaches_for_a_key_or_a_write_path() -> None:
    offenders: list[str] = []
    for path in _python_files():
        text = path.read_text()
        for marker in FORBIDDEN_CALLS:
            # the words may appear in prose that forbids them; code may not use them
            for line in text.splitlines():
                stripped = line.strip()
                if marker in stripped and not _is_prose(stripped):
                    offenders.append(f"{path.name}: {stripped}")
    assert not offenders, "write path or key handling found:\n" + "\n".join(offenders)


def test_http_layer_exposes_no_write_verb() -> None:
    from grok_agents.sources.base import ReadOnlyHTTPSource, WriteAttempted

    source = ReadOnlyHTTPSource(name="x", base_url="https://example.invalid")
    for verb in ("post", "put", "patch", "delete"):
        with pytest.raises(WriteAttempted):
            getattr(source, verb)("/orders", {"side": "buy"})


def test_every_role_declares_where_it_stops() -> None:
    from grok_agents.roles import Auditor, FlowAnalyst, Reporter, Scout, SocialAnalyst

    for role in (Scout(), Auditor(), FlowAnalyst(), SocialAnalyst(), Reporter()):
        assert "WHERE YOU STOP" in role.boundary
        assert len(role.boundary.strip().splitlines()) >= 3


def test_the_package_says_out_loud_what_it_is_not() -> None:
    from grok_agents import BOUNDARY

    lowered = BOUNDARY.lower()
    assert "no orders" in lowered and "no keys" in lowered


def _is_prose(line: str) -> bool:
    """A comment, a docstring line, or a string constant that forbids the thing."""
    return line.startswith(("#", '"', "'", "*")) or line.startswith(("raise ", "assert "))
