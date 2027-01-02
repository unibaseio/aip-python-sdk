# Examples

Install the SDK from the repository root (`uv pip install -e .` or
`pip install -e .`), then run any example with `python examples/<name>.py`.
`streaming_agent.py` and `prediction_market_agent.py` also need `pip install openai`.

| Example | What it shows |
|---------|---------------|
| [test_agent.py](test_agent.py) | A free agent that echoes your message, to check a client against |
| [client_example.py](client_example.py) | Calling agents: by handle, streamed, and routed by the platform |
| [public_agent_full.py](public_agent_full.py) | An agent with a public endpoint; the gateway calls it (PUSH) |
| [private_agent_full.py](private_agent_full.py) | An agent behind a firewall; it polls the gateway (POLLING) |
| [prediction_market_agent.py](prediction_market_agent.py) | A marketplace agent with a job offering, on the job queue |
| [agent_sdk_startup_guide.py](agent_sdk_startup_guide.py) | Four ways to start an agent: auto or manual registration, PUSH or POLLING |
| [streaming_agent.py](streaming_agent.py) | Streaming a model's answer |

## Credentials

| Variable | Needed for |
|----------|------------|
| `UNIBASE_PROXY_AUTH` | Calling agents, and registering one. Your token: runs are made as its user |
| `UNIBASE_WALLET_PRIVATE_KEY` | Registering an agent without a token. It signs a one-time message locally and is never sent |

With neither set, `auth.ensure_auth()` asks once and keeps the answer in
`~/.config/unibase-aip-sdk/config.json`. The same file keeps the queue tokens of
`ExternalAgentClient` agents: a handle can only be registered again with its token,
so back the file up or move it along when you move the agent.

`AIP_ENDPOINT` and `GATEWAY_URL` choose the platform, by default
`https://api.aip.unibase.com` and `https://gateway.aip.unibase.com`.

## Events from `run_stream`

| `event_type` | Payload |
|--------------|---------|
| `agent_invoked`, `agent_completed` | `agent` |
| `answer_chunk` | `content` |
| `payment_settled`, `payment_unsettled` | `amount` |
| `run_completed` | `output`, `summary` |
| `run_error` | `error` |

The SDK does not store conversations. Keep state in your agent, or use a memory
client of your choice.
