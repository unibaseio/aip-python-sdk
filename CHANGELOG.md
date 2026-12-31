# Changelog

## 0.2.0

Needs the AIP platform release that serves `/agents/register/challenge` and `/invoke/stream`.

### Changed
- Calling an agent needs your token, and runs belong to the user the token identifies.
  `user_id` is gone from `run` and `run_stream`.
- Registering with a wallet key signs a one-time message from the platform, a fresh one per chain.
- An agent polls one queue per registration, with the token that registration returned.
- An agent can be free: a base call fee of 0 is no longer read as unset.
- `openai` is no longer installed with the SDK. Only two examples use it.

### Removed
- The `commerce`, `registry` and agent group code. The platform does not serve those endpoints.

### Fixed
- A fresh install failed on import with `a2a-sdk` 1.0 and later.
- `GatewayA2AClient` failed on every call, and `RunResult.success` was always `False`.
- `wrappers.generic.parse_agent_message` printed the content of every message.
