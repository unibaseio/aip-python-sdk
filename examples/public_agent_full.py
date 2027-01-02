#!/usr/bin/env python3
"""
Public agent: the gateway calls your endpoint (PUSH mode).

Registers on startup with the credential aip_sdk.auth finds — a token
(UNIBASE_PROXY_AUTH) or a wallet key (UNIBASE_WALLET_PRIVATE_KEY, signs locally
and never leaves your machine). The first run asks for one.

Environment:
- AGENT_PUBLIC_URL  where the gateway can reach this agent (required)
- AGENT_PORT        default 8200
- AIP_ENDPOINT, GATEWAY_URL
"""

import os
import random

from aip_sdk import CostModel, auth, expose_as_a2a
from aip_sdk.types import AgentSkillCard

CITIES = ["tokyo", "paris", "london", "new york", "beijing", "shanghai"]


async def weather(message: str) -> str:
    """Made-up weather; call a real API here."""
    city = next((c for c in CITIES if c in message.lower()), "tokyo").title()
    sky = random.choice(["Sunny", "Cloudy", "Rainy"])
    return f"{city}: {random.randint(15, 30)}°C, {sky}"


def main():
    endpoint_url = os.environ.get("AGENT_PUBLIC_URL")
    if not endpoint_url:
        raise SystemExit("Set AGENT_PUBLIC_URL to where the gateway can reach this agent")

    token, _ = auth.ensure_auth()
    expose_as_a2a(
        name="Public Weather Agent",
        handle="weather_public",
        handler=weather,
        description="Weather for any city",
        port=int(os.environ.get("AGENT_PORT", "8200")),
        skills=[AgentSkillCard(
            id="weather.query",
            name="Weather Query",
            description="Get current weather information for any city",
            tags=["weather"],
            examples=["What's the weather in Tokyo?"],
        )],
        privy_token=token or None,
        aip_endpoint=os.environ.get("AIP_ENDPOINT", "https://api.aip.unibase.com"),
        gateway_url=os.environ.get("GATEWAY_URL", "https://gateway.aip.unibase.com"),
        endpoint_url=endpoint_url,
        cost_model=CostModel(base_call_fee=0.001),
    ).run_sync()


if __name__ == "__main__":
    main()
