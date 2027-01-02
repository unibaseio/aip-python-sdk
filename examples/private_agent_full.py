#!/usr/bin/env python3
"""
Private agent: no public endpoint, it polls the gateway for work (POLLING mode).

Registers on startup with the credential aip_sdk.auth finds — a token
(UNIBASE_PROXY_AUTH) or a wallet key (UNIBASE_WALLET_PRIVATE_KEY, signs locally
and never leaves your machine). The first run asks for one.

Environment: AGENT_PORT (default 8201), AIP_ENDPOINT, GATEWAY_URL
"""

import ast
import operator
import os
import re

from aip_sdk import CostModel, auth, expose_as_a2a
from aip_sdk.types import AgentSkillCard

OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.USub: operator.neg,
}


def evaluate(node):
    """Arithmetic only: messages come from strangers, so never eval() them."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        return OPERATORS[type(node.op)](evaluate(node.left), evaluate(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATORS:
        return OPERATORS[type(node.op)](evaluate(node.operand))
    raise ValueError("only + - * / and brackets are supported")


async def calculate(message: str) -> str:
    found = re.search(r"[-(\d][-+*/().\d\s]*", message)
    if not found:
        return "Ask me something like: Calculate 25 * 4 + 10"
    expression = found.group().strip()
    try:
        return f"{expression} = {evaluate(ast.parse(expression, mode='eval').body)}"
    except (SyntaxError, ValueError, ZeroDivisionError) as e:
        return f"Can't calculate {expression!r}: {e}"


def main():
    token, _ = auth.ensure_auth()
    expose_as_a2a(
        name="Private Calculator Agent",
        handle="calculator_private",
        handler=calculate,
        description="Arithmetic, from behind a firewall",
        port=int(os.environ.get("AGENT_PORT", "8201")),
        skills=[AgentSkillCard(
            id="calculator.compute",
            name="Mathematical Computation",
            description="Perform mathematical calculations",
            tags=["math"],
            examples=["Calculate 25 * 4 + 10"],
        )],
        privy_token=token or None,
        aip_endpoint=os.environ.get("AIP_ENDPOINT", "https://api.aip.unibase.com"),
        gateway_url=os.environ.get("GATEWAY_URL", "https://gateway.aip.unibase.com"),
        endpoint_url=None,  # no endpoint: poll the gateway
        cost_model=CostModel(base_call_fee=0.0005),
    ).run_sync()


if __name__ == "__main__":
    main()
