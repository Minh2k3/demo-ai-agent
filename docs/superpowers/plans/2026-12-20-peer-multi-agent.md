# Kế hoạch Triển khai Multi-Agent Ngang hàng (`PeerRoom`)

> **Dành cho agent thực thi:** BẮT BUỘC dùng skill `superpowers:subagent-driven-development` hoặc `superpowers:executing-plans` để triển khai kế hoạch này theo từng task. Các bước dùng checkbox (`- [ ]`) để theo dõi tiến độ.

**Mục tiêu:** Bổ sung chế độ multi-agent 2 agent ngang hàng tùy chọn (`PeerRoom`) vào `demo-ai-agent`, hỗ trợ 2 kịch bản `verify` (trả lời – kiểm chứng) và `collab` (cùng thảo luận chốt đáp án), đồng thời giữ nguyên 100% chế độ 1 agent khi tắt.

**Kiến trúc:** Bọc 2 instance `Agent` hiện có (`AgentA`, `AgentB`) dùng chung `ToolRegistry`, `TodoWorld` và `LongMemory` bên trong lớp điều phối luân phiên mỏng `PeerRoom`; mỗi agent có thể chọn provider/model riêng (`provider` cho `AgentA`, `peer_provider` cho `AgentB`, hỗ trợ cả cú pháp `provider:model`). Hai agent trao đổi luân phiên trên cùng bản ghi thảo luận cho tới khi một bên báo đồng thuận (`[AGREE]`) hoặc chạm `max_rounds`; bộ nhớ ngắn hạn (`ConversationMemory`) được quản lý ở cấp phòng (`PeerRoom`) xuyên suốt các lượt hỏi của người dùng.

**Công nghệ:** Python `>= 3.12`, thư viện chuẩn (`dataclasses`, `argparse`, `tomllib`, `re`), `httpx` / `python-dotenv` sẵn có, chạy test bằng `uv run python -m tests.*`.

**Tài liệu thiết kế (Spec):** [2026-12-20-peer-multi-agent-design.md](../specs/2026-12-20-peer-multi-agent-design.md)

## Ràng buộc Toàn cục

- Python thuần `>= 3.12`, **không thêm thư viện ngoài mới** (chỉ dùng `httpx`, `python-dotenv` và stdlib).
- Chế độ 1 agent (`peers = false` / `--peers=off`) **không tốn thêm lượt gọi LLM, không đổi system prompt, không thêm overhead trace**; `build_agent(cfg)` trả về thẳng `Agent`.
- Hai agent dùng chung cùng `ToolRegistry`, `TodoWorld` và `LongMemory` — không có cấu hình tool hay DB riêng cho từng agent; riêng LLM provider/model có thể chọn độc lập cho từng agent (`provider` cho `AgentA`, `peer_provider` cho `AgentB`).
- Toàn bộ test hiện có (`tests/p0_trace.py` → `tests/p6_longmem.py`) phải tiếp tục pass mà không cần sửa.
- File test mới `tests/p7_peers.py` phải hỗ trợ cả chạy `--offline` (dùng `ScriptedLLM`) lẫn chạy thật (online).

## Các tình huống lỗi cần rà soát kỹ (Review Focus)

1. **Nội dung rỗng sau `[AGREE]`** (ví dụ `AgentB` trả lời đúng chuỗi `"[AGREE]"` hoặc `"[AGREE]   "`): `PeerRoom` phải lấy lại câu trả lời của peer lượt trước thay vì trả về chuỗi rỗng.
2. **Báo `[AGREE]` quá sớm ở Lượt 1** (`AgentA` mở đầu bằng `"[AGREE] ..."` ngay lượt đầu): `PeerRoom` phải bỏ qua tín hiệu đồng thuận ở Lượt 1 để `AgentB` luôn có ít nhất 1 lượt kiểm chứng/phản hồi.
3. **`max_rounds < 2`** (ví dụ cấu hình `--max-rounds=1` hoặc `0`): phải tự ép tối thiểu về `2` để cả 2 agent đều được nói ít nhất 1 lượt.
4. **Giá trị `peer_mode` không hợp lệ** (ví dụ `peer_mode = "debate"` trong `config.toml` hoặc `/peers invalid` trong REPL): `normalize_peer_mode()` phải raise `ValueError`, còn REPL in lỗi màu đỏ và không crash.
5. **Hồi quy khi `peers = false`**: `build_agent(cfg)` phải trả về `Agent` (không phải `PeerRoom`) khi `cfg.peers` là `False`, và `Agent(llm).run("hi")` vẫn giữ `"Agent"` làm tên caller mặc định trong trace.

---

### Task 1: Thêm định danh Agent & tuỳ chọn reset trace

**Files:**
- Sửa: `agent_demo/agent.py`
- Tạo mới: `tests/p7_peers.py` (các kiểm thử offline cho Task 1)

**Giao diện (Interfaces):**
- Sử dụng: `agent_demo.agent_trace`, `agent_demo.llm.base.LLMClient`, `agent_demo.tools.ToolRegistry`
- Cung cấp cho task sau:
  - `Agent.__init__(self, llm, tools=None, loop=True, max_steps=8, system=None, memory=None, long_memory=None, lang="vi", name="Agent")`
  - `Agent.name: str`
  - `Agent.run(self, user_input: str, reset_trace: bool = True) -> AgentResult`

- [ ] **Bước 1: Viết test offline (đang fail) cho `Agent.name` và `reset_trace`**

Tạo `tests/p7_peers.py` với `ScriptedLLM` (ghi lại danh sách `callers`) và hàm `test_agent_identity()` được gọi từ `offline()`:

```python
def test_agent_identity():
    callers = []
    llm = ScriptedLLM([LLMResponse("hello"), LLMResponse("world")], callers=callers)
    a = Agent(llm, name="AgentA")
    assert a.name == "AgentA"
    agent_trace.reset_step()
    r1 = a.run("q1", reset_trace=False)
    step_after_first = agent_trace._step
    r2 = a.run("q2", reset_trace=False)
    assert r1.answer == "hello" and r2.answer == "world"
    assert callers == ["AgentA", "AgentA"]
    assert agent_trace._step > step_after_first
```

- [ ] **Bước 2: Chạy test để xác nhận fail trước khi code**

Chạy (từ thư mục `demo-ai-agent/`): `uv run python -m tests.p7_peers --offline`
Kỳ vọng: FAIL với `TypeError: Agent.__init__() got an unexpected keyword argument 'name'`.

- [ ] **Bước 3: Cập nhật `Agent.__init__`, `Agent.run`, `_run_turn` và `_run` trong `agent_demo/agent.py`**

- Thêm tham số `name: str = "Agent"` vào `Agent.__init__`, lưu `self.name = name`.
- Thay các chuỗi `"Agent"` cứng trong `Agent.run`, `_run_turn` và `_run` (`agent_trace.log`, `self.llm.chat(..., caller=self.name)`, `self.tools.dispatch(c, caller=self.name)`) bằng `self.name`; chỉ ghi log `CLI ──▶ {self.name}.run` khi `reset_trace` là `True` (giữ nguyên `"Agent.run"` với mặc định `name="Agent"`).
- Thêm `reset_trace: bool = True` vào `Agent.run()`; chỉ gọi `agent_trace.reset_step()` khi `reset_trace` là `True`.

- [ ] **Bước 4: Chạy test để xác nhận Task 1 pass và test cũ không bị vỡ**

Chạy:
- `uv run python -m tests.p7_peers --offline`
- `uv run python -m tests.p3_loop --offline`
- `uv run python -m tests.p6_longmem --offline`

Kỳ vọng: Tất cả in `OK` với exit code 0.

- [ ] **Bước 5: Commit**

```bash
git add agent_demo/agent.py tests/p7_peers.py
git commit -m "feat(agent): support custom agent name and optional trace reset"
```

---

### Task 2: Xây dựng bộ điều phối `PeerRoom`

**Files:**
- Tạo mới: `agent_demo/peer_room.py`
- Sửa: `tests/p7_peers.py`

**Giao diện (Interfaces):**
- Sử dụng:
  - `Agent(llm, tools=..., loop=..., max_steps=..., system=..., memory=None, long_memory=..., lang=..., name=...)`
  - `Agent.run(user_input: str, reset_trace: bool = True) -> AgentResult`
  - `Agent.set_lang(lang: str) -> str`
  - `ConversationMemory.load() -> list[Message]`, `ConversationMemory.save(new_messages: list[Message]) -> None`
  - `agent_trace.reset_step()`, `agent_trace.log(caller, callee, inp, out, ms=None)`
- Cung cấp cho task sau:
  - `VALID_PEER_MODES = ("verify", "collab")`
  - `normalize_peer_mode(mode: str | None) -> str`
  - `@dataclass class PeerTurn(round: int, speaker: str, text: str, agreed: bool, steps: int, stop_reason: str)`
  - `@dataclass class RoomResult(answer: str, steps: int, stop_reason: str, turns: list[PeerTurn])`
  - `class PeerRoom`:
    - `__init__(self, agent_a: Agent, agent_b: Agent, mode: str = "verify", max_rounds: int = 4, memory: ConversationMemory | None = None, lang: str = "vi", on_turn=None)`
    - Thuộc tính: `llm`, `long_memory`, `memory`, `lang`, `mode`, `max_rounds`, `agent_a`, `agent_b`
    - Phương thức: `set_lang(lang: str) -> str`, `set_mode(mode: str) -> str`, `run(user_input: str) -> RoomResult`

- [ ] **Bước 1: Thêm các test offline (đang fail) cho `PeerRoom` vào `tests/p7_peers.py`**

Bao phủ toàn bộ hành vi chính và các mục Review Focus:
- `test_verify_consensus_round2()`: `AgentA` trả lời `"42"`, `AgentB` trả lời `"[AGREE] 42 là chính xác."` → `res.stop_reason == "consensus"`, `len(res.turns) == 2`, `res.answer == "42 là chính xác."`, callback `on_turn` được gọi 2 lần.
- `test_critique_revise_consensus()`: `AgentA` trả lời `"10"`, `AgentB` phản biện `"Sai rồi, phải là 12"`, `AgentA` sửa `"Xin lỗi, đáp án là 12"`, `AgentB` trả lời `"[AGREE] Đúng rồi, đáp án là 12"` → `res.stop_reason == "consensus"`, `len(res.turns) == 4`, `res.answer == "Đúng rồi, đáp án là 12"`.
- `test_agree_empty_fallback()`: `AgentA` trả lời `"Kết quả là 99"`, `AgentB` trả lời `"[AGREE]   "` → `res.stop_reason == "consensus"`, `res.answer == "Kết quả là 99"` (Review Focus #1).
- `test_round1_agree_ignored()`: `AgentA` trả lời `"[AGREE] 5"`, `AgentB` trả lời `"[AGREE] Xác nhận 5"` → `len(res.turns) == 2`, `res.turns[0].agreed is False`, `res.turns[1].agreed is True` (Review Focus #2).
- `test_max_rounds_cutoff_and_clamp()`: `max_rounds=1` tự ép về `2`; không bên nào ra `[AGREE]` → `len(res.turns) == 2`, `res.stop_reason == "max_rounds"`, `res.answer == res.turns[-1].text` (Review Focus #3).
- `test_collab_mode_and_shared_tools()`: `mode="collab"` với tool `calculator` dùng chung cho cả 2 peer; `AgentA` gọi `calculator("6*7")` rồi trả lời `"42"`, `AgentB` gọi `calculator("6*7")` rồi trả lời `"[AGREE] 42"` → `res.stop_reason == "consensus"`, `res.steps >= 4`.
- `test_room_memory()`: Truyền `ConversationMemory` vào `PeerRoom`; Lượt 1 hỏi `"Tôi tên Minh"`, chốt `"Chào Minh"`; Lượt 2 hỏi `"Tôi tên gì?"` → kiểm tra ngữ cảnh `"Tôi tên Minh"` / `"Chào Minh"` có mặt trong prompt gửi cho `AgentA` ở Lượt 2, và `memory.load()` chỉ có đúng 4 message (2 user + 2 assistant, không lưu nội dung tranh luận nội bộ).
- `test_invalid_peer_mode()`: `normalize_peer_mode("debate")` raise `ValueError` (Review Focus #4).

- [ ] **Bước 2: Chạy test để xác nhận fail**

Chạy: `uv run python -m tests.p7_peers --offline`
Kỳ vọng: FAIL với `ModuleNotFoundError: No module named 'agent_demo.peer_room'`.

- [ ] **Bước 3: Cài đặt `agent_demo/peer_room.py`**

Cài đặt các thành phần sau:
- `VALID_PEER_MODES = ("verify", "collab")` và `normalize_peer_mode(mode)`.
- `_parse_agreement(text: str) -> tuple[bool, str]`: khớp đầu chuỗi có thể kèm khoảng trắng/markdown (`*`, `_`, `` ` ``) + `[AGREE]` (không phân biệt hoa/thường) + dấu `:`/markdown/khoảng trắng theo sau; trả `(True, remainder.strip())` hoặc `(False, text.strip())`.
- Mẫu hướng dẫn vai trò cho `verify` và `collab` theo 3 chế độ ngôn ngữ (`vi`, `en`, `auto`):
  - `verify`: `AgentA` trả lời trực tiếp câu hỏi (dùng tool khi cần); `AgentB` kiểm chứng độc lập (tự dùng tool nếu cần), chỉ ra chỗ sai/thiếu, hoặc mở đầu bằng `[AGREE]` kèm câu trả lời đã xác minh nếu đúng. Các lượt sau, `AgentA` chỉnh sửa theo góp ý hoặc mở đầu bằng `[AGREE]` nếu đồng tình.
  - `collab`: Cả `AgentA` và `AgentB` cùng suy luận/kiểm tra ngang hàng để xây dựng câu trả lời chung tốt nhất; từ lượt 2 trở đi, nếu đã hài lòng với đáp án chung thì mở đầu bằng `[AGREE]` kèm câu trả lời cuối cùng.
- `PeerRoom.run(user_input: str) -> RoomResult`:
  - Gọi `agent_trace.reset_step()` đúng 1 lần.
  - Nạp lịch sử các lượt trước từ `self.memory` (nếu bật) và định dạng gọn vào đầu prompt phòng; nếu tắt thì log `[skipped] MemoryShort disabled`.
  - Lặp `round_idx` từ `1` đến `self.max_rounds`, luân phiên `speaker = self.agent_a` (lượt lẻ) và `self.agent_b` (lượt chẵn).
  - Tạo prompt lượt nói gồm: lịch sử hội thoại trước đó (nếu có), câu hỏi gốc của người dùng, bản ghi trao đổi đến hiện tại, và hướng dẫn vai trò + quy tắc `[AGREE]`.
  - Gọi `speaker.run(turn_prompt, reset_trace=False)` và cộng dồn `total_steps += res.steps`.
  - Ghi log `PeerRoom ──▶ {speaker.name}` qua `agent_trace.log`.
  - Chỉ xét `_parse_agreement(res.answer)` khi `round_idx >= 2`; nếu `agreed` là `True`, đặt `final_answer = remainder or turns[-1].text`, lưu `PeerTurn`, gọi callback `on_turn(turn)` nếu có, rồi dừng với `stop_reason = "consensus"`.
  - Nếu `res.stop_reason == "single_shot"`, ghi lại turn và dừng với `stop_reason = "single_shot"`.
  - Nếu hết vòng mà chưa đồng thuận, đặt `final_answer = turns[-1].text` và `stop_reason = "max_rounds"`.
  - Nếu bật `self.memory`, lưu `[Message("user", user_input), Message("assistant", final_answer)]`.
  - Ghi log `CLI ──▶ PeerRoom.run` qua `agent_trace.log` và trả về `RoomResult`.

- [ ] **Bước 4: Chạy test để xác nhận Task 2 pass**

Chạy: `uv run python -m tests.p7_peers --offline`
Kỳ vọng: PASS (toàn bộ test Task 1 + Task 2 đều xanh).

- [ ] **Bước 5: Commit**

```bash
git add agent_demo/peer_room.py tests/p7_peers.py
git commit -m "feat(peers): implement PeerRoom turn-taking multi-agent orchestrator"
```

---

### Task 3: Nối cấu hình, chọn provider từng agent, màu sắc, CLI/REPL & tài liệu

**Files:**
- Sửa: `agent_demo/llm/base.py`
- Sửa: `agent_demo/config.py`
- Sửa: `config.toml`
- Sửa: `agent_demo/colors.py`
- Sửa: `agent_demo/main.py`
- Sửa: `README.md`
- Sửa: `tests/p7_peers.py`

**Giao diện (Interfaces):**
- Sử dụng: `PeerRoom`, `PeerTurn`, `RoomResult`, `VALID_PEER_MODES`, `normalize_peer_mode` từ `agent_demo.peer_room`
- Cung cấp:
  - `make_client(provider: str | None = None) -> LLMClient` hỗ trợ cả `"gemini"` lẫn `"gemini:gemini-2.5-pro"` / `"ollama:qwen2.5:7b"`
  - Các trường mới của `AgentConfig`: `peers: bool = False`, `peer_mode: str = "verify"`, `max_rounds: int = 4`, `peer_provider: str | None = None`
  - Cờ CLI: `--peers on|off`, `--peer-mode verify|collab`, `--max-rounds <int>`, `--peer-provider <provider[:model]>`
  - `build_agent(cfg) -> tuple[Agent | PeerRoom, TodoWorld | None]`
  - Lệnh REPL: `/peers [off|verify|collab]`

- [ ] **Bước 1: Thêm test cấu hình, chọn provider từng agent & `build_agent` (đang fail) vào `tests/p7_peers.py`**

Thêm `test_config_and_build_agent()` vào `tests/p7_peers.py`:
- `make_client("ollama:qwen2.5:14b")` → `client.name == "ollama"` và `client.model == "qwen2.5:14b"`; `make_client("gemini:gemini-2.5-pro")` → `client.name == "gemini"` và `client.model == "gemini-2.5-pro"`.
- `parse_args(["--peers=off"])` → `cfg.peers is False`, `"Peers=OFF"` xuất hiện trong `cfg.describe(fake_llm)`.
- `parse_args(["--peers=on", "--peer-mode=collab", "--max-rounds=6", "--provider=ollama", "--peer-provider=gemini:gemini-2.5-flash"])` → `cfg.peers is True`, `cfg.peer_mode == "collab"`, `cfg.max_rounds == 6`, `cfg.peer_provider == "gemini:gemini-2.5-flash"`, `"Peers=on(mode=collab,max_rounds=6"` xuất hiện trong `cfg.describe(fake_llm, peer_llm=fake_llm_b)`.
- `build_agent(cfg_off)` trả về `isinstance(runner, Agent)` (Review Focus #5).
- `build_agent(cfg_on_same_provider)` trả về `isinstance(runner, PeerRoom)`, dùng chung `runner.agent_a.tools is runner.agent_b.tools`, `runner.agent_a.llm is runner.agent_b.llm`, và `runner.agent_a.memory is None and runner.agent_b.memory is None`.
- `build_agent(cfg_on_diff_provider)` với `provider="ollama"`, `peer_provider="gemini:gemini-2.5-flash"` → `runner.agent_a.llm.name == "ollama"`, `runner.agent_b.llm.name == "gemini"`, `runner.agent_b.llm.model == "gemini-2.5-flash"`, và `runner.agent_a.llm is not runner.agent_b.llm`.
- Đồng thời thêm hàm `real()` trong `tests/p7_peers.py` để chạy thử kịch bản 2 agent `verify` thật với `make_client()` và kiểm tra `len(res.turns) >= 2`.

- [ ] **Bước 2: Chạy test để xác nhận fail**

Chạy: `uv run python -m tests.p7_peers --offline`
Kỳ vọng: FAIL do `make_client` chưa hỗ trợ `provider:model` và `parse_args` chưa nhận cờ `--peers` / `--peer-provider`.

- [ ] **Bước 3: Cập nhật `llm/base.py`, `config.py`, `config.toml`, `colors.py`, `main.py` và `README.md`**

- **`agent_demo/llm/base.py`**:
  - Trong `make_client(provider: str | None = None)`: nếu `provider` chứa dấu `:` (ví dụ `"gemini:gemini-2.5-pro"` hoặc `"ollama:qwen2.5:14b"`), tách theo dấu `:` đầu tiên thành `prov, model_override`; nếu không thì giữ nguyên model mặc định từ biến môi trường.
- **`agent_demo/config.py`**:
  - Thêm `peers: bool = False`, `peer_mode: str = "verify"`, `max_rounds: int = 4`, `peer_provider: str | None = None` vào `AgentConfig`.
  - Thêm `--peers`, `--peer-mode` (`choices=VALID_PEER_MODES`), `--max-rounds` (`type=int`), `--peer-provider` vào `parse_args()`.
  - Đọc giá trị qua `pick(...)` với biến môi trường `PEERS`, `PEER_MODE`, `MAX_ROUNDS`, `PEER_PROVIDER`; chuẩn hóa `peer_mode` bằng `normalize_peer_mode()` và ép `max_rounds = max(2, int(...))`.
  - Cập nhật `AgentConfig.describe(llm, peer_llm=None)` nối thêm `| Peers=OFF` hoặc `| Peers=on(mode={self.peer_mode},max_rounds={self.max_rounds})` (và khi `peer_llm` khác `llm`, hiển thị rõ `LLM=A:{llm.name}:{llm.model}, B:{peer_llm.name}:{peer_llm.model}`).
- **`config.toml`**:
  - Thêm cấu hình mặc định kèm chú thích tiếng Việt: `peers = false`, `peer_mode = "verify"`, `max_rounds = 4`, `peer_provider = ""` (để trống = dùng chung với `provider`, hoặc ghi `"gemini"`, `"anthropic"`, `"ollama"`, `"ollama:qwen2.5:7b"`...).
- **`agent_demo/colors.py`**:
  - Trong `trace_color(callee)`: tô `CYAN` cho `AgentA` / `PeerRoom`, `MAGENTA` cho `AgentB`, `GREEN` cho `PeerRoom.run` (giữ nguyên toàn bộ màu cũ).
- **`agent_demo/main.py`**:
  - Thêm callback `_print_peer_turn(turn: PeerTurn)` in trực tiếp từng lượt nói của mỗi agent với màu riêng (`AgentA` màu `CYAN`, `AgentB` màu `MAGENTA`, nhãn `[AGREE]` màu `GREEN`).
  - Cập nhật `build_agent(cfg, llm=None, peer_llm=None, world=None, memory=None, long_memory=None)` (giữ tương thích ngược chữ ký `build_agent(cfg)`):
    - Khi `cfg.peers` là `False`: tạo và trả về `Agent` thuần y như cũ (không khởi tạo `peer_llm`).
    - Khi `cfg.peers` là `True`: khởi tạo `llm_b = peer_llm or (make_client(cfg.peer_provider) if cfg.peer_provider else llm)`, tạo 2 `Agent` (`AgentA` dùng `llm`, `AgentB` dùng `llm_b`, cả hai `memory=None` và dùng chung `tools`, `long_memory`) bọc trong `PeerRoom(..., mode=cfg.peer_mode, max_rounds=cfg.max_rounds, memory=memory, lang=cfg.lang, on_turn=_print_peer_turn)`.
  - Cập nhật `_REPL_HELP` và `_handle_command()` hỗ trợ `/peers [off|verify|collab]`:
    - Không truyền tham số: in trạng thái hiện tại (`off` hoặc `on (mode=..., max_rounds=..., A=..., B=...)`).
    - `off`: chuyển runner sang 1 `Agent` (giữ nguyên `world`, `memory`, `long_memory`, `lang`).
    - `verify` | `collab`: chuyển runner sang `PeerRoom` theo mode tương ứng (giữ nguyên `world`, `memory`, `long_memory`, `lang`).
    - Tham số sai: in thông báo lỗi màu đỏ, không crash REPL.
  - Cập nhật nhãn in kết quả trong `ask()`: với `PeerRoom` in `Consensus ({len(res.turns)} lượt, {res.steps} bước, {res.stop_reason}):`, còn 1 `Agent` giữ nguyên `Assistant ({res.steps} bước, {res.stop_reason}):`.
- **`README.md`**:
  - Bổ sung `peers`, `peer_mode`, `max_rounds`, `peer_provider` vào bảng cấu hình, `/peers` vào danh sách lệnh REPL, ví dụ chạy 2 provider khác nhau (`--peers=on --provider=ollama --peer-provider=gemini`), và dòng `P7` vào bảng kiểm thử.

- [ ] **Bước 4: Chạy toàn bộ bộ test offline để xác nhận tất cả đều pass**

Chạy (từ `demo-ai-agent/`):
- `uv run python -m tests.p0_trace`
- `uv run python -m tests.p1_llm --offline`
- `uv run python -m tests.p2_tools --offline`
- `uv run python -m tests.p3_loop --offline`
- `uv run python -m tests.p4_world --offline`
- `uv run python -m tests.p5_memory --offline`
- `uv run python -m tests.p6_longmem --offline`
- `uv run python -m tests.p7_peers --offline`

Kỳ vọng: Cả 8 script kiểm thử đều in `OK` với exit code 0.

- [ ] **Bước 5: Commit**

```bash
git add agent_demo/llm/base.py agent_demo/config.py config.toml agent_demo/colors.py agent_demo/main.py README.md tests/p7_peers.py
git commit -m "feat(peers): wire config, per-agent provider, CLI/REPL, colors, and docs for PeerRoom"
```
