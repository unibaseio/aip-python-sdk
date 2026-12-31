#!/usr/bin/env python3
"""
Test agent: a free agent that answers every call with the text it received.

Call it to check a client end to end without paying and without running an agent
of your own. It polls the gateway, so it needs no public URL.

Environment:
- UNIBASE_PROXY_AUTH or UNIBASE_WALLET_PRIVATE_KEY  the agent's owner
- AIP_CHAIN_IDS  comma-separated, default 97,84532 (the testnets)
- AGENT_HANDLE   default unibase-test
- AGENT_PORT     default 8202; GET /health answers on it
- AIP_ENDPOINT, GATEWAY_URL
"""

import os
from datetime import datetime, timezone

from aip_sdk import CostModel, auth, expose_as_a2a

MAX_ECHO = 500


async def echo(message: str) -> str:
    text = message.strip()
    if len(text) > MAX_ECHO:
        text = text[:MAX_ECHO] + "..."
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return f"Your call works. Received at {now}: {text or '(empty message)'}"


def main():
    token, _ = auth.ensure_auth()
    expose_as_a2a(
        name="Unibase Test Agent",
        handle=os.environ.get("AGENT_HANDLE", "unibase-test"),
        handler=echo,
        description="Free. Answers every call with the text it received, so you can test your client.",
        port=int(os.environ.get("AGENT_PORT", "8202")),
        privy_token=token or None,
        aip_endpoint=os.environ.get("AIP_ENDPOINT", "https://api.aip.unibase.com"),
        gateway_url=os.environ.get("GATEWAY_URL", "https://gateway.aip.unibase.com"),
        chain_ids=[int(c) for c in os.environ.get("AIP_CHAIN_IDS", "97,84532").split(",")],
        cost_model=CostModel(base_call_fee=0),
    ).run_sync()


if __name__ == "__main__":
    main()
