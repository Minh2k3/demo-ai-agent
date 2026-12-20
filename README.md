# Demo AI Agent — Tài liệu Kiến trúc & Hướng dẫn Sử dụng

**Demo AI Agent** là một AI Agent tối giản tự xây bằng Python thuần (không dùng framework như LangChain/LangGraph hay SDK của nhà cung cấp LLM), chỉ sử dụng `httpx`, `python-dotenv` và thư viện chuẩn Python (`sqlite3`, `ast`, `tomllib`).

Dự án xoay quanh bài toán **Trợ lý quản lý công việc (TODO)** nhằm minh họa trực quan cách từng thành phần cốt lõi của một AI Agent vận hành và phối hợp với nhau. Mọi thành phần đều được thiết kế dạng **plug-in** qua Dependency Injection — bạn có thể bật/tắt từng phần độc lập để quan sát trực tiếp tác động lên hành vi của Agent.

---

## Mục lục

1. [Bắt đầu nhanh (Quick Start)](#1-bắt-đầu-nhanh-quick-start)
2. [Kiến trúc tổng thể & Cấu trúc thư mục](#2-kiến-trúc-tổng-thể--cấu-trúc-thư-mục)
3. [Chi tiết các thành phần & Chức năng](#3-chi-tiết-các-thành-phần--chức-năng)
   - [3.1. Cấu hình & Giao diện CLI/REPL](#31-cấu-hình--giao-diện-clirepl)
   - [3.2. Hệ thống Trace quan sát](#32-hệ-thống-trace-quan-sát)
   - [3.3. Lớp giao tiếp LLM (Adapters)](#33-lớp-giao-tiếp-llm-adapters)
   - [3.4. Hệ thống Tools (Function Calling)](#34-hệ-thống-tools-function-calling)
   - [3.5. Vòng lặp điều phối (Agent Loop)](#35-vòng-lặp-điều-phối-agent-loop)
   - [3.6. Thế giới bên ngoài (World — SQLite & File)](#36-thế-giới-bên-ngoài-world--sqlite--file)
   - [3.7. Bộ nhớ ngắn hạn (Short-term Memory)](#37-bộ-nhớ-ngắn-hạn-short-term-memory)
4. [Hướng dẫn sử dụng & Thử nghiệm bật/tắt thành phần](#4-hướng-dẫn-sử-dụng--thử-nghiệm-bậttắt-thành-phần)
5. [Kiểm thử (Tests)](#5-kiểm-thử-tests)
6. [Lộ trình phát triển (Roadmap)](#6-lộ-trình-phát-triển-roadmap)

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
```

Chỉnh sửa `.env` với provider và key tương ứng:

```dotenv
LLM_PROVIDER=ollama          # anthropic | gemini | ollama
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=claude-haiku-4-5
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
OLLAMA_MODEL=qwen2.5:7b
OLLAMA_URL=http://localhost:11434/v1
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

### Sơ đồ kiến trúc

```mermaid
flowchart TD
    User["Người dùng (CLI / REPL)"] --> Main["main.py + config.py"]
    Config["config.toml / .env / CLI flags"] --> Main
    Main --> Agent["Agent (agent.py)"]

    Agent <--> Memory["ConversationMemory (memory.py)"]
    Agent <--> LLM["LLMClient (llm/base.py)"]
    Agent <--> Registry["ToolRegistry (tools.py)"]

    LLM --> Anthropic["AnthropicClient (/v1/messages)"]
    LLM --> Gemini["GeminiClient (generateContent)"]
    LLM --> Ollama["OpenAICompatClient (/v1/chat/completions)"]

    Registry --> PureTools["Tools thuần: calculator, get_current_time"]
    Registry --> TodoTools["Tools TODO: add/list/update/delete/export"]
    TodoTools --> World["TodoWorld (world/db.py)"]
    World --> SQLite[("SQLite todo.db / :memory:")]
    World --> OutDir["Thư mục ./out/*.md"]

    Agent -.-> Trace["agent_trace.py"]
    LLM -.-> Trace
    Registry -.-> Trace
    World -.-> Trace
    Memory -.-> Trace
```

### Cấu trúc thư mục

```text
demo-ai-agent/
├── config.toml                  # Cấu hình mặc định của Agent (bật/tắt thành phần)
├── .env.example                 # Mẫu biến môi trường (provider, API keys, model)
├── pyproject.toml               # Khai báo project và dependencies (httpx, python-dotenv)
├── docs/
│   └── PLAN.md                  # Kế hoạch thiết kế & lộ trình 7 phase
├── agent_demo/
│   ├── main.py                  # Điểm vào CLI/REPL, lắp ráp các thành phần (build_agent)
│   ├── config.py                # AgentConfig và bộ phân tích cấu hình
│   ├── agent.py                 # Agent Loop (điều phối LLM, Tools, Memory)
│   ├── agent_trace.py           # Hệ thống log trace "ai gọi ai, input/output"
│   ├── tools.py                 # ToolRegistry, JSON Schema generator, dispatch & built-in tools
│   ├── memory.py                # ConversationMemory (short-term memory + turn-based trimming)
│   ├── llm/
│   │   ├── base.py              # Message, LLMResponse, ABC LLMClient, factory make_client()
│   │   ├── anthropic.py         # Adapter REST cho Anthropic Claude
│   │   ├── gemini.py            # Adapter REST cho Google Gemini
│   │   └── openai_compat.py     # Adapter REST cho Ollama / LM Studio / OpenAI-compatible
│   └── world/
│       └── db.py                # TodoWorld (SQLite + file export ./out/) và 5 tool TODO
└── tests/
    ├── p0_trace.py              # Kiểm thử Phase 0: Trace
    ├── p1_llm.py                # Kiểm thử Phase 1: LLM stateless & 3 adapters
    ├── p2_tools.py              # Kiểm thử Phase 2: ToolRegistry & parse tool_call
    ├── p3_loop.py               # Kiểm thử Phase 3: Agent loop, single-shot, loop detection
    ├── p4_world.py              # Kiểm thử Phase 4: TodoWorld SQLite, bảo mật path, FakeWorld
    └── p5_memory.py             # Kiểm thử Phase 5: Short-term memory & trim theo trọn lượt
```

---

## 3. Chi tiết các thành phần & Chức năng

### 3.1. Cấu hình & Giao diện CLI/REPL

- **File:** `agent_demo/config.py`, `agent_demo/main.py`, `config.toml`
- **Chức năng:**
  - Hợp nhất cấu hình theo thứ tự ưu tiên giảm dần:
    **Cờ CLI (`--flag`) > File `config.toml` > Biến môi trường (`.env`) > Giá trị mặc định**.
  - Khởi tạo các thành phần và tiêm vào `Agent` qua **Dependency Injection** (`build_agent(cfg)`). Khi một thành phần bị tắt, giá trị truyền vào là `None` (hoặc `False`) — không có nhánh logic ngầm.
  - Hỗ trợ 2 chế độ chạy: truyền câu hỏi trực tiếp qua đối số dòng lệnh (one-shot) hoặc bỏ trống để vào REPL tương tác.
  - Lệnh đặc biệt trong REPL (chạy trực tiếp, không gọi LLM):
    - `/help`: Xem danh sách các lệnh REPL.
    - `/lang [vi|en|auto]`: Xem hoặc đổi ngôn ngữ trả lời.
    - `/peers [off|verify|collab]`: Xem hoặc bật/tắt chế độ 2 agent ngang hàng (`PeerRoom`).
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
| `--provider` | `provider` | `LLM_PROVIDER` | `ollama` | Chọn LLM backend: `anthropic`, `gemini`, `ollama` |
| `--tools` | `tools` | `TOOLS` | `[]` (`["todo","calc","time"]` trong `config.toml`) | Danh sách nhóm tool được bật (`calc`, `time`, `todo`); `none` hoặc `[]` để tắt |
| `--loop` | `loop` | `LOOP` | `true` | `on`: chạy vòng lặp tới khi có câu trả lời; `off`: chỉ gọi LLM 1 lần (single-shot) |
| `--max-steps` | `max_steps` | `MAX_STEPS` | `8` | Số bước gọi LLM tối đa trong 1 lượt hỏi |
| `--world` | `world` | `WORLD` | `true` | `on`: dùng SQLite thật + ghi file `./out/`; `off`: dùng `FakeWorld` in-memory |
| `--db` | `db` | `DB_PATH` | `todo.db` | Đường dẫn file cơ sở dữ liệu SQLite |
| `--memory-short` | `memory_short` | `MEMORY_SHORT` | `true` | `on`: giữ lịch sử giữa các lượt REPL; `off`: mỗi lượt độc lập |
| `--memory-budget` | `memory_budget` | `MEMORY_BUDGET` | `4000` | Ngưỡng token ước lượng tối đa trước khi cắt lịch sử cũ |
| `--peers` | `peers` | `PEERS` | `false` | `on`: bật chế độ 2 agent ngang hàng (`PeerRoom`); `off`: giữ 1 agent |
| `--peer-mode` | `peer_mode` | `PEER_MODE` | `verify` | `verify` (A trả lời, B kiểm chứng) hoặc `collab` (cả 2 cùng thảo luận) |
| `--max-rounds` | `max_rounds` | `MAX_ROUNDS` | `4` | Số lượt trao đổi tối đa giữa 2 agent trong 1 câu hỏi (`>= 2`) |
| `--peer-provider` | `peer_provider` | `PEER_PROVIDER` | *(rỗng)* | Provider (hoặc `provider:model`) riêng cho `AgentB`; để trống = dùng chung với `provider` |
| `--trace` | `trace` | `TRACE` | `true` | `on`: in log trace chi tiết từng bước gọi; `off`: ẩn trace |

---

### 3.2. Hệ thống Trace quan sát

- **File:** `agent_demo/agent_trace.py`
- **Chức năng:** Là "kính hiển vi" xuyên suốt toàn bộ hệ thống, ghi lại chính xác **ai gọi ai, đầu vào, đầu ra và thời gian thực thi (ms)** ở mỗi bước.
- **API chính:**
  - `log(caller, callee, inp, out, ms=None)`: In một block trace có đánh số thứ tự bước (`[1]`, `[2]`, ...), tự động rút gọn chuỗi dài quá 300 ký tự.
  - `@traced(caller, callee)`: Decorator tự động đo thời gian và log input/output (kể cả khi phát sinh ngoại lệ).
  - `reset_step()`: Đặt lại bộ đếm bước về `0` ở đầu mỗi lượt `Agent.run()`.
  - `enabled()`: Đọc biến môi trường `TRACE` (`"0"` = tắt, còn lại = bật).

**Ví dụ output trace:**

```text
[1] Agent ──▶ LLM[gemini:gemini-2.5-flash]  (842ms)
     in : {"system": "...", "messages": [["user", "Liệt kê việc quá hạn"]], "tools": ["add_todo", "list_todos", ...]}
     out: {"text": "", "tool_calls": [["list_todos", {"filter": "overdue"}]], "stop": "STOP", "usage": {"in": 412, "out": 18}}
[2] Tool.list_todos ──▶ World.SQLite(todo.db)  (1ms)
     in : {"filter": "overdue"}
     out: #1 [open] Gửi báo cáo sprint (due: 2026-12-17) [OVERDUE]
```

> Lưu ý: File được đặt tên là `agent_trace.py` (thay vì `trace.py`) để tránh xung đột với module chuẩn `trace` của Python.

---

### 3.3. Lớp giao tiếp LLM (Adapters)

- **File:** `agent_demo/llm/base.py`, `anthropic.py`, `gemini.py`, `openai_compat.py`
- **Nguyên lý cốt lõi:** LLM là một hàm **stateless** (`messages -> LLMResponse`). Lớp này chuẩn hóa giao tiếp qua 2 kiểu dữ liệu nội bộ để phần còn lại của Agent không phụ thuộc vào bất kỳ provider nào:
  - `Message(role, content)`: `role` là `"user"` hoặc `"assistant"`; `content` là `str` hoặc danh sách content blocks chuẩn gồm `text`, `tool_use` (của assistant) và `tool_result` (của user).
  - `LLMResponse(text, tool_calls, stop_reason, usage)`: Chuẩn hóa câu trả lời, danh sách `ToolCall` (`arguments` luôn là `dict`) và thống kê token (`in`/`out`).
  - `make_client(provider)`: Factory đọc `.env` và khởi tạo đúng adapter.

**So sánh 3 adapter (gọi trực tiếp REST API qua `httpx`):**

| Đặc điểm | `AnthropicClient` | `GeminiClient` | `OpenAICompatClient` (Ollama) |
|---|---|---|---|
| **Endpoint** | `https://api.anthropic.com/v1/messages` | `.../v1beta/models/{model}:generateContent` | `{OLLAMA_URL}/chat/completions` |
| **Model mặc định** | `claude-haiku-4-5` | `gemini-2.5-flash` | `qwen2.5:7b` |
| **System prompt** | Field riêng `system` | Field riêng `systemInstruction` | Message đầu tiên có `role="system"` |
| **Role assistant** | `"assistant"` | `"model"` | `"assistant"` |
| **Tool call ID** | Provider trả về | Tự sinh `call_0`, `call_1`, ... (kết quả map theo tên tool) | Provider trả về hoặc tự sinh `call_i` |
| **Xử lý đặc thù** | Bắt buộc `max_tokens: 1024` | Bảo toàn `thoughtSignature` qua `meta` (cho Gemini 3) | Parse `arguments` từ JSON string về `dict` (fallback `{"_raw": ...}` nếu JSON lỗi) |

Mỗi adapter đều có thuộc tính `transport = None` cho phép inject `httpx.MockTransport` khi chạy test offline.

---

### 3.4. Hệ thống Tools (Function Calling)

- **File:** `agent_demo/tools.py`
- **Nguyên lý cốt lõi:** LLM **không trực tiếp thực thi code** — nó chỉ trả về *ý định* gọi tool (`ToolCall(id, name, arguments)`). `ToolRegistry` mới là bên thực thi hàm Python tương ứng.
- **Chức năng chính của `ToolRegistry`:**
  - `register(fn)`: Tự động đọc **type hints** (`int`, `float`, `str`, `bool`), tham số bắt buộc/mặc định và **docstring** (phần `Args:`) để sinh `ToolSpec` theo JSON Schema.
  - `dispatch(call, caller)`: Gọi hàm thực tế. **Không bao giờ làm crash Agent**: nếu tool không tồn tại hoặc phát sinh ngoại lệ, trả về chuỗi `"ERROR: <ExceptionType>: <message>"` để LLM đọc và tự sửa ở bước sau.
  - `build_registry(names, world)`: Trả về `None` nếu danh sách rỗng hoặc `"none"` (khi đó Agent không gửi `tools=` lên LLM).

**Danh sách tất cả Tools hiện có (3 nhóm — 7 tool):**

| Nhóm (`tools`) | Tên tool | Tham số | Chức năng |
|---|---|---|---|
| `calc` | `calculator` | `expression: str` | Tính biểu thức số học (`+ - * / ** % //`) an toàn bằng `ast.parse` (không dùng `eval`, chặn thực thi mã tùy ý). |
| `time` | `get_current_time` | *(không có)* | Trả về ngày giờ hiện tại của hệ thống theo định dạng ISO (`YYYY-MM-DDTHH:MM:SS`). |
| `todo` | `add_todo` | `title: str`, `due: str = ""` | Thêm công việc mới vào bảng `todos` với trạng thái `open`. |
| `todo` | `list_todos` | `filter: str = "all"` | Liệt kê tối đa 20 công việc theo bộ lọc: `all`, `open`, `done`, `overdue` (tự gắn nhãn `[OVERDUE]`). |
| `todo` | `update_todo` | `todo_id: int`, `title`, `due`, `status` | Cập nhật tiêu đề, hạn chót (`YYYY-MM-DD`) hoặc trạng thái (`open`/`done`) theo ID. Báo lỗi rõ nếu ID không tồn tại hoặc status không hợp lệ. |
| `todo` | `delete_todo` | `todo_id: int` | Xóa công việc theo ID. Báo lỗi nếu ID không tồn tại. |
| `todo` | `export_summary` | `filename: str`, `content: str` | Ghi nội dung Markdown ra file `.md` trong thư mục `./out/` (chặn path traversal như `../` hoặc `/`). |

---

### 3.5. Vòng lặp điều phối (Agent Loop)

- **File:** `agent_demo/agent.py`
- **Chức năng:** Điều phối chu trình **Suy luận → Hành động → Quan sát** trong `Agent.run(user_input) -> AgentResult`:
  1. Nạp lịch sử từ `ConversationMemory` (nếu bật; nếu tắt sẽ log `[skipped] MemoryShort disabled`).
  2. Xây dựng system prompt mặc định (`default_system()`) kèm **thứ và ngày hiện tại** để LLM tính toán ngày tháng chính xác (ví dụ: "thứ Hai tuần tới").
  3. Lặp tối đa `max_steps` bước:
     - Gọi `llm.chat(messages, system, tools)`.
     - Nếu LLM không yêu cầu tool → trả về câu trả lời cuối (`stop_reason="final"`).
     - Nếu `loop=False` → không chạy tool, chỉ in ra đề xuất của LLM và dừng (`stop_reason="single_shot"`).
     - Nếu `loop=True` → ghi `tool_use` vào `messages` (role `assistant`), chạy lần lượt từng tool qua `tools.dispatch()`, rồi ghi `tool_result` vào `messages` (role `user`) và tiếp tục vòng lặp.
  4. **Cơ chế chống lặp vô hạn (Loop Detection):** Theo dõi bộ `(tool_name, arguments)` cùng kết quả trả về. Nếu LLM gọi lặp lại cùng một tool với cùng tham số và nhận cùng kết quả **3 lần liên tiếp**, vòng lặp tự động dừng.
  5. Lưu các tin nhắn mới phát sinh vào `ConversationMemory` (nếu bật).

**Các giá trị `AgentResult.stop_reason`:**

| `stop_reason` | Ý nghĩa |
|---|---|
| `final` | LLM đã có đủ thông tin và trả về câu trả lời cuối cùng. |
| `single_shot` | `loop=False`: LLM đề xuất tool call nhưng Agent dừng lại, không thực thi. |
| `loop_detected` | Phát hiện LLM lặp lại cùng một lời gọi tool với cùng kết quả `>= 3` lần liên tiếp. |
| `max_steps` | Đã chạm giới hạn `max_steps` mà LLM chưa đưa ra câu trả lời cuối. |

---

### 3.6. Thế giới bên ngoài (World — SQLite & File)

- **File:** `agent_demo/world/db.py`
- **Chức năng:** Lớp `TodoWorld` là cầu nối giữa các tool nhóm `todo` với trạng thái bền vững bên ngoài:
  - **Cơ sở dữ liệu SQLite:** Bảng `todos(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, due TEXT, status TEXT)`.
  - **Dữ liệu mẫu tự động (`seed_if_empty()`):** Nếu bảng trống lúc khởi động, tự động tạo 4 công việc mẫu (2 việc đang quá hạn, 1 việc sắp tới hạn, 1 việc đã hoàn thành) để thử nghiệm ngay.
  - **Xuất file an toàn (`export_summary`):** Chỉ cho phép ghi tên file đơn giản (tự thêm đuôi `.md` nếu thiếu) vào trong thư mục `./out/`. Mọi đường dẫn chứa `/`, `\` hoặc `..` đều bị từ chối.
  - **Chế độ `FakeWorld` (`--world=off` / `world = false`):** Chuyển SQLite sang `:memory:` và lưu file export vào dict `fake_files` trong RAM — không tạo hay ghi bất kỳ file nào lên ổ đĩa.

---

### 3.7. Bộ nhớ ngắn hạn (Short-term Memory)

- **File:** `agent_demo/memory.py`
- **Chức năng:** Lớp `ConversationMemory` duy trì danh sách `messages` xuyên suốt các lượt hỏi trong phiên REPL để Agent hiểu ngữ cảnh (ví dụ: lượt 1 *"Thêm việc mua sữa"*, lượt 2 *"Xóa việc đó đi"*).
- **Quản lý giới hạn Context Window:**
  - Ước lượng token theo công thức thô: `len(raw) // 4 + 4` cho mỗi message.
  - `trim()`: Khi tổng token vượt `max_tokens` (`memory_budget`), tự động cắt bỏ các lượt cũ nhất nhưng **luôn giữ lại ít nhất 1 lượt gần nhất**.
  - **Cắt theo trọn lượt (Turn-based Trimming):** Xác định mốc đầu lượt bằng `_is_turn_start()` (message `user` có `content` là `str`, không phải `tool_result`). Nhờ đó, bộ nhớ **không bao giờ cắt ngang giữa cặp `tool_use` và `tool_result`** (lỗi thường khiến API LLM trả về HTTP 400).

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
uv run python -m agent_demo.main --tools=none --loop=off --memory-short=off

# 4. Bật Tools nhưng TẮT Loop — thấy LLM đề xuất tool_call nhưng không thực thi
uv run python -m agent_demo.main --tools=calc,time --loop=off "Bây giờ mấy giờ?"

# 5. Chạy thử nghiệm không ghi xuống ổ đĩa (FakeWorld in-memory)
uv run python -m agent_demo.main --tools=todo --world=off

# 6. Quan sát cơ chế cắt bộ nhớ (trim) với ngân sách token nhỏ
uv run python -m agent_demo.main --memory-short=on --memory-budget=120

# 7. Chạy gọn không in log trace
uv run python -m agent_demo.main --trace=off "Liệt kê tất cả công việc"

# 8. Bật 2 agent ngang hàng (AgentA trả lời, AgentB kiểm chứng) với 2 provider khác nhau
uv run python -m agent_demo.main --peers=on --peer-mode=verify --provider=ollama --peer-provider=gemini
uv run python -m agent_demo.main --peers=on --peer-mode=collab --provider=gemini:gemini-2.5-flash --peer-provider=anthropic
```

### Tóm tắt hành vi khi tắt từng thành phần

| Thành phần bị tắt | Cờ CLI | Hành vi quan sát được |
|---|---|---|
| **Tools** | `--tools=none` | Không gửi định nghĩa tool cho LLM → Agent chỉ trả lời text thuần, không tính toán hay đọc/ghi DB được. |
| **Agent Loop** | `--loop=off` | Gọi LLM đúng 1 lần; nếu LLM trả `tool_call`, Agent chỉ in ra đề xuất kèm `[chưa thực thi: --loop=off]` rồi dừng (`single_shot`). |
| **World** | `--world=off` | Các tool `todo` vẫn chạy nhưng dùng SQLite `:memory:` và lưu file export trong RAM; thoát chương trình là mất dữ liệu. |
| **Short-term Memory** | `--memory-short=off` | Trace in `[skipped] MemoryShort disabled`; mỗi câu hỏi trong REPL là một hội thoại mới, Agent không hiểu đại từ tham chiếu lượt trước (*"việc đó"*, *"cái vừa rồi"*). |
| **Trace** | `--trace=off` | Ẩn toàn bộ block `[step] Caller ──▶ Callee`, chỉ hiển thị hội thoại người dùng và câu trả lời của Assistant. |

---

## 5. Kiểm thử (Tests)

Mỗi phase đều có một script kiểm thử độc lập trong thư mục `tests/`. Tất cả test từ Phase 1 đến Phase 5 đều hỗ trợ chế độ `--offline` (dùng `httpx.MockTransport` hoặc `ScriptedLLM`, **không cần API key hay kết nối mạng**).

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
| **P7** | Peer-to-peer multi-agent (`PeerRoom`), `verify`/`collab`, đồng thuận, chọn provider riêng | `uv run python -m tests.p7_peers --offline` | `uv run python -m tests.p7_peers` |

> **Kiểm thử chạy tay (Manual Test Cases):** Xem bảng 10 kịch bản bật/tắt thành phần kèm lệnh CLI, prompt mẫu và kết quả kỳ vọng tại [docs/MANUAL_TESTCASES.md](docs/MANUAL_TESTCASES.md).

---

## 6. Lộ trình phát triển (Roadmap)

Hiện tại dự án đã hoàn thiện **Phase 0 → Phase 5**. Các phần tiếp theo được mô tả chi tiết trong [docs/PLAN.md](docs/PLAN.md):

- **Phase 6 — Long-term Memory (`--memory-long`):** Lưu trữ sự thật/sở thích dài hạn vào bảng `memories` trong SQLite, bổ sung tool `remember` / `recall` và tự động nạp vào system prompt giữa các phiên chạy khác nhau.
- **Phase 7 — Ma trận kiểm chứng bật/tắt (`tests/p7_matrix.py`):** Tự động chạy cùng một kịch bản qua các tổ hợp cờ bật/tắt để đối chiếu kết quả.
