# Demo AI Agent — Tài liệu Kiến trúc & Hướng dẫn Sử dụng

**Demo AI Agent** là một AI Agent tối giản tự xây bằng Python thuần (không dùng framework như LangChain/LangGraph hay SDK của nhà cung cấp LLM), chỉ sử dụng `httpx`, `python-dotenv` và thư viện chuẩn Python (`sqlite3`, `ast`, `tomllib`).

Dự án xoay quanh bài toán **Trợ lý quản lý công việc (TODO)** nhằm minh họa trực quan cách từng thành phần cốt lõi của một AI Agent vận hành và phối hợp với nhau. Mọi thành phần đều được thiết kế dạng **plug-in** qua Dependency Injection — bạn có thể bật/tắt từng phần độc lập để quan sát trực tiếp tác động lên hành vi của Agent.

---

## Mục lục

1. [Bắt đầu nhanh (Quick Start)](#1-bắt-đầu-nhanh-quick-start)
2. [Kiến trúc tổng thể & Cấu trúc thư mục](#2-kiến-trúc-tổng-thể--cấu-trúc-thư-mục)
3. [Chi tiết các thành phần & Chức năng](#3-chi-tiết-các-thành-phần--chức-năng)
   - [3.1. Cấu hình, Runtime Session & Giao diện CLI/REPL](#31-cấu-hình-runtime-session--giao-diện-clirepl)
   - [3.2. Hệ thống Trace & Màu sắc (`observability/`)](#32-hệ-thống-trace--màu-sắc-observability)
   - [3.3. Lớp giao tiếp LLM (`llm/` & `core/types.py`)](#33-lớp-giao-tiếp-llm-llm--coretypespy)
   - [3.4. Hệ thống Tools & Chính sách ACI (`tools/`)](#34-hệ-thống-tools--chính-sách-aci-tools)
   - [3.5. Vòng lặp điều phối & Multi-Agent (`runtime/`)](#35-vòng-lặp-điều-phối--multi-agent-runtime)
   - [3.6. Thế giới bên ngoài & Sandbox (`world/`)](#36-thế-giới-bên-ngoài--sandbox-world)
   - [3.7. Bộ nhớ ngắn hạn & dài hạn (`memory/`)](#37-bộ-nhớ-ngắn-hạn--dài-hạn-memory)
4. [Hướng dẫn sử dụng & Thử nghiệm bật/tắt thành phần](#4-hướng-dẫn-sử-dụng--thử-nghiệm-bậttắt-thành-phần)
5. [Kiểm thử (Tests)](#5-kiểm-thử-tests)
6. [Trạng thái & Tài liệu liên quan](#6-trạng-thái--tài-liệu-liên-quan)

---

## 1. Bắt đầu nhanh (Quick Start)

### Yêu cầu
- Python `>= 3.12`
- [`uv`](https://docs.astral.sh/uv/) (hoặc môi trường ảo Python cài sẵn `httpx>=0.29.0`, `python-dotenv>=1.2.4`)
- Ít nhất một LLM backend: **Ollama** (chạy cục bộ), **Gemini API key**, hoặc **Anthropic API key**.

### Bước 1: Cài đặt & Cấu hình biến môi trường

```bash
cd demo-ai-agent
uv sync
cp .env.example .env
cp config.toml.example config.toml
```

Chỉnh sửa `.env` với provider và key tương ứng:

```dotenv
LLM_PROVIDER=ollama          # anthropic | gemini | ollama | groq | openrouter
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=claude-haiku-4-5
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
OLLAMA_MODEL=qwen2.5:7b
OLLAMA_URL=http://localhost:11434/v1
GROQ_API_KEY=
GROQ_MODEL=llama-3.3-70b-versatile
OPENROUTER_API_KEY=
OPENROUTER_MODEL=openai/gpt-4o-mini
TRACE=1
```

> Nếu dùng Ollama cục bộ, hãy đảm bảo server đang chạy và đã tải model hỗ trợ tool calling (ví dụ: `ollama pull qwen2.5:7b`).

### Bước 2: Chạy Agent

**Chế độ hội thoại tương tác (REPL)** — tự động đọc cấu hình từ `config.toml`:

```bash
uv run python -m agent_demo.main
```

**Chế độ hỏi một câu duy nhất (One-shot)**:

```bash
uv run python -m agent_demo.main "Liệt kê các việc đang quá hạn và dời sang thứ Hai tuần tới"
```

Khi khởi động, Agent sẽ in dòng tóm tắt trạng thái mọi thành phần đang bật/tắt:

```text
Components [config.toml]: LLM=gemini:gemini-2.5-flash | Tools=[todo,calc,time] | Loop=on(max_steps=8) | World=sqlite(todo.db) | MemShort=on(budget=4000tok)
```

---

## 2. Kiến trúc tổng thể & Cấu trúc thư mục

### Sơ đồ kiến trúc (Modular Architecture — Strict DAG)

```mermaid
flowchart TD
    User["Người dùng (CLI / REPL)"] --> CLI["cli/ (main.py, repl.py)"]
    Config["core/ (types.py, config.py)"] --> Session
    CLI --> Session["runtime/session.py (AgentSession)"]
    Session --> Agent["runtime/ (agent.py, peer_room.py, prompts.py)"]

    Agent <--> Memory["memory/ (short_term.py, long_term.py)"]
    Agent <--> LLM["llm/ (base, anthropic, gemini, openai_compat)"]
    Agent <--> Tools["tools/ (registry.py, policy.py, packs/*)"]

    Tools --> World["world/ (sqlite.py, todo.py, filesystem.py, bash.py)"]
    Memory --> World

    Session -.-> Obs["observability/ (trace.py, colors.py)"]
    Agent -.-> Obs
    LLM -.-> Obs
    Tools -.-> Obs
    World -.-> Obs
```

### Cấu trúc thư mục

```text
demo-ai-agent/
├── config.toml                  # Cấu hình mặc định của Agent (bật/tắt thành phần)
├── .env.example                 # Mẫu biến môi trường (provider, API keys, model)
├── pyproject.toml               # Khai báo project và dependencies (httpx, python-dotenv)
├── workspace/                   # Sandbox làm việc cho FileWorld và BashRunner
├── docs/
│   ├── PLAN.md                  # Kế hoạch thiết kế & lộ trình các phase
│   └── MANUAL_TESTCASES.md      # Kịch bản kiểm thử chạy tay
├── agent_demo/
│   ├── main.py                  # Entrypoint mỏng gọi cli.main (giữ `python -m agent_demo.main`)
│   ├── core/
│   │   ├── types.py             # Message, ToolCall, ToolSpec, LLMResponse, AgentResult, PeerTurn, RoomResult
│   │   └── config.py            # AgentConfig và bộ phân tích cấu hình (CLI > toml > env)
│   ├── observability/
│   │   ├── trace.py             # Hệ thống log trace "ai gọi ai, input/output"
│   │   └── colors.py            # Tô màu ANSI cho REPL và trace
│   ├── llm/
│   │   ├── base.py              # ABC LLMClient, factory make_client()
│   │   ├── anthropic.py         # Adapter REST cho Anthropic Claude
│   │   ├── gemini.py            # Adapter REST cho Google Gemini
│   │   └── openai_compat.py     # Adapter REST cho Ollama / LM Studio / OpenAI-compatible
│   ├── world/
│   │   ├── sqlite.py            # Helper kết nối SQLite (persistent / :memory:) dùng chung
│   │   ├── todo.py              # TodoWorld (SQLite todos + file export ./out/)
│   │   ├── filesystem.py        # FileWorld (sandbox list/read/search/edit/write)
│   │   └── bash.py              # BashRunner (subprocess + safety policy)
│   ├── memory/
│   │   ├── short_term.py        # ConversationMemory (short-term memory + turn-based trimming)
│   │   └── long_term.py         # LongMemory (SQLite bảng memories)
│   ├── tools/
│   │   ├── __init__.py          # build_registry() lắp ráp các tool packs
│   │   ├── registry.py          # ToolRegistry, JSON Schema generator & dispatch
│   │   ├── policy.py            # Chính sách phân cấp ACI (strict | descriptions_only | neutral)
│   │   └── packs/               # Các gói tool tách biệt: builtin, todo, memory, files, bash
│   ├── runtime/
│   │   ├── prompts.py           # System prompts, ngôn ngữ, reminders & memory hints
│   │   ├── agent.py             # Agent Loop (điều phối LLM, Tools, Memory)
│   │   ├── peer_room.py         # PeerRoom (multi-agent verify / collab)
│   │   └── session.py           # AgentSession: deep module quản lý vòng đời & cấu hình runtime
│   └── cli/
│       ├── repl.py              # REPL loop và bộ xử lý lệnh /help, /peers, /policy, /sql, ...
│       └── main.py              # Điểm vào CLI/REPL
└── tests/
    ├── p0_trace.py              # Kiểm thử Phase 0: Trace
    ├── p1_llm.py                # Kiểm thử Phase 1: LLM stateless & 3 adapters
    ├── p2_tools.py              # Kiểm thử Phase 2: ToolRegistry & parse tool_call
    ├── p3_loop.py               # Kiểm thử Phase 3: Agent loop, single-shot, loop detection
    ├── p4_world.py              # Kiểm thử Phase 4: TodoWorld SQLite, bảo mật path, FakeWorld
    ├── p5_memory.py             # Kiểm thử Phase 5: Short-term memory & trim theo trọn lượt
    ├── p6_longmem.py            # Kiểm thử Phase 6: Long-term memory (remember/recall)
    ├── p7_peers.py              # Kiểm thử Phase 7: PeerRoom & AgentSession
    └── p8_aci_bash.py           # Kiểm thử Phase 8: ACI FileWorld, BashRunner & tool_policy
```

---

## 3. Chi tiết các thành phần & Chức năng

> Xem chi tiết thiết kế kiến trúc modular, quy tắc phụ thuộc một chiều (DAG) và hướng dẫn mở rộng (thêm Tool Pack / LLM Adapter / World) tại [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### 3.1. Cấu hình, Runtime Session & Giao diện CLI/REPL

- **File:** `agent_demo/core/config.py`, `agent_demo/runtime/session.py`, `agent_demo/cli/repl.py`, `agent_demo/cli/main.py`, `agent_demo/main.py`, `config.toml`
- **Chức năng:**
  - Hợp nhất cấu hình theo thứ tự ưu tiên giảm dần:
    **Cờ CLI (`--flag`) > File `config.toml` > Biến môi trường (`.env`) > Giá trị mặc định**.
  - `AgentSession` (`runtime/session.py`) là **deep module** đóng gói toàn bộ vòng đời runtime: khởi tạo & tiêm các thành phần qua **Dependency Injection** (`None` = thành phần tắt), chia sẻ kết nối SQLite giữa `TodoWorld` và `LongMemory`, đổi cấu hình nóng (`/lang`, `/peers`, `/policy`), chạy `/sql`, và tự dọn tài nguyên khi thoát (`close()` / context manager).
  - Tầng `cli/` (`repl.py`, `main.py`) chỉ đảm nhận nhập/xuất terminal; `agent_demo/main.py` là entrypoint mỏng giữ nguyên lệnh `uv run python -m agent_demo.main`.
  - Hỗ trợ 2 chế độ chạy: truyền câu hỏi trực tiếp qua đối số dòng lệnh (one-shot) hoặc bỏ trống để vào REPL tương tác.
  - Lệnh đặc biệt trong REPL (chạy trực tiếp, không gọi LLM):
    - `/help`: Xem danh sách các lệnh REPL.
    - `/lang [vi|en|auto]`: Xem hoặc đổi ngôn ngữ trả lời.
    - `/peers [off|verify|collab]`: Xem hoặc bật/tắt chế độ 2 agent ngang hàng (`PeerRoom`).
    - `/policy [strict|descriptions_only|neutral]`: Xem hoặc đổi chính sách phân cấp ACI giữa `files` (Tier 1) và `bash` (Tier 2).
    - `/reset`: Xóa toàn bộ lịch sử hội thoại trong `ConversationMemory` (short-term memory).
    - `/todos [all|open|done|overdue]`: Xem nhanh danh sách công việc trong `TodoWorld` theo bộ lọc (mặc định `all`).
    - `/memories`: Xem danh sách ký ức dài hạn (`LongMemory`) đã lưu.
    - `/forget <id|all>`: Xóa 1 memory theo ID hoặc xóa toàn bộ bảng `memories`.
    - `/sql <câu lệnh SQL>`: Chạy trực tiếp câu lệnh SQL lên SQLite DB (`SELECT`/`INSERT`/`UPDATE`/`DELETE`/...).
    - `exit` hoặc `quit` (hoặc `Ctrl+C` / `Ctrl+D`): Thoát chương trình.

**Bảng tham số cấu hình:**

| Cờ CLI | Key trong `config.toml` | Biến môi trường | Mặc định | Ý nghĩa |
|---|---|---|---|---|
| `--config <path>` | *(không có)* | *(không có)* | `config.toml` | Chỉ định file cấu hình TOML khác |
| `--provider` | `provider` | `LLM_PROVIDER` | `ollama` | Chọn LLM backend: `anthropic`, `gemini`, `ollama`, `groq`, `openrouter` (hỗ trợ `provider:model`) |
| `--tools` | `tools` | `TOOLS` | `[]` (`["files","bash","todo","calc","time","memory"]` trong `config.toml`) | Danh sách nhóm tool được bật (`calc`, `time`, `todo`, `memory`, `files`, `bash`); `none` hoặc `[]` để tắt |
| `--tool-policy` | `tool_policy` | `TOOL_POLICY` | `strict` | Chính sách phân cấp ACI: `strict`, `descriptions_only`, `neutral` |
| `--workspace` | `workspace` | `WORKSPACE_DIR` | `workspace` | Thư mục sandbox cho `FileWorld` và `BashRunner` |
| `--loop` | `loop` | `LOOP` | `true` | `on`: chạy vòng lặp tới khi có câu trả lời; `off`: chỉ gọi LLM 1 lần (single-shot) |
| `--max-steps` | `max_steps` | `MAX_STEPS` | `8` | Số bước gọi LLM tối đa trong 1 lượt hỏi |
| `--world` | `world` | `WORLD` | `true` | `on`: dùng SQLite thật + `./out/` + `./workspace/`; `off`: dùng in-memory/temp |
| `--db` | `db` | `DB_PATH` | `todo.db` | Đường dẫn file cơ sở dữ liệu SQLite |
| `--memory-short` | `memory_short` | `MEMORY_SHORT` | `true` | `on`: giữ lịch sử giữa các lượt REPL; `off`: mỗi lượt độc lập |
| `--memory-budget` | `memory_budget` | `MEMORY_BUDGET` | `4000` | Ngưỡng token ước lượng tối đa trước khi cắt lịch sử cũ |
| `--memory-long` | `memory_long` | `MEMORY_LONG` | `false` (`true` trong `config.toml`) | `on`: nạp facts từ bảng `memories` + bật tool `remember`/`recall` |
| `--lang` | `lang` | `AGENT_LANG` | `vi` (`auto` trong `config.toml`) | Ngôn ngữ trả lời: `vi`, `en`, `auto` |
| `--peers` | `peers` | `PEERS` | `false` | `on`: bật chế độ 2 agent ngang hàng (`PeerRoom`); `off`: giữ 1 agent |
| `--peer-mode` | `peer_mode` | `PEER_MODE` | `verify` | `verify` (A trả lời, B kiểm chứng) hoặc `collab` (cả 2 cùng thảo luận) |
| `--max-rounds` | `max_rounds` | `MAX_ROUNDS` | `4` | Số lượt trao đổi tối đa giữa 2 agent trong 1 câu hỏi (`>= 2`) |
| `--peer-provider` | `peer_provider` | `PEER_PROVIDER` | *(rỗng)* | Provider (hoặc `provider:model`) riêng cho `AgentB`; để trống = dùng chung với `provider` |
| `--trace` | `trace` | `TRACE` | `true` | `on`: in log trace chi tiết từng bước gọi; `off`: ẩn trace |
| `--color` | `color` | `COLOR` | `auto` | Tô màu ANSI cho REPL & trace: `auto`, `on`, `off` |

---

### 3.2. Hệ thống Trace & Màu sắc (`observability/`)

- **File:** `agent_demo/observability/trace.py`, `agent_demo/observability/colors.py`, `agent_demo/observability/__init__.py`
- **Chức năng:** Là "kính hiển vi" xuyên suốt toàn bộ hệ thống, ghi lại chính xác **ai gọi ai, đầu vào, đầu ra và thời gian thực thi (ms)** ở mỗi bước kèm tô màu ANSI theo loại thành phần.
- **API chính:**
  - `trace.log(caller, callee, inp, out, ms=None)`: In một block trace có đánh số thứ tự bước (`[1]`, `[2]`, ...), tự động rút gọn chuỗi dài quá 300 ký tự.
  - `@trace.traced(caller, callee)`: Decorator tự động đo thời gian và log input/output (kể cả khi phát sinh ngoại lệ).
  - `trace.reset_step()`: Đặt lại bộ đếm bước về `0` ở đầu mỗi lượt `Agent.run()` / `PeerRoom.run()`.
  - `observability.configure(trace_enabled=..., color_mode=...)`: Bật/tắt trace và màu sắc tường minh (khi không cấu hình sẽ đọc env `TRACE` / `COLOR` / `NO_COLOR`).

**Ví dụ output trace:**

```text
[1] Agent ──▶ LLM[gemini:gemini-2.5-flash]  (842ms)
    │ in : {"system": "...", "messages": [["user", "Liệt kê việc quá hạn"]], "tools": ["add_todo", "list_todos", ...]}
    │ out: {"text": "", "tool_calls": [["list_todos", {"filter": "overdue"}]], "stop": "STOP", "usage": {"in": 412, "out": 18}}
[2] Tool.list_todos ──▶ World.SQLite(todo.db)  (1ms)
    │ in : {"filter": "overdue"}
    │ out: #1 [open] Gửi báo cáo sprint (due: 2026-12-17) [OVERDUE]
```

---

### 3.3. Lớp giao tiếp LLM (`llm/` & `core/types.py`)

- **File:** `agent_demo/core/types.py`, `agent_demo/llm/base.py`, `anthropic.py`, `gemini.py`, `openai_compat.py`
- **Nguyên lý cốt lõi:** LLM là một hàm **stateless** (`messages -> LLMResponse`). Các kiểu dữ liệu hợp đồng (`Message`, `ToolCall`, `ToolSpec`, `LLMResponse`) được đặt tại `core/types.py` (Layer 0) để các LLM adapter không phụ thuộc ngược vào `tools/`:
  - `Message(role, content)`: `role` là `"user"` hoặc `"assistant"`; `content` là `str` hoặc danh sách content blocks chuẩn gồm `text`, `tool_use` (của assistant) và `tool_result` (của user).
  - `LLMResponse(text, tool_calls, stop_reason, usage)`: Chuẩn hóa câu trả lời, danh sách `ToolCall` (`arguments` luôn là `dict`) và thống kê token (`in`/`out`).
  - `make_client(provider)`: Factory đọc `.env` (hỗ trợ cả cú pháp `provider:model`) và khởi tạo đúng adapter.

**So sánh 3 adapter (gọi trực tiếp REST API qua `httpx`):**

| Đặc điểm | `AnthropicClient` | `GeminiClient` | `OpenAICompatClient` (Ollama / Groq / OpenRouter) |
|---|---|---|---|
| **Endpoint** | `https://api.anthropic.com/v1/messages` | `.../v1beta/models/{model}:generateContent` | `{BASE_URL}/chat/completions` |
| **Model mặc định** | `claude-haiku-4-5` | `gemini-2.5-flash` | `qwen2.5:7b` / `llama-3.3-70b-versatile` / `openai/gpt-4o-mini` |
| **System prompt** | Field riêng `system` | Field riêng `systemInstruction` | Message đầu tiên có `role="system"` |
| **Role assistant** | `"assistant"` | `"model"` | `"assistant"` |
| **Tool call ID** | Provider trả về | Tự sinh `call_0`, `call_1`, ... (kết quả map theo tên tool) | Provider trả về hoặc tự sinh `call_i` |
| **Xử lý đặc thù** | Bắt buộc `max_tokens: 1024` | Bảo toàn `thoughtSignature` qua `meta` (cho Gemini 3) | Parse `arguments` từ JSON string về `dict` (fallback `{"_raw": ...}` nếu JSON lỗi) |

Mỗi adapter đều có thuộc tính `transport = None` cho phép inject `httpx.MockTransport` khi chạy test offline.

---

### 3.4. Hệ thống Tools & Chính sách ACI (`tools/`)

- **File:** `agent_demo/tools/registry.py`, `policy.py`, `__init__.py`, và `packs/{builtin,todo,memory,files,bash}.py`
- **Nguyên lý cốt lõi:** LLM **không trực tiếp thực thi code** — nó chỉ trả về *ý định* gọi tool (`ToolCall(id, name, arguments)`). `ToolRegistry` mới là bên thực thi hàm Python tương ứng.
- **Chức năng chính:**
  - `ToolRegistry.register(fn, tier=1, category=...)`: Tự động đọc **type hints** (`int`, `float`, `str`, `bool`, `Literal`), tham số bắt buộc/mặc định và **docstring** (phần `Args:`) để sinh `ToolSpec` theo JSON Schema.
  - `ToolRegistry.dispatch(call, caller)`: Gọi hàm thực tế. **Không bao giờ làm crash Agent**: nếu tool không tồn tại hoặc phát sinh ngoại lệ, trả về chuỗi `"ERROR: <ExceptionType>: <message>"` để LLM đọc và tự sửa ở bước sau.
  - `policy.build_policy_prompt(specs, lang)`: Sinh quy tắc phân cấp ACI 2 chiều giữa **Tier 1** (tool chuyên dụng) và **Tier 2** (`run_bash`) khi bật `tool_policy = "strict"`.
  - `build_registry(names, world=..., long_memory=..., file_world=..., bash_runner=..., tool_policy=...)`: Lắp ráp các gói tool trong `tools/packs/`; trả về `None` nếu danh sách rỗng hoặc `"none"`.

**Danh sách tất cả Tools hiện có (6 nhóm — 15 tool):**

| Nhóm (`tools`) | Tầng | Tên tool | Chức năng |
|---|---|---|---|
| `calc` | Tier 1 | `calculator` | Tính biểu thức số học (`+ - * / ** % //`) an toàn bằng `ast.parse` (không dùng `eval`). |
| `time` | Tier 1 | `get_current_time` | Trả về ngày giờ hiện tại của hệ thống theo định dạng ISO. |
| `todo` | Tier 1 | `add_todo`, `list_todos`, `update_todo`, `delete_todo`, `export_summary` | CRUD bảng `todos` trong SQLite và xuất file `.md` an toàn trong `./out/`. |
| `memory` | Tier 1 | `remember`, `recall` | Lưu (ghi đè theo `key`) và tra cứu ký ức dài hạn trong bảng `memories`. |
| `files` | Tier 1 | `list_files`, `read_file`, `search_files`, `edit_file`, `write_file` | Thao tác tệp có đánh số dòng, regex search và search-and-replace trong sandbox `workspace/`. |
| `bash` | Tier 2 | `run_bash` | Chạy lệnh bash/CLI trong sandbox `workspace/` với safety policy & timeout (ưu tiên cho chạy test/script, thống kê/đếm chính xác). |

---

### 3.5. Vòng lặp điều phối & Multi-Agent (`runtime/`)

- **File:** `agent_demo/runtime/agent.py`, `peer_room.py`, `prompts.py`, `session.py`
- **Chức năng:**
  - `Agent.run(user_input) -> AgentResult`: Điều phối chu trình **Suy luận → Hành động → Quan sát** với tối đa `max_steps` bước, tính `effective_system` cục bộ cho từng lượt (không mutate `self.system`), tự phát hiện lặp vô hạn (`loop_detected` khi lặp cùng `(tool, args)` với cùng kết quả `>= 3` lần liên tiếp).
  - `PeerRoom.run(user_input) -> RoomResult`: Điều phối 2 agent ngang hàng (`AgentA`, `AgentB`) luân phiên trao đổi theo chế độ `verify` hoặc `collab` tới khi đồng thuận (`[AGREE]`) hoặc chạm `max_rounds`.
  - `prompts.py`: Tập trung system prompts (`vi`/`en`/`auto`), lời nhắc ngôn ngữ và memory hints.

**Các giá trị `AgentResult.stop_reason`:**

| `stop_reason` | Ý nghĩa |
|---|---|
| `final` | LLM đã có đủ thông tin và trả về câu trả lời cuối cùng. |
| `single_shot` | `loop=False`: LLM đề xuất tool call nhưng Agent dừng lại, không thực thi. |
| `loop_detected` | Phát hiện LLM lặp lại cùng một lời gọi tool với cùng kết quả `>= 3` lần liên tiếp. |
| `max_steps` | Đã chạm giới hạn `max_steps` mà LLM chưa đưa ra câu trả lời cuối. |

---

### 3.6. Thế giới bên ngoài & Sandbox (`world/`)

- **File:** `agent_demo/world/sqlite.py`, `todo.py`, `filesystem.py`, `bash.py`
- **Chức năng:**
  - `sqlite.open_sqlite(db_path, persistent)`: Helper mở kết nối SQLite dùng chung (file thật hoặc `:memory:` khi `--world=off`).
  - `TodoWorld` (`world/todo.py`): Quản lý bảng `todos`, tự seed 4 việc mẫu nếu bảng trống, và xuất file `.md` an toàn trong `./out/` (chặn path traversal).
  - `FileWorld` (`world/filesystem.py`): Sandbox thư mục `workspace/` (chặn đường dẫn tuyệt đối và `..` thoát khỏi sandbox); khi `--world=off` dùng thư mục tạm tự xóa khi `close()`.
  - `BashRunner` (`world/bash.py`): Seam độc lập thực thi `subprocess` bash trong thư mục sandbox với `BLOCKED_BASH_PATTERNS` (chặn `rm -rf /`, `sudo`, `dd`, fork bomb, ...), timeout tối đa 30s và cắt output dài quá 4000 ký tự.

---

### 3.7. Bộ nhớ ngắn hạn & dài hạn (`memory/`)

- **File:** `agent_demo/memory/short_term.py`, `agent_demo/memory/long_term.py`
- **Chức năng:**
  - `ConversationMemory` (`short_term.py`): Duy trì lịch sử `messages` in-process giữa các lượt REPL; tự cắt bỏ theo **trọn lượt (turn-based trimming)** khi vượt `memory_budget` để không bao giờ cắt ngang cặp `tool_use`/`tool_result`.
  - `LongMemory` (`long_term.py`): Lưu sự thật/sở thích dài hạn trong bảng `memories` (SQLite), hỗ trợ ghi đè theo `key`, tra cứu `recall()` và nạp vào system prompt đầu mỗi lượt `run()`.

---

## 4. Hướng dẫn sử dụng & Thử nghiệm bật/tắt thành phần

Bạn có thể chỉnh trực tiếp `config.toml` hoặc ghi đè nhanh bằng cờ CLI để quan sát đóng góp của từng thành phần:

### Các cấu hình thường dùng

```bash
# 1. Agent đầy đủ (dùng cấu hình mặc định trong config.toml)
uv run python -m agent_demo.main

# 2. Chuyển nhanh sang provider khác mà không sửa .env hay config.toml
uv run python -m agent_demo.main --provider=gemini
uv run python -m agent_demo.main --provider=anthropic
uv run python -m agent_demo.main --provider=ollama

# 3. Chat thuần (tắt Tools, Loop, Memory) — giống gọi API LLM trực tiếp
uv run python -m agent_demo.main --tools=none --loop=off --memory-short=off --memory-long=off

# 4. Bật Tools nhưng TẮT Loop — thấy LLM đề xuất tool_call nhưng không thực thi
uv run python -m agent_demo.main --tools=calc,time --loop=off "Bây giờ mấy giờ?"

# 5. Chạy thử nghiệm không ghi xuống ổ đĩa (FakeWorld in-memory / temp workspace)
uv run python -m agent_demo.main --world=off

# 6. Quan sát cơ chế cắt bộ nhớ (trim) với ngân sách token nhỏ
uv run python -m agent_demo.main --memory-short=on --memory-budget=120

# 7. Đối chứng phân cấp công cụ ACI (files vs bash)
uv run python -m agent_demo.main --tools=files,bash --tool-policy=strict
uv run python -m agent_demo.main --tools=files,bash --tool-policy=neutral

# 8. Bật 2 agent ngang hàng (AgentA trả lời, AgentB kiểm chứng) với 2 provider khác nhau
uv run python -m agent_demo.main --peers=on --peer-mode=verify --provider=ollama --peer-provider=gemini
uv run python -m agent_demo.main --peers=on --peer-mode=collab --provider=gemini:gemini-2.5-flash --peer-provider=anthropic
```

### Tóm tắt hành vi khi tắt từng thành phần

| Thành phần bị tắt | Cờ CLI | Hành vi quan sát được |
|---|---|---|
| **Tools** | `--tools=none` | Không gửi định nghĩa tool cho LLM → Agent chỉ trả lời text thuần, không tính toán hay đọc/ghi DB được. |
| **Agent Loop** | `--loop=off` | Gọi LLM đúng 1 lần; nếu LLM trả `tool_call`, Agent chỉ in ra đề xuất kèm `[chưa thực thi: --loop=off]` rồi dừng (`single_shot`). |
| **World** | `--world=off` | Dùng SQLite `:memory:`, lưu file export trong RAM và workspace tạm; thoát chương trình là mất dữ liệu. |
| **Short-term Memory** | `--memory-short=off` | Trace in `[skipped] MemoryShort disabled`; mỗi câu hỏi trong REPL là một hội thoại mới. |
| **Long-term Memory** | `--memory-long=off` | Trace in `[skipped] MemoryLong disabled`; bỏ nhóm tool `memory` và không nạp bảng `memories`. |
| **Trace** | `--trace=off` | Ẩn toàn bộ block `[step] Caller ──▶ Callee`, chỉ hiển thị hội thoại người dùng và câu trả lời của Assistant. |

---

## 5. Kiểm thử (Tests)

Mỗi phase đều có một script kiểm thử độc lập trong thư mục `tests/`. Tất cả test từ Phase 1 đến Phase 8 đều hỗ trợ chế độ `--offline` (dùng `httpx.MockTransport` hoặc `ScriptedLLM`, **không cần API key hay kết nối mạng**).

Chạy từ thư mục `demo-ai-agent/`:

| Phase | Nội dung kiểm thử | Lệnh chạy Offline (không cần API) | Lệnh chạy Thật (với `LLM_PROVIDER`) |
|---|---|---|---|
| **P0** | Trace `log()` và decorator `@traced` | `uv run python -m tests.p0_trace` | *(như offline)* |
| **P1** | LLM stateless & 3 adapters (Anthropic, Gemini, Ollama) | `uv run python -m tests.p1_llm --offline` | `uv run python -m tests.p1_llm` |
| **P2** | `ToolRegistry`, JSON Schema, chặn `eval`, parse `tool_call` | `uv run python -m tests.p2_tools --offline` | `uv run python -m tests.p2_tools` |
| **P3** | Agent loop nhiều bước, `loop=off`, `max_steps`, `loop_detected` | `uv run python -m tests.p3_loop --offline` | `uv run python -m tests.p3_loop` |
| **P4** | SQLite CRUD, lỗi ID không tồn tại, chặn path traversal, `FakeWorld` | `uv run python -m tests.p4_world --offline` | `uv run python -m tests.p4_world` |
| **P5** | Short-term memory ON vs OFF, trim theo trọn lượt | `uv run python -m tests.p5_memory --offline` | `uv run python -m tests.p5_memory` |
| **P6** | Long-term memory: `remember`/`recall`, ghi đè theo key, bật/tắt | `uv run python -m tests.p6_longmem --offline` | `uv run python -m tests.p6_longmem` |
| **P7** | Peer-to-peer multi-agent (`PeerRoom`), `AgentSession`, `verify`/`collab`, chọn provider riêng | `uv run python -m tests.p7_peers --offline` | `uv run python -m tests.p7_peers` |
| **P8** | ACI `FileWorld`, `BashRunner` safety policy, `tool_policy` (`strict`/`descriptions_only`/`neutral`) | `uv run python -m tests.p8_aci_bash --offline` | `uv run python -m tests.p8_aci_bash --policy=strict` |

> **Kiểm thử chạy tay (Manual Test Cases):** Xem bảng 15 kịch bản bật/tắt thành phần kèm lệnh CLI, prompt mẫu và kết quả kỳ vọng tại [docs/MANUAL_TESTCASES.md](docs/MANUAL_TESTCASES.md).

---

## 6. Trạng thái & Tài liệu liên quan

Dự án đã hoàn thiện **Phase 0 → Phase 8** và tái cấu trúc sang **Modular Architecture**:

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Kiến trúc modular hiện tại, sơ đồ DAG, các quyết định thiết kế và hướng dẫn mở rộng.
- [docs/MANUAL_TESTCASES.md](docs/MANUAL_TESTCASES.md) — 15 kịch bản kiểm thử chạy tay (bao gồm đối chứng ACI `files` vs `bash`).
- [docs/PLAN.md](docs/PLAN.md) — Kế hoạch xây dựng ban đầu theo từng phase (lịch sử phát triển).
