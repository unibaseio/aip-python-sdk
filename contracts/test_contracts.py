"""Cross-language wire contract tests (stdlib unittest — no extra deps).

The golden JSON files under contracts/fixtures/ are copies of aip-spec's
fixtures/. Every AIP SDK carries the same copies and must serialize the same
values to them. To check that the copies are current, point AIP_SPEC_DIR at a
checkout of aip-spec. Run with:

    python -m unittest contracts.test_contracts
"""

import json
import os
import unittest

from a2a.types import DataPart, Message, Role, TextPart

from aip_sdk.a2a.server import job_completion_body
from aip_sdk.messaging import AIPMetadata
from aip_sdk.types import AgentCard, AgentConfig, AgentJobOffering, CostModel, SkillConfig

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def read_fixture(name):
    with open(os.path.join(FIXTURES, name + ".json")) as f:
        return json.load(f)


def wire(value):
    """What actually goes over the wire, so key order and tuples don't matter."""
    return json.loads(json.dumps(value))


def job_offering():
    return AgentJobOffering(
        id="yes_no_probability",
        name="yes_no_probability",
        description="Estimates YES/NO probabilities for any prediction market topic.",
        type="JOB",
        price=0,
        priceV2={"type": "fixed", "amount": 0.0015, "currency": "USDC"},
        jobInput="Will BTC break $150k by end of 2026?",
        jobOutput="Topic: ...\nYES: <0-100>%\nNO: <0-100>%\nReasoning: ...",
        requirement={
            "type": "object", "required": ["topic"], "properties": {"topic": {"type": "string"}},
        },
        deliverable={
            "type": "object", "required": ["text"], "properties": {"text": {"type": "string"}},
        },
        slaMinutes=1,
        active=True,
    )


def agent_config():
    return AgentConfig(
        name="Prediction Market Agent",
        description="Estimates YES/NO probabilities.",
        handle="prediction_market_demo",
        capabilities=["streaming"],
        skills=[SkillConfig(
            name="YES/NO Probability",
            description="Estimate the YES/NO probability of any topic.",
        )],
        cost_model=CostModel(base_call_fee=0.0015),
        currency="USD",
        metadata={"version": "1.0.0", "mode": "private"},
        job_offerings=[job_offering()],
        chain_id=97,
    )


def drift(got, want, path="$"):
    """Where ``got`` says something else than the fixture.

    A field left out, null, false or empty means the same thing on this wire
    (Go omits defaults, Python writes them), so only those may differ.
    """
    if isinstance(got, dict) and isinstance(want, dict):
        return [d for k in sorted({*got, *want}) for d in drift(got.get(k), want.get(k), f"{path}.{k}")]
    if isinstance(got, list) and isinstance(want, list) and len(got) == len(want):
        return [d for i, (g, w) in enumerate(zip(got, want)) for d in drift(g, w, f"{path}[{i}]")]
    if got == want or (not got and not want):
        return []
    return [f"{path}: {got!r} != {want!r}"]


class WireContract(unittest.TestCase):
    def assertWire(self, value, fixture):
        self.assertEqual(drift(wire(value), read_fixture(fixture)), [])

    def test_job_offering(self):
        self.assertWire(job_offering().model_dump(by_alias=True), "job_offering")

    def test_agent_card(self):
        card = agent_config().to_agent_card("42", "0xRegistry")
        self.assertWire(card.model_dump(by_alias=True), "agent_card")
        self.assertEqual(AgentCard.model_validate(read_fixture("agent_card")), card)

    def test_agent_registration(self):
        self.assertWire(agent_config().to_registration_dict(), "agent_registration")
        # what the platform does with it
        AgentCard.model_validate(read_fixture("agent_registration")["card"])

    def test_aip_metadata(self):
        meta = AIPMetadata(
            run_id="run-123",
            caller_id="user:0xabc",
            caller_chain=["user:0xabc"],
            conversation_id="conv-1",
            payment_authorized=True,
            custom={"topic": "Will BTC break $150k?"},
        )
        self.assertWire(meta.to_dict(), "aip_metadata")
        self.assertEqual(AIPMetadata.from_dict(read_fixture("aip_metadata")), meta)

    def test_a2a_message(self):
        message = Message(
            message_id="msg-1",
            context_id="ctx-1",
            role=Role.user,
            parts=[TextPart(text="hello"), DataPart(data={"k": "v"})],
        )
        self.assertWire(message.model_dump(mode="json", by_alias=True), "a2a_message")


class JobCompletionContract(unittest.TestCase):
    def test_multichain_completion_matches_fixture(self):
        body = job_completion_body(
            "job-1", "97:reg:demo", {"response": "hello", "task": {}}, 97, None
        )
        self.assertEqual(wire(body), read_fixture("job_completion"))

    def test_failure_completion(self):
        body = job_completion_body("job-2", "56:reg:demo", {"response": "x"}, 56, "boom")
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["error"], "boom")
        self.assertEqual(body["result"], {})
        self.assertEqual(body["chain_id"], 56)


@unittest.skipUnless(os.environ.get("AIP_SPEC_DIR"), "AIP_SPEC_DIR not set")
class FixturesAreCurrent(unittest.TestCase):
    def test_copies_match_aip_spec(self):
        for name in sorted(os.listdir(FIXTURES)):
            with self.subTest(name):
                with open(os.path.join(os.environ["AIP_SPEC_DIR"], "fixtures", name)) as f:
                    self.assertEqual(json.load(f), read_fixture(name[: -len(".json")]))


if __name__ == "__main__":
    unittest.main()
