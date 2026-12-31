"""Gateway A2A Client - call an agent through the gateway."""

from typing import Any, Dict, Optional
import asyncio
import json
import logging
import uuid

import httpx
from a2a.types import Message, Role, Task, TaskState, TaskStatus, TextPart

from aip_sdk.agent.context import AIPContext, wrap_message
from aip_sdk.gateway.interface import A2AClientInterface
from aip_sdk.types import AgentCard

logger = logging.getLogger(__name__)


class GatewayError(Exception):
    """Gateway communication error."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class TaskTimeoutError(Exception):
    """Task execution timed out."""

    def __init__(self, task_id: str, timeout: float):
        self.task_id = task_id
        self.timeout = timeout
        super().__init__(f"Task {task_id} timed out after {timeout}s")


class GatewayA2AClient(A2AClientInterface):
    """A2A client for gateway-mediated agent communication.

    The gateway knows how each agent is reached: it forwards to agents with a
    public endpoint and queues for agents that poll. Callers don't choose, so
    ``mode`` is accepted for older callers and ignored.
    """

    def __init__(
        self,
        gateway_url: str,
        *,
        mode: Optional[str] = None,
        timeout: float = 60.0,
        poll_interval: float = 1.0,
        max_poll_time: float = 300.0,
        headers: Optional[Dict[str, str]] = None,
    ):
        """Initialize Gateway A2A client."""
        self._gateway_url = gateway_url.rstrip("/")
        self._timeout = timeout
        self._poll_interval = poll_interval
        self._max_poll_time = max_poll_time
        self._headers = headers or {}
        self._client: Optional[httpx.AsyncClient] = None
        self._agent_cards: Dict[str, AgentCard] = {}

    @property
    def gateway_url(self) -> str:
        """Get the gateway URL."""
        return self._gateway_url

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self._timeout, headers=self._headers)
        return self._client

    async def send_task(
        self,
        agent_id: str,
        message: Message,
        *,
        task_id: Optional[str] = None,
        context_id: Optional[str] = None,
        aip_context: Optional[AIPContext] = None,
    ) -> Task:
        """Send a message to an agent and wait for its Task."""
        if aip_context:
            message = wrap_message(message, aip_context)
        task_id = task_id or str(uuid.uuid4())
        params: Dict[str, Any] = {"id": task_id, "message": message.model_dump(mode="json")}
        if context_id:
            params["contextId"] = context_id
        if message.metadata:
            params["metadata"] = message.metadata

        client = await self._get_client()
        try:
            response = await client.post(
                f"{self._gateway_url}/gateway/a2a/{agent_id}",
                json={"jsonrpc": "2.0", "method": "message/send", "params": params, "id": task_id},
            )
        except httpx.RequestError as e:
            raise GatewayError(f"Request error: {e}") from e
        data = _body(response)
        if data.get("error"):
            error = data["error"]
            text = error.get("message") if isinstance(error, dict) else error
            raise GatewayError(f"Task failed: {text}", status_code=response.status_code)
        if response.is_error:
            raise GatewayError(
                f"Gateway error {response.status_code}: {data.get('detail', '')}",
                status_code=response.status_code,
            )

        result = data.get("result") or {}
        if response.status_code == 202 and result.get("status") == "queued":
            result = await self._wait_for_result(client, result["task_id"])
        return _to_task(result, task_id, context_id, message)

    async def _wait_for_result(self, client: httpx.AsyncClient, queue_id: str) -> Dict[str, Any]:
        """Poll the gateway until the agent has answered a queued task."""
        url = f"{self._gateway_url}/gateway/tasks/{queue_id}"
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._max_poll_time
        while loop.time() < deadline:
            await asyncio.sleep(self._poll_interval)
            try:
                response = await client.get(f"{url}/status")
                if response.status_code >= 500:
                    continue
                if response.is_error:
                    raise GatewayError(
                        f"Gateway lost task {queue_id}: HTTP {response.status_code}",
                        status_code=response.status_code,
                    )
                status = response.json()
                if status["status"] == "completed":
                    done = await client.get(f"{url}/result")
                    if done.status_code >= 500:
                        continue
                    done.raise_for_status()
                    # The agent answers with a JSON-RPC response around its Task.
                    answer = done.json().get("result") or {}
                    if isinstance(answer, dict) and answer.get("jsonrpc"):
                        if answer.get("error"):
                            return _failed(answer["error"].get("message", "Agent error"))
                        return answer.get("result") or {}
                    return answer
                if status["status"] in ("failed", "timeout", "canceled", "cancelled"):
                    return _failed(status.get("error") or f"Task {status['status']}")
            except httpx.RequestError as e:
                logger.warning(f"Error polling task status: {e}")
        raise TaskTimeoutError(queue_id, self._max_poll_time)

    async def get_agent_card(self, agent_id: str) -> Optional[AgentCard]:
        """Get agent card via gateway."""
        if agent_id in self._agent_cards:
            return self._agent_cards[agent_id]
        return await self._fetch_card(f"{self._gateway_url}/gateway/agents/{agent_id}/card", agent_id)

    async def discover_agent(self, endpoint_url: str) -> Optional[AgentCard]:
        """Fetch the card an agent serves at its own endpoint."""
        return await self._fetch_card(f"{endpoint_url.rstrip('/')}/.well-known/agent-card.json")

    async def _fetch_card(self, url: str, key: Optional[str] = None) -> Optional[AgentCard]:
        client = await self._get_client()
        try:
            response = await client.get(url)
            response.raise_for_status()
            card = AgentCard.model_validate(response.json())
        except Exception as e:
            logger.warning(f"No agent card at {url}: {e}")
            return None
        self._agent_cards[key or card.name] = card
        return card

    async def close(self) -> None:
        """Clean up resources."""
        if self._client:
            await self._client.aclose()
            self._client = None
        self._agent_cards.clear()


def _body(response: httpx.Response) -> Dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        return {"detail": response.text[:200]}
    return data if isinstance(data, dict) else {"result": data}


def _failed(error: str) -> Dict[str, Any]:
    return {
        "status": {
            "state": "failed",
            "message": {
                "messageId": str(uuid.uuid4()),
                "role": "agent",
                "parts": [{"kind": "text", "text": error}],
            },
        }
    }


def _to_task(result: Any, task_id: str, context_id: Optional[str], message: Message) -> Task:
    """The agent's answer as a Task, whatever shape it chose.

    A2A lets ``message/send`` answer with a Task or a Message, and simple queue
    agents answer with plain JSON; callers read a Task's history either way.
    """
    if isinstance(result, dict) and "status" in result and isinstance(result["status"], dict):
        return Task.model_validate({"id": task_id, "contextId": context_id or task_id, **result})
    if isinstance(result, dict) and result.get("role") and "parts" in result:
        reply = Message.model_validate({"messageId": str(uuid.uuid4()), **result})
    else:
        text = result if isinstance(result, str) else json.dumps(result)
        reply = Message(message_id=str(uuid.uuid4()), role=Role.agent, parts=[TextPart(text=text)])
    return Task(
        id=task_id,
        context_id=context_id or task_id,
        status=TaskStatus(state=TaskState.completed),
        history=[message, reply],
    )
