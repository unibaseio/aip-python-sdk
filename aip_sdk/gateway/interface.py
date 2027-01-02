"""A2A Client Interface and Task Handler Types."""

from abc import ABC, abstractmethod
from typing import (
    TYPE_CHECKING,
    AsyncGenerator,
    Callable,
    Optional,
)

from a2a.types import Task, Message
from aip_sdk.types import AgentCard

from aip_sdk.agent.context import AIPContext

if TYPE_CHECKING:
    from aip_sdk.a2a import StreamResponse


# Type alias for task handlers
# A TaskHandler receives a Task and yields StreamResponse events
TaskHandler = Callable[[Task], AsyncGenerator["StreamResponse", None]]


class A2AClientInterface(ABC):
    """Abstract interface for A2A clients."""

    @abstractmethod
    async def send_task(
        self,
        agent_id: str,
        message: Message,
        *,
        task_id: Optional[str] = None,
        context_id: Optional[str] = None,
        aip_context: Optional[AIPContext] = None,
    ) -> Task:
        """Send a task to an agent."""
        ...

    @abstractmethod
    async def get_agent_card(self, agent_id: str) -> Optional[AgentCard]:
        """Get the agent card (capabilities) for an agent."""
        ...

    async def close(self) -> None:
        """Clean up resources. Override in subclasses if needed."""
        pass

    async def __aenter__(self) -> "A2AClientInterface":
        return self

    async def __aexit__(self, *args) -> None:
        await self.close()
