"""The SDK against a stand-in for the platform and gateway HTTP APIs."""
import asyncio
import json

import httpx
import pytest
from a2a.types import Message, Role, TextPart
from a2a.utils.message import get_message_text

from aip_sdk import AIPContext, AsyncAIPClient, ExternalAgentClient, GatewayA2AClient, GatewayError, auth
from aip_sdk import expose_as_a2a
from aip_sdk.agent import extract_aip_context, unwrap_message, wrap_message
from aip_sdk.exceptions import ExecutionError
from aip_sdk.messaging import MessageHelpers

KEY = "0x" + "0" * 63 + "1"
AGENT = "56:0x8004:7"


@pytest.fixture
def http(monkeypatch, tmp_path):
    """Route every httpx client in the SDK to ``handler``; keep config out of $HOME."""
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("UNIBASE_PROXY_AUTH", "PRIVY_TOKEN", "AIP_USER_ID", "UNIBASE_WALLET_PRIVATE_KEY"):
        monkeypatch.delenv(name, raising=False)
    real = httpx.AsyncClient

    def install(handler):
        monkeypatch.setattr(
            httpx, "AsyncClient", lambda **kw: real(**{**kw, "transport": httpx.MockTransport(handler)})
        )

    return install


def _platform(spent):
    """Registration by signature, as the platform checks it: each issued message once."""
    from eth_account import Account
    from eth_account.messages import encode_defunct

    issued = {}

    def handler(request):
        body = json.loads(request.content or b"{}")
        if request.url.path == "/agents/register/challenge":
            message = f"Create an AIP agent {len(issued)}"
            issued[message] = body["wallet"]
            return httpx.Response(200, json={"message": message})
        wallet = issued.pop(body.get("message"), None)
        signer = wallet and Account.recover_message(encode_defunct(text=body["message"]), signature=body["signature"])
        if not wallet or signer != wallet:
            return httpx.Response(401, json={"detail": "bad signature"})
        spent.append(body["chain_id"])
        agent_id = f"{body['chain_id']}:0x8004:7"
        return httpx.Response(200, json={"agent_id": agent_id, "gateway_token": f"t-{agent_id}"})

    return handler


def test_wallet_key_registers_on_every_chain_with_its_own_message(http, monkeypatch):
    monkeypatch.setenv("UNIBASE_WALLET_PRIVATE_KEY", KEY)
    spent = []
    http(_platform(spent))
    server = expose_as_a2a("A", lambda m: m, chain_ids=[56, 97], gateway_url="http://gw", aip_endpoint="http://aip")
    asyncio.run(server._register_with_aip())
    assert spent == [56, 97]
    assert server._registrations == [(56, AGENT), (97, "97:0x8004:7")]
    assert server._gateway_tokens[AGENT] == f"t-{AGENT}"


def test_polls_for_a_registration_made_elsewhere(http):
    server = expose_as_a2a(
        "A", lambda m: m, privy_token="x", gateway_url="http://gw", auto_register=False,
        registrations=[{"agent_id": AGENT, "gateway_token": "tok"}],
    )
    assert server.agent_id == AGENT
    assert server._registrations == [(56, AGENT)] and server._gateway_tokens == {AGENT: "tok"}


def _sse(*events):
    return httpx.Response(200, text="".join(f"data: {json.dumps(e)}\n\n" for e in events))


def test_run_calls_the_agent_as_the_token_holder(http):
    def handler(request):
        assert request.url.path == f"/invoke/{AGENT}/stream"
        assert request.headers["Authorization"] == "Bearer jwt"
        assert json.loads(request.content) == {"message": "hi", "chain_id": 56}
        return _sse(
            {"type": "payment_settled", "amount": 1, "run_id": "r"},
            {"type": "run_completed", "output": {"a": 1}, "run_id": "r"},
        )

    http(handler)
    result = asyncio.run(AsyncAIPClient("http://aip", token="jwt").run("hi", agent=AGENT, chain_id=56))
    assert (result.success, result.run_id, result.output) == (True, "r", {"a": 1})
    assert len(result.payments) == 1


def test_run_reports_what_went_wrong(http):
    http(lambda request: _sse({"type": "run_error", "error": "boom"}))
    assert asyncio.run(AsyncAIPClient("http://aip").run("hi")).error == "boom"

    http(lambda request: httpx.Response(401, json={"detail": "Not authenticated"}))

    async def stream():
        async for _ in AsyncAIPClient("http://aip").run_stream("hi"):
            pass

    with pytest.raises(ExecutionError, match="Not authenticated.*token"):
        asyncio.run(stream())


TASK = {
    "id": "T", "contextId": "C", "status": {"state": "completed"},
    "history": [{"messageId": "1", "role": "agent", "parts": [{"kind": "text", "text": "42"}]}],
}


def _ask(**kwargs):
    async def go():
        client = GatewayA2AClient("http://gw", poll_interval=0.001, max_poll_time=2, **kwargs)
        message = Message(message_id="m", role=Role.user, parts=[TextPart(text="q")])
        task = await client.send_task(AGENT, message)
        return get_message_text(task.history[-1]) if task.history else get_message_text(task.status.message)

    return asyncio.run(go())


def test_gateway_forwards_to_a_public_agent(http):
    def handler(request):
        assert request.url.path == f"/gateway/a2a/{AGENT}"
        return httpx.Response(200, json={"jsonrpc": "2.0", "result": TASK})

    http(handler)
    assert _ask() == _ask(mode="push") == "42"


@pytest.mark.parametrize("answer", [TASK, {"jsonrpc": "2.0", "id": "x", "result": TASK}, "42"])
def test_gateway_queues_for_a_polling_agent(http, answer):
    states = iter([httpx.Response(502), {"status": "processing"}, {"status": "completed"}])

    def handler(request):
        if request.method == "POST":
            return httpx.Response(202, json={"jsonrpc": "2.0", "result": {"task_id": "q1", "status": "queued"}})
        if request.url.path == "/gateway/tasks/q1/status":
            state = next(states)
            return state if isinstance(state, httpx.Response) else httpx.Response(200, json=state)
        assert request.url.path == "/gateway/tasks/q1/result"
        return httpx.Response(200, json={"result": answer})

    http(handler)
    assert _ask() == "42"


def test_gateway_errors_carry_the_reason(http):
    http(lambda request: httpx.Response(404, json={"detail": "Agent not found"}))
    with pytest.raises(GatewayError, match="Agent not found"):
        _ask()


def test_external_agent_keeps_its_token_across_restarts(http):
    accepted = []

    def handler(request):
        first = request.url.path.endswith("register-external") and not accepted
        if not first and request.headers.get("X-Agent-Token") != "secret":
            return httpx.Response(401, json={"detail": "no token"})
        accepted.append(request.url.path)
        return httpx.Response(200, json={"agent_id": "erc8004:h", "gateway_token": "secret", "task_id": "t1"})

    class Agent(ExternalAgentClient):
        async def execute_task(self, payload):
            return {}

    async def one_run():
        agent = Agent("h", "http://gw/")
        await agent.register()
        assert await agent.poll_task(1)
        await agent.complete_task("t1", {})
        await agent.send_heartbeat()

    http(handler)
    asyncio.run(one_run())
    asyncio.run(one_run())
    assert len(accepted) == 8
    assert auth.config_file().stat().st_mode & 0o777 == 0o600


def test_caller_context_travels_as_aip_metadata():
    context = AIPContext(run_id="run-1", caller_agent="agent:a", caller_chain=["user:0x1"], metadata={"k": "v"})
    message = Message(
        message_id="m", context_id="ctx", role=Role.user, parts=[TextPart(text="hi")],
        metadata={"mine": "kept", "_aip": {"run_id": "old", "caller_id": "x", "conversation_id": "conv-1"}},
    )
    sent = Message.model_validate_json(wrap_message(message, context).model_dump_json())
    assert "aip_context" not in sent.metadata and sent.context_id == "ctx"
    meta = MessageHelpers.get_aip_metadata(sent)
    assert (meta.run_id, meta.caller_id, meta.conversation_id) == ("run-1", "agent:a", "conv-1")
    clean, read_back = unwrap_message(sent)
    assert read_back == context and clean.metadata == {"mine": "kept"}


def test_reads_context_from_older_sdks():
    message = Message(
        message_id="m", role=Role.user, parts=[TextPart(text="hi")],
        metadata={"aip_context": {"run_id": "r", "caller_agent": "a", "caller_chain": ["u"]}},
    )
    assert extract_aip_context(message).caller_agent == "a"


@pytest.mark.parametrize("fee, price", [(None, 0.001), (0, 0), (0.5, 0.5)])
def test_a_fee_of_zero_means_free(fee, price):
    from aip_sdk import AgentConfig, CostModel

    config = AgentConfig(name="a", description="d", cost_model=CostModel(base_call_fee=fee))
    assert config.to_registration_dict()["price"]["amount"] == price
