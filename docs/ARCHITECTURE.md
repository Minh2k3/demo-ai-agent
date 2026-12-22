# Kiến trúc Modular — `demo-ai-agent`

Tài liệu này mô tả kiến trúc modular hiện tại của `demo-ai-agent`, ranh giới phụ thuộc giữa các package, các quyết định thiết kế chính và cách mở rộng hệ thống.

---

## 1. Bối cảnh & Mục tiêu

Dự án phát triển qua 8 phase (Trace → LLM → Tools → Loop → TodoWorld → Short-term Memory → Long-term Memory → PeerRoom → ACI Files/Bash). Khi mở rộng thêm chính sách ACI và sandbox thực thi, cấu trúc phẳng ban đầu gặp 4 vấn đề:

- **Phụ thuộc chéo**: `llm/*` phải import `ToolCall` từ `tools.py`, trong khi `tools.py` lại lazy-import vào `world/` và `memory.py`.
- **Trộn lẫn trách nhiệm**: `world/files.py` gộp chung sandbox filesystem, thực thi bash, safety regex và docstring của tool; `memory.py` gộp 2 cơ chế lưu trữ khác vòng đời.
- **Rò rỉ trạng thái ở CLI**: `main.py` trực tiếp giữ kết nối SQLite, monkey-patch `agent.file_world`, và rẽ nhánh `isinstance(agent, PeerRoom)` ở nhiều lệnh REPL.
- **Side-effect toàn cục**: `parse_args()` sửa `os.environ` ngầm; `Agent.run()` tạm mutate `self.system`.

Kiến trúc mới tổ chức `agent_demo/` thành các **deep module** theo **đồ thị phụ thuộc một chiều (Strict Acyclic DAG)**.

---

## 2. Sơ đồ phân tầng & Phụ thuộc (Strict DAG)

```mermaid
flowchart TD
    L4["Layer 4: cli/ (main.py, repl.py)"] --> L3["Layer 3: runtime/ (session.py, agent.py, peer_room.py, prompts.py)"]
    L3 --> L2["Layer 2: tools/ (registry.py, policy.py, packs/*)"]
    L3 --> L1_LLM["Layer 1: llm/ (base, anthropic, gemini, openai_compat)"]
    L3 --> L1_MEM["Layer 1: memory/ (short_term, long_term)"]
    L3 --> L1_W["Layer 1: world/ (sqlite, todo, filesystem, bash)"]

    L2 --> L1_W
    L2 --> L1_MEM
    L2 --> L0["Layer 0: core/ (types.py, config.py)"]
    L1_LLM --> L0
    L1_MEM --> L1_W
    L1_MEM --> L0
    L1_W --> L0
    L3 --> L0

    L4 -.-> Obs["Cross-cutting: observability/ (trace.py, colors.py)"]
    L3 -.-> Obs
    L2 -.-> Obs
    L1_LLM -.-> Obs
    L1_MEM -.-> Obs
    L1_W -.-> Obs
```

### Quy tắc phụ thuộc
1. **Layer 0 (`core/`)** không import bất kỳ package nào khác trong `agent_demo`.
2. **Layer 1 (`llm/`, `world/`, `memory/`)** không import `tools/`, `runtime/`, hay `cli/`.
3. **Layer 2 (`tools/`)** chỉ biết `core/`, `world/`, `memory/` — không biết `Agent` hay `PeerRoom`.
4. **Layer 3 (`runtime/`)** điều phối `llm/`, `tools/`, `memory/`, `world/` và đóng gói vòng đời trong `AgentSession`.
5. **Layer 4 (`cli/`)** chỉ làm I/O terminal và ủy quyền mọi thao tác trạng thái cho `AgentSession`.

---

## 3. Vai trò từng Package

| Package | File chính | Trách nhiệm |
|---|---|---|
| `core/` | `types.py`, `config.py` | Kiểu dữ liệu hợp đồng (`Message`, `ToolCall`, `ToolSpec`, `LLMResponse`, `AgentResult`, `PeerTurn`, `RoomResult`), chuẩn hóa enum (`lang`, `peer_mode`, `tool_policy`), và `AgentConfig` + `parse_args()`. |
| `observability/` | `trace.py`, `colors.py` | Ghi trace `[step] Caller ──▶ Callee`, decorator `@traced`, tô màu ANSI và `configure(trace_enabled, color_mode)`. |
| `llm/` | `base.py`, `anthropic.py`, `gemini.py`, `openai_compat.py` | Adapter REST thuần (`httpx`) cho 3 provider + factory `make_client("provider[:model]")`. |
| `world/` | `sqlite.py`, `todo.py`, `filesystem.py`, `bash.py` | Thế giới bên ngoài: helper SQLite, `TodoWorld`, sandbox tệp `FileWorld`, và `BashRunner` kèm safety policy (`BLOCKED_BASH_PATTERNS`). |
| `memory/` | `short_term.py`, `long_term.py` | `ConversationMemory` (buffer in-process cắt theo trọn lượt) và `LongMemory` (SQLite bảng `memories`). |
| `tools/` | `registry.py`, `policy.py`, `packs/*` | `ToolRegistry` (sinh JSON Schema + dispatch an toàn), `build_policy_prompt()` (ACI Tier 1 vs Tier 2), và 5 tool pack tách biệt (`builtin`, `todo`, `memory`, `files`, `bash`). |
| `runtime/` | `prompts.py`, `agent.py`, `peer_room.py`, `session.py` | System prompt tập trung, vòng lặp `Agent`, phòng thảo luận `PeerRoom`, và deep module `AgentSession`. |
| `cli/` | `repl.py`, `main.py` (+ `agent_demo/main.py`) | Giao diện REPL/CLI mỏng; `agent_demo/main.py` giữ nguyên entrypoint `uv run python -m agent_demo.main`. |

---

## 4. Các quyết định thiết kế chính

- **`core/types.py` là hợp đồng duy nhất**: Đặt `ToolCall` cùng chỗ với `Message`/`LLMResponse` cắt đứt hoàn toàn đường phụ thuộc ngược `llm -> tools`.
- **`BashRunner` tách khỏi `FileWorld`**: Thực thi subprocess và danh sách luật chặn (`BLOCKED_BASH_PATTERNS`) nằm tại `world/bash.py` để có thể thay thế hoặc mở rộng thành lớp policy/guardrail (OWASP Agentic Top 10) mà không chạm vào logic đọc/ghi tệp.
- **`AgentSession` là Composition Root duy nhất**: Sở hữu kết nối SQLite dùng chung (cho cả `TodoWorld`, `LongMemory` và `/sql` ngay cả khi `--world=off`), quản lý `close()` / context manager và các lệnh đổi cấu hình nóng (`set_lang`, `set_peers`, `set_policy`).
- **Không mutate `Agent.system` trong `run()`**: `Agent._effective_system()` tính system prompt hiệu lực cho từng lượt và truyền cục bộ xuống `_run()`, giúp `Agent` an toàn khi tái sử dụng.

---

## 5. Hướng dẫn mở rộng

### Thêm một Tool Pack mới
1. Nếu tool cần trạng thái bên ngoài mới, tạo adapter trong `agent_demo/world/<domain>.py`.
2. Tạo file đăng ký tool tại `agent_demo/tools/packs/<name>.py` với hàm `register_<name>_tools(registry, ...)`.
3. Export trong `agent_demo/tools/packs/__init__.py` và nối thêm nhánh trong `build_registry()` (`agent_demo/tools/__init__.py`).

### Thêm một LLM Adapter mới
1. Tạo `agent_demo/llm/<provider>.py` kế thừa `LLMClient`, chỉ import `Message`, `LLMResponse`, `ToolCall` từ `..core.types`.
2. Đăng ký nhánh khởi tạo trong `make_client()` (`agent_demo/llm/base.py`).
3. Thêm test offline với `httpx.MockTransport` trong `tests/p1_llm.py` và `tests/p2_tools.py`.
