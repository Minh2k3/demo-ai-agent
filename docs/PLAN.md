# Kế hoạch: Demo AI Agent tự xây (1 ngày, không framework)

> **Lưu ý lịch sử:** Đây là bản kế hoạch xây dựng ban đầu theo từng phase (cấu trúc phẳng). Sau khi hoàn thiện Phase 0–8, codebase đã được tái cấu trúc sang **Modular Architecture** — xem tài liệu kiến trúc hiện hành tại [ARCHITECTURE.md](ARCHITECTURE.md).

## Mục tiêu & quyết định đã chốt
- **Use case:** Trợ lý quản lý TODO (vd: *"dời mọi việc quá hạn sang thứ Hai rồi tóm tắt cho tôi"* → cần list → update × N → summarize = vòng lặp nhiều bước).
- **LLM:** Claude + Gemini (API key) + Ollama (OpenAI-compatible, model có tool calling như `qwen2.5:7b` / `llama3.1`).
- **Giao diện / World:** CLI thuần + SQLite file (+ 1 file export `.md`).
- **Non-goals:** async, streaming, auth, retry phức tạp, vector DB, UI.
- **Dependency:** chỉ `httpx` (gọi REST trực tiếp, không dùng SDK/framework) + stdlib `sqlite3`. Gọi REST giúp bạn thấy rõ payload tool calling của từng provider.

## Cấu trúc thư mục
```
agent_demo/
  trace.py        # log "ai gọi ai, input/output" (hạ tầng dùng xuyên suốt)
  llm/base.py     # LLMClient.chat(messages, tools) -> LLMResponse (format chuẩn hoá)
  llm/anthropic.py, gemini.py, openai_compat.py   # adapter cho Claude, Gemini, Ollama
  tools.py        # registry + JSON schema + dispatch
  agent.py        # agent loop
  world/db.py     # SQLite: todos
  memory.py       # short-term + long-term
  main.py         # CLI REPL
  tests/          # test mỗi phase (script nhỏ, chạy được bằng python -m)
```

## Trace – xương sống để "thấy rõ ai gọi ai"
Mỗi lần gọi thành phần, in 1 block dạng:
```
[step 2] Agent ──▶ Tool.update_todo   caller=AgentLoop
   in : {"id": 3, "due": "2026-12-21"}
   out: {"ok": true}                  (4ms)
```
`trace.log(caller, callee, input, output, ms)` – dùng decorator `@traced`. Bật/tắt bằng `TRACE=1`.

## Nguyên tắc: mỗi thành phần là "plug-in" bật/tắt được
Bản cuối cho phép ghép/tháo từng thành phần qua flag, để thấy rõ mỗi thành phần đóng góp gì:

| Flag (CLI / env) | Bật | Tắt → hành vi quan sát được |
|---|---|---|
| `--tools=none\|calc,time,todo,...` | Đăng ký tool tương ứng vào registry | Không gửi `tools=` cho LLM → chỉ chat thuần |
| `--loop=on\|off` | Vòng lặp tới `max_steps` | Single-shot: gọi LLM 1 lần; nếu có tool_call chỉ **in ra, không chạy** |
| `--memory-short=on\|off` | Giữ `messages` giữa các lượt REPL | Mỗi lượt là hội thoại mới → **không nhớ lịch sử** |
| `--memory-long=on\|off` | Nạp facts vào prompt + đăng ký tool `remember/recall` | Không đọc/ghi `memories` → phiên sau quên sạch |
| `--world=on\|off` | Tool todo/file dùng SQLite thật | Dùng `FakeWorld` in-memory (hoặc không có tool world) |
| `--max-steps=N`, `--provider=...` | | |

**Cách thiết kế (áp dụng từ Phase 2 trở đi):**
- `config.py`: dataclass `AgentConfig` (các flag trên), đọc từ CLI + env; in ra 1 dòng "Components: LLM=ollama, Tools=[calc,time], Loop=off, MemShort=off, MemLong=off" khi khởi động.
- Agent nhận thành phần qua **dependency injection**: `Agent(llm, tools: ToolRegistry|None, memory: Memory|None, long_memory: LongMemory|None, loop: bool)`. Giá trị `None` = thành phần tắt; code **không** có nhánh ngầm nào dùng thành phần đã tắt.
- Khi tắt, trace in rõ `[skipped] MemoryShort disabled` để bạn thấy hệ quả.
- Mỗi phase thêm thành phần **cùng với** flag của nó (không để đến cuối), và test phase đó kiểm cả hai trạng thái bật/tắt.

---

## Phase 0 – Khung & Trace (~30 phút)
- **Học được:** nền tảng quan sát; agent khó debug nếu không thấy từng bước.
- **Công việc:** `trace.py` (`log()`, `@traced`), `.env` đọc key, `main.py` rỗng.
- **Kiểm tra:** `python -c "from trace import log; log('A','B',{'x':1},{'y':2},3)"` in đúng block.
- **Lỗi thường gặp:** tên file `trace.py` đụng module stdlib `trace` → đổi thành `agent_trace.py`.

## Phase 1 – LLM (bộ não) (~1.5h)
- **Học được:** LLM chỉ là hàm **stateless** `messages → text`; mỗi lần gọi phải gửi lại toàn bộ lịch sử. Khác biệt format giữa provider.
- **Công việc:**
  - `llm/base.py`: dataclass `Message(role, content)`, `LLMResponse(text, tool_calls, stop_reason, usage)`, ABC `LLMClient.chat()`.
  - 3 adapter: `anthropic.py` (`/v1/messages`), `gemini.py` (`generateContent`), `openai_compat.py` (`/v1/chat/completions`, dùng cho Ollama).
  - `make_client(provider)` đọc từ env `LLM_PROVIDER`.
- **Kiểm tra:** `python -m tests.p1_llm` → gửi "Tên tôi là An" rồi gửi câu 2 "Tên tôi là gì?" **không** kèm lịch sử → LLM không biết; kèm lịch sử → biết. Chạy cả 3 provider.
- **Lỗi thường gặp:**
  - Gemini dùng role `model` thay vì `assistant`, system prompt tách riêng (`systemInstruction`); Anthropic bắt buộc `max_tokens`, `system` là field riêng → 400 Bad Request.
  - Ollama chưa chạy / chưa `ollama pull` → connection refused / 404 model not found.

## Phase 2 – Tools / Function calling (~1.5h)
- **Học được:** LLM **không thực thi** gì cả; nó chỉ trả về *ý định* `{name, arguments}`. Code của bạn mới là thứ chạy tool.
- **Công việc:**
  - `tools.py`: `@tool` decorator sinh JSON schema từ type hints/docstring, `REGISTRY`, `dispatch(name, args) -> str`.
  - 2 tool thuần để học: `get_current_time()`, `calculator(expr)` (dùng `ast`, **không** `eval`).
  - Mở rộng adapter: truyền `tools=` và parse `tool_calls` về format chuẩn.
- **Thêm flag:** `config.py` (`AgentConfig`), `--tools=`; `ToolRegistry` có thể rỗng/None.
- **Kiểm tra:** `tests.p2_tools`: hỏi "Bây giờ mấy giờ?" → in `LLMResponse.tool_calls == [get_current_time({})]`, tự `dispatch` bằng tay, **dừng**, chưa gửi kết quả lại. Với `--tools=none` → LLM trả lời text thuần, không có tool_call.
- **Lỗi thường gặp:** model nhỏ trả JSON arguments sai/thiếu field; `arguments` là string (OpenAI/Ollama) vs dict (Anthropic/Gemini) → chuẩn hoá về dict; model trả text thay vì tool call → kiểm tra mô tả tool quá mơ hồ.

## Phase 3 – Agent loop (~1.5h)
- **Học được:** agent = vòng lặp `LLM → (tool_call? chạy tool → append kết quả) → LLM → … → final answer`. Đây là "điều phối", không có phép màu.
- **Công việc:** `agent.py`: `run(user_input, max_steps=8)`; append `assistant` message (kèm tool_calls) và `tool` message (kèm `tool_call_id`) theo đúng format chuẩn; điều kiện dừng: không còn tool_call hoặc chạm `max_steps`; tool lỗi → trả lỗi dạng text cho LLM thay vì crash.
- **Thêm flag:** `--loop=on|off`, `--max-steps`. `loop=off` = đúng hành vi Phase 2 (1 lần gọi, tool_call chỉ được in ra).
- **Kiểm tra:** `--loop=off` trên cùng câu hỏi dưới đây → chỉ 1 bước, kết quả dở dang (thấy rõ loop là gì). Rồi với `--loop=on`: "Tính (17*23)+giờ hiện tại là mấy giờ, rồi nhân số giờ với 7" → trace thấy ≥3 bước (time → calculator → final). Test `max_steps=1` → loop dừng đúng với thông báo.
- **Lỗi thường gặp:**
  - Quên append assistant tool_call message trước tool result → API báo `tool_use ids without tool_result`.
  - Lặp vô hạn (gọi cùng tool cùng args) → nhận biết qua trace lặp; xử lý bằng `max_steps` + phát hiện lặp.
  - Gemini/Ollama không trả `tool_call_id` → tự sinh id.

## Phase 4 – Thế giới bên ngoài (SQLite + file) (~1h)
- **Học được:** tool là cầu nối sang world; thiết kế tool tốt (nhỏ, idempotent, output ngắn gọn) quyết định chất lượng agent.
- **Công việc:** `world/db.py` (bảng `todos(id, title, due, status)`); tools: `add_todo`, `list_todos(filter)`, `update_todo(id, ...)`, `delete_todo`, `export_summary(path)` (ghi `.md`, giới hạn thư mục `./out/`). Seed vài todo, một số quá hạn.
- **Kiểm tra:** *"Dời mọi việc quá hạn sang thứ Hai rồi tóm tắt cho tôi"* → trace: `list_todos` → `update_todo`×N → final; kiểm DB bằng `sqlite3 todo.db "select * from todos"`.
- **Lỗi thường gặp:** LLM bịa `id` không tồn tại (tool phải trả lỗi rõ ràng, "id 99 not found"); tính sai ngày (luôn đưa ngày hiện tại vào system prompt hoặc tool `get_current_time`); tool trả quá nhiều dòng → phình context.

## Phase 5 – Short-term memory (~1h)
- **Học được:** short-term memory = chính `messages` list; context window hữu hạn nên phải quản lý.
- **Công việc:** `memory.py` – class `ConversationMemory(messages)`, `trim(max_tokens≈ước lượng bằng chars/4)`; REPL trong `main.py` giữ memory giữa các lượt.
- **Thêm flag:** `--memory-short=on|off` (off = `memory=None`, mỗi lượt tạo `messages` mới).
- **Kiểm tra:** lượt 1 "Thêm việc mua sữa ngày mai", lượt 2 "Xoá việc đó đi" → với `on`: hiểu "việc đó"; với `off`: agent hỏi lại / không biết (**đúng kỳ vọng**, chứng minh LLM stateless). Đặt ngưỡng trim rất nhỏ → thấy log `trimmed N messages`.
- **Lỗi thường gặp:** cắt giữa cặp `tool_call`/`tool_result` → API 400 (phải cắt theo cặp); mất system prompt khi cắt.

## Phase 6 – Long-term memory (~1h)
- **Học được:** long-term memory = lưu ngoài tiến trình + nạp lại vào prompt; việc *ghi gì* và *nạp khi nào* là thiết kế, không phải công nghệ.
- **Công việc:** bảng `memories(id, fact, created_at)`; tool `remember(fact)`, `recall(query)` (LIKE); `Agent` nạp facts vào system prompt lúc khởi động phiên.
- **Thêm flag:** `--memory-long=on|off` (off = không nạp facts, không đăng ký `remember/recall`).
- **Kiểm tra:** phiên 1: "Tôi thích nhắc việc lúc 8h sáng, hãy nhớ nhé" → thoát. Phiên 2 (process mới): với `on` → agent dùng 8h mà không hỏi lại; với `off` → hỏi lại giờ nhắc.
- **Lỗi thường gặp:** agent lưu rác / không bao giờ gọi `remember` (chỉnh mô tả tool + system prompt); facts mâu thuẫn theo thời gian (demo chỉ cần ghi đè theo key).

---

## Phase 7 – Ráp bản cuối & ma trận bật/tắt (~45 phút)
- **Học được:** thấy tận mắt mỗi thành phần thêm/bớt gì cho hành vi agent.
- **Công việc:** `main.py` hoàn chỉnh (CLI + REPL, in dòng "Components: ..."); `tests/p7_matrix.py` chạy cùng 1 kịch bản với các tổ hợp flag và in bảng kết quả; `README.md` ghi cách chạy.
- **Kiểm tra:** ví dụ lệnh
  ```bash
  uv run python -m agent_demo.main --tools=none --loop=off --memory-short=off      # = chat thuần, quên hết
  uv run python -m agent_demo.main --tools=calc,time --loop=off                    # thấy tool_call nhưng không chạy
  uv run python -m agent_demo.main --tools=todo --loop=on --memory-short=on        # agent đầy đủ (trừ long-term)
  uv run python -m agent_demo.main --tools=todo,memory --loop=on --memory-short=on --memory-long=on   # đầy đủ
  ```
- **Lỗi thường gặp:** flag tắt nhưng code vẫn dùng ngầm (vd tool `remember` còn đăng ký khi `memory-long=off`) → test ma trận phải assert tool list/trace khớp flag.

## Quyết định thiết kế quan trọng
| Vấn đề | Phương án A | Phương án B | **Khuyến nghị** |
|---|---|---|---|
| Format message nội bộ | Mô phỏng OpenAI (`role/tool_calls/tool`) | Format chuẩn riêng (content blocks), adapter dịch ra từng provider | **B** – đây là chỗ học được nhiều nhất về khác biệt provider; chi phí thêm nhỏ |
| Lưu long-term memory | Bảng `memories` trong cùng SQLite | File `memory.md` thuần text | **A** – bạn quen SQL, dễ query/quan sát; file `.md` chỉ cần khi muốn người đọc sửa tay |
| Nạp long-term vào prompt | Nhét toàn bộ facts vào system prompt | Agent tự gọi `recall()` khi cần | **A** cho demo (ít facts, dễ hiểu); thử B như bài tập mở rộng |
| Giới hạn vòng lặp | Chỉ `max_steps` cứng (8) | `max_steps` + phát hiện lặp (cùng tool+args 2 lần) + budget token | **`max_steps` + phát hiện lặp** – vài dòng code, bắt được lỗi phổ biến nhất |
| Cắt short-term memory | Sliding window (giữ N tin gần nhất, cắt theo cặp tool) | LLM tóm tắt phần cũ | **Sliding window** – tóm tắt để làm bài tập mở rộng |
| Gọi LLM | SDK chính thức | `httpx` gọi REST | **httpx** – thấy raw payload, khớp mục tiêu "tự xây" |
| Cách bật/tắt thành phần | `if config.x:` rải rác trong Agent | Dependency injection: thành phần = `None` khi tắt | **DI** – không còn nhánh ngầm, tắt thật sự là tắt; dễ test |

## Lịch gợi ý (≈8h)
P0 0.5h → P1 1.5h → P2 1.5h → P3 1.5h → P4 1h → P5 1h → P6 1h → P7 0.75h (đệm ~0.25h).

## Kiểm chứng tổng
- Mỗi phase có 1 file `tests/pN_*.py` chạy được độc lập, kết quả in kèm trace.
- Demo cuối: chạy cùng 1 kịch bản TODO trên Claude, Gemini, Ollama và so sánh số bước/lỗi.
- Ma trận bật/tắt (Phase 7): mỗi flag tắt phải cho hành vi suy biến đúng như mô tả ở bảng "Nguyên tắc".

> [!IMPORTANT]
> Chưa viết code. Sau khi bạn duyệt (hoặc chỉnh) kế hoạch, tôi sẽ chuyển sang bước triển khai từng phase.
