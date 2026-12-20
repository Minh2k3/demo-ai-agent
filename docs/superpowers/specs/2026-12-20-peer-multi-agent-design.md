# Peer-to-Peer Multi-Agent (`PeerRoom`) Design

**Date:** 2026-12-20
**Status:** Draft — awaiting user approval
**Scope:** Small feature addition to `demo-ai-agent`

---

## 1. Intent & Why

Upgrade `demo-ai-agent` with an optional 2-agent peer-to-peer mode so the user can directly observe two equal agents talking to each other in two simple scenarios:
1. **Verify (`verify`)**: One agent answers the user's question; the second agent independently verifies (including calling tools against the same DB/calculator) and either critiques or confirms.
2. **Collaborate (`collab`)**: Both agents think together, refine each other's ideas, and converge on a shared final answer.

## 2. Goals, Non-Goals, Anti-Goals

### Goals
- Keep single-agent mode **100% unchanged** when multi-agent is off (`peers = false` / `--peers=off`).
- Allow enabling a 2nd peer agent via a simple toggle in `config.toml` / CLI (`peers`, `peer_mode`, `max_rounds`), with **no per-agent tool or DB configuration**.
- Both peers share the same `ToolRegistry`, `TodoWorld` (`todo.db`), and `LongMemory`. Each peer can use the same `LLMClient` or a different LLM provider/model (`provider` for AgentA, optional `peer_provider` for AgentB).
- Automatic turn-taking discussion: the user asks once in REPL or one-shot CLI, watches each peer's turn + trace live in the terminal, and receives the final agreed answer.
- Preserve short-term memory (`ConversationMemory`) across user turns in REPL.

### Non-Goals
- Interactive group chat (`@mention` routing, user interrupting mid-discussion).
- Per-agent tool restrictions, separate databases, or 3+ agent topologies.
- External frameworks or async/networked agent runtimes.

### Anti-Goals
- Adding latency, extra LLM calls, or prompt changes when `peers = false`.
- Unbounded back-and-forth loops between peers.
- Complex configuration that breaks `demo-ai-agent`'s minimal educational style.

## 3. Constraints
- Pure Python (`>= 3.12`), zero new external dependencies (`httpx`, `python-dotenv`, stdlib only).
- Must work reliably with all 3 adapters (Gemini, Anthropic, Ollama including small local models like `qwen2.5:7b`).
- Existing tests (`tests/p0_trace.py` through `tests/p6_longmem.py`) must continue passing without modification.
- New test suite (`tests/p7_peers.py`) must support `--offline` (via `ScriptedLLM`) and online runs.

## 4. Approaches Considered

| Approach | Summary | Trade-off | Verdict |
|---|---|---|---|
| **1. `PeerRoom` (Turn-taking shared room)** | Lightweight wrapper around 2 `Agent` instances sharing tools/world; alternating turns until consensus (`[AGREE]`) or `max_rounds`. | Fixed A ↔ B alternation, but symmetric, predictable, guaranteed to run both peers even on small models, minimal diff to `Agent`. | **Chosen** |
| **2. Peer-as-a-Tool (`ask_peer`)** | Register `ask_peer(msg)` in `ToolRegistry` so Agent A can call Agent B. | Asymmetric (boss/worker in practice); small models often forget to call the tool; nested traces harder to read. | Rejected |
| **3. `MessageBus` + Inbox** | Per-agent inboxes with `send_message` tool and quiescence scheduler. | Scales to N agents, but over-engineered for 2 peers with extra inbox/termination complexity. | Rejected |

## 5. Design Details

### 5.1 Configuration (`config.py`, `config.toml`)
Four minimal keys (CLI > `config.toml` > env > default):
- `peers: bool = False` (`--peers=on|off`, env `PEERS`) — toggles 2-agent mode.
- `peer_mode: str = "verify"` (`--peer-mode=verify|collab`, env `PEER_MODE`) — discussion style.
- `max_rounds: int = 4` (`--max-rounds=<int>`, env `MAX_ROUNDS`, clamped to `>= 2`) — max total peer turns per user question.
- `peer_provider: str | None = None` (`--peer-provider`, env `PEER_PROVIDER`) — optional LLM provider (or `provider:model`, e.g. `gemini`, `ollama:qwen2.5:7b`) for `AgentB`; if empty, `AgentB` reuses `AgentA`'s `LLMClient`.

### 5.2 Minimal Changes to `LLMClient` & `Agent` (`agent_demo/llm/base.py`, `agent_demo/agent.py`)
- `make_client(provider=None)`: support optional `"provider:model"` syntax (split on first `:`) in addition to plain `"gemini"` / `"anthropic"` / `"ollama"`, so either agent can pick both provider and model without extra env vars.
- Add optional `name: str = "Agent"` to `Agent` so trace logs show `AgentA ──▶ Tool.list_todos` and `AgentB ──▶ LLM[...]`.
- Add optional `reset_trace: bool = True` to `Agent.run()` so `PeerRoom` resets the step counter once per user question instead of resetting between peers.

### 5.3 `PeerRoom` (`agent_demo/peer_room.py`)
- Wraps `agent_a` and `agent_b` (both `Agent` instances with `memory=None`, sharing `tools` and `long_memory`, and each using its own `LLMClient` when `peer_provider` is set or sharing one when omitted).
- Exposes the same surface used by `main.py`: `.run(user_input) -> RoomResult` (with `answer`, `steps`, `stop_reason`, `turns`), `.set_lang(lang)`, `.llm`, `.memory`, `.long_memory`.
- **Turn flow:**
  1. Reset trace once; load prior `(user, final_answer)` turns from room-level `ConversationMemory` (if enabled).
  2. Round 1 (`AgentA`): receives the user's question (plus prior conversation summary/context if any) and responds (calling tools as needed).
  3. Round 2..`max_rounds` (alternating `AgentB`, `AgentA`, ...): receives the user's original question + the peer transcript so far, plus a concise mode instruction (`verify` or `collab`).
  4. **Live display:** invokes an optional `on_turn(round_idx, speaker, text, agreed)` callback so `main.py` prints each peer's message in real time with distinct colors.
  5. **Consensus & Termination:**
     - From Round 2 onward, if a peer's reply begins with `[AGREE]`, the room stops early (`stop_reason="consensus"`). The final answer is the text after `[AGREE]` (or, if empty/trivial, the previous peer's message).
     - If `max_rounds` is reached without `[AGREE]`, the room stops (`stop_reason="max_rounds"`) and returns the latest peer's answer.
  6. Save `(user_input, final_answer)` to room-level `ConversationMemory` (if enabled) so follow-up questions keep context without bloating memory with internal debate.

### 5.4 CLI, Trace & Colors (`main.py`, `colors.py`) — *proposed defaults*
- `build_agent(cfg)` returns plain `Agent` when `cfg.peers` is `False`, and `PeerRoom` when `cfg.peers` is `True`.
- `cfg.describe(llm)` appends `| Peers=OFF` or `| Peers=on(mode=verify,max_rounds=4)`.
- Distinct ANSI colors for `AgentA` and `AgentB` messages and trace headers.
- *(Builder call)* Optional `/peers [off|verify|collab]` REPL command to inspect or toggle mode live during a session.

## 6. Left to the Builder
- Exact wording of `verify` and `collab` peer prompts for `vi`, `en`, and `auto` languages.
- Exact ANSI color pairing for `AgentA` vs `AgentB` in `colors.py`.
- Offline & online test cases in `tests/p7_peers.py` (2-round consensus, 3-round critique-and-revise, `max_rounds` cutoff, `peers=off` unchanged behavior).
