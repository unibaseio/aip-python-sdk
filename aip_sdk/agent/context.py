"""AIP Context Envelope for A2A Messages."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from a2a.types import Message
from pydantic import BaseModel, Field

from aip_sdk.messaging.types import AIP_METADATA_KEY


class PaymentContextData(BaseModel):
    """Serializable payment context data for embedding in A2A messages."""

    run_id: str
    caller: str
    actor: str
    chain: List[str] = Field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> PaymentContextData:
        return cls.model_validate(data)


class AIPContext(BaseModel):
    """AIP system context embedded in A2A message metadata."""

    run_id: str
    caller_agent: str
    caller_chain: List[str] = Field(default_factory=list)
    payment_context: Optional[PaymentContextData] = None
    memory_scope: Optional[str] = None
    event_bus_id: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary for embedding in A2A metadata."""
        result: Dict[str, Any] = {
            "run_id": self.run_id,
            "caller_agent": self.caller_agent,
            "caller_chain": self.caller_chain,
        }
        if self.payment_context:
            result["payment_context"] = self.payment_context.to_dict()
        if self.memory_scope:
            result["memory_scope"] = self.memory_scope
        if self.event_bus_id:
            result["event_bus_id"] = self.event_bus_id
        if self.metadata:
            result["metadata"] = self.metadata
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> AIPContext:
        """Deserialize from dictionary."""
        payment_data = data.get("payment_context")
        return cls(
            run_id=data["run_id"],
            caller_agent=data["caller_agent"],
            caller_chain=data.get("caller_chain", []),
            payment_context=PaymentContextData.from_dict(payment_data)
            if payment_data
            else None,
            memory_scope=data.get("memory_scope"),
            event_bus_id=data.get("event_bus_id"),
            metadata=data.get("metadata", {}),
        )

    def spawn_child(self, target_agent: str) -> AIPContext:
        """Create a child context for delegating to another agent."""
        new_chain = self.caller_chain + [self.caller_agent]

        child_payment = None
        if self.payment_context:
            child_payment = PaymentContextData(
                run_id=self.payment_context.run_id,
                caller=self.caller_agent,
                actor=target_agent,
                chain=new_chain,
            )

        return AIPContext(
            run_id=self.run_id,
            caller_agent=self.caller_agent,
            caller_chain=new_chain,
            payment_context=child_payment,
            memory_scope=self.memory_scope,
            event_bus_id=self.event_bus_id,
            metadata=self.metadata.copy(),
        )


# AIP metadata travels under one key, "_aip" (see aip-spec). Older SDKs sent the
# caller context under "aip_context"; it is still read, never written.
AIP_CONTEXT_KEY = AIP_METADATA_KEY
LEGACY_CONTEXT_KEY = "aip_context"


def _to_wire(ctx: AIPContext, existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """AIPContext as ``_aip`` metadata; what the schema has no field for goes in ``custom``."""
    existing = existing or {}
    custom = {**existing.get("custom", {}), **ctx.metadata}
    if ctx.payment_context:
        custom["payment_context"] = ctx.payment_context.to_dict()
    if ctx.event_bus_id:
        custom["event_bus_id"] = ctx.event_bus_id
    wire = {
        "payment_authorized": True,
        **existing,
        "run_id": ctx.run_id,
        "caller_id": ctx.caller_agent,
        "caller_chain": ctx.caller_chain,
    }
    if ctx.memory_scope:
        wire["memory_scope"] = ctx.memory_scope
    if custom:
        wire["custom"] = custom
    return wire


def _from_metadata(metadata: Optional[Dict[str, Any]]) -> Optional[AIPContext]:
    metadata = metadata or {}
    wire = metadata.get(AIP_METADATA_KEY)
    if wire:
        custom = dict(wire.get("custom") or {})
        return AIPContext.from_dict({
            "run_id": wire["run_id"],
            "caller_agent": wire["caller_id"],
            "caller_chain": wire.get("caller_chain") or [],
            "memory_scope": wire.get("memory_scope"),
            "payment_context": custom.pop("payment_context", None),
            "event_bus_id": custom.pop("event_bus_id", None),
            "metadata": custom,
        })
    legacy = metadata.get(LEGACY_CONTEXT_KEY)
    return AIPContext.from_dict(legacy) if legacy else None


def wrap_message(
    message: Message,
    aip_context: AIPContext,
) -> Message:
    """Embed AIP context into an A2A message's metadata."""
    metadata = dict(message.metadata or {})
    metadata.pop(LEGACY_CONTEXT_KEY, None)
    metadata[AIP_METADATA_KEY] = _to_wire(aip_context, metadata.get(AIP_METADATA_KEY))
    return message.model_copy(update={"metadata": metadata})


def unwrap_message(message: Message) -> Tuple[Message, Optional[AIPContext]]:
    """The message without its AIP metadata, and the context it carried."""
    context = _from_metadata(message.metadata)
    if not message.metadata:
        return message, None
    metadata = {
        k: v for k, v in message.metadata.items()
        if k not in (AIP_METADATA_KEY, LEGACY_CONTEXT_KEY)
    }
    return message.model_copy(update={"metadata": metadata or None}), context


def extract_aip_context(message: Message) -> Optional[AIPContext]:
    """Extract AIP context from message without modifying it."""
    return _from_metadata(message.metadata)
