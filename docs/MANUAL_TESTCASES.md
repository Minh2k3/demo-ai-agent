# Kịch bản Kiểm thử Chạy tay (Manual Test Cases)

Tài liệu này tổng hợp **10 kịch bản chạy tay** để quan sát trực tiếp tác động khi bật/tắt từng thành phần của `demo-ai-agent`.

## Chuẩn bị trước khi chạy

Chạy tất cả lệnh từ thư mục `demo-ai-agent/`:

```bash
cd demo-ai-agent
```

> **Lưu ý reset trạng thái:** Giữa các test case có ghi dữ liệu thật (`world=on`), nên xóa dữ liệu cũ để tránh rò rỉ trạng thái sang case tiếp theo:
>
> ```bash
> rm -f todo.db && rm -rf out/
> ```
>
> Hoặc dùng lệnh `/forget all` ngay trong REPL để xóa nhanh bảng `memories`.

---

## Bảng 10 Test Cases

| # | Config hiện tại | Prompt test | Kết quả mong muốn |
|---|---|---|---|
| **1** | **Full (Baseline)**<br>`uv run python -m agent_demo.main`<br>*(mặc định `config.toml`: `tools=[todo,calc,time,memory]`, `loop=on`, `max_steps=8`, `world=on`, `memory_short=on`, `memory_long=on`)* | **Phiên 1:**<br>• Lượt 1: *"Tôi thích nhắc việc lúc 8h sáng, hãy nhớ giúp tôi."*<br>• Lượt 2: *"Dời mọi việc quá hạn sang thứ Hai tuần tới rồi xuất tóm tắt ra file `report.md`."*<br>→ gõ `exit`<br>**Phiên 2** (chạy lại lệnh):<br>• *"Nhắc tôi nộp báo cáo, nhắc lúc mấy giờ?"* | • Phiên 1 lượt 1: gọi `remember(...)`, gõ `/memories` thấy fact đã lưu.<br>• Phiên 1 lượt 2: chạy loop nhiều bước `list_todos(overdue)` → `update_todo` × N → `export_summary("report.md")`; file `./out/report.md` được tạo và `/todos` cập nhật hạn mới.<br>• Phiên 2: trace nạp `LongMemory.SQLite`, tự trả lời nhắc lúc **8h sáng** mà không hỏi lại. |
| **2** | **Bỏ Long-term Memory**<br>`uv run python -m agent_demo.main --memory-long=off` | **Phiên 1:**<br>• *"Tôi thích nhắc việc lúc 8h sáng, hãy nhớ nhé."*<br>→ gõ `exit`<br>**Phiên 2** (chạy lại lệnh):<br>• *"Nhắc tôi nộp báo cáo, nhắc lúc mấy giờ?"* | • Khi khởi động in thông báo bỏ tool group `memory` (không đăng ký `remember`/`recall`).<br>• Trace in `[skipped] MemoryLong disabled`.<br>• Phiên 1 không ghi được vào bảng `memories`; sang Phiên 2 Agent **quên sạch** và phải hỏi lại giờ nhắc. |
| **3** | **Bỏ toàn bộ Tools**<br>`uv run python -m agent_demo.main --tools=none` | • *"Liệt kê các việc đang quá hạn và tính giúp tôi (17 * 23) + 45."* | • Trace không gửi `tools` cho LLM, không có bước gọi `Tool.*` nào (`1 bước, final`).<br>• Agent không đọc được DB TODO (báo không có công cụ hoặc đoán) và tự nhẩm phép tính thay vì gọi `calculator`. |
| **4** | **Tắt Agent Loop (Single-shot)**<br>`uv run python -m agent_demo.main --loop=off` | • *"Liệt kê các việc đang quá hạn giúp tôi."* | • Gọi LLM đúng **1 lần**, LLM đề xuất `list_todos({'filter': 'overdue'})`.<br>• Trace in `[skipped] loop disabled`; kết thúc với `1 bước, single_shot` kèm `[chưa thực thi: --loop=off]`, không trả danh sách TODO thật. |
| **5** | **Giới hạn `max_steps` nhỏ**<br>`uv run python -m agent_demo.main --max-steps=2` | • *"Liệt kê mọi việc quá hạn, dời hết sang thứ Sáu tuần này, rồi xuất báo cáo ra `plan.md`."* | • Agent chỉ đi được 2 bước (vd `list_todos` rồi `update_todo` dang dở) rồi dừng sớm.<br>• `stop_reason = max_steps`, in *"Dừng: chạm giới hạn max_steps=2 mà chưa có câu trả lời cuối."*, chưa tạo được `./out/plan.md`. |
| **6** | **Bỏ Short-term Memory**<br>`uv run python -m agent_demo.main --memory-short=off` | **Trong cùng 1 phiên REPL:**<br>• Lượt 1: *"Thêm việc 'Mua sữa tươi' hạn ngày mai."*<br>• Lượt 2: *"Xoá việc đó đi giúp tôi."* | • Trace mỗi lượt in `[skipped] MemoryShort disabled`.<br>• Lượt 1 thêm todo thành công.<br>• Lượt 2 Agent **không hiểu "việc đó"** là gì (không có lịch sử lượt 1) nên hỏi lại hoặc phải tự gọi `list_todos` để đoán. |
| **7** | **Short-term Memory ngân sách nhỏ (Trim)**<br>`uv run python -m agent_demo.main --memory-short=on --memory-budget=120` | **Trong cùng 1 phiên REPL:**<br>• Lượt 1: *"Thêm việc 'Đặt vé máy bay Đà Nẵng' hạn 2026-12-30."*<br>• Lượt 2: *"Liệt kê tất cả công việc hiện có."*<br>• Lượt 3: *"Tính (123 * 456) + 789."*<br>• Lượt 4: *"Lượt đầu tiên tôi nhờ bạn thêm việc gì?"* | • Từ lượt 2–3, trace xuất hiện `Memory.trim` (`trimmed N messages`) — cắt trọn từng lượt cũ, **không** bị lỗi HTTP 400 do cắt ngang cặp `tool_use`/`tool_result`.<br>• Lượt 4 Agent không còn nhớ lượt 1 trong lịch sử chat (trừ khi tự gọi `list_todos`). |
| **8** | **Tắt World thật (FakeWorld in-memory)**<br>`uv run python -m agent_demo.main --world=off` | **Phiên 1:**<br>• *"Thêm việc 'Test RAM', nhớ rằng tôi thích cà phê đen, và xuất danh sách ra `fake.md`."*<br>→ gõ `/todos`, `/memories` rồi `exit`<br>**Phiên 2** (chạy lại lệnh):<br>• *"Liệt kê todo và tôi thích uống gì?"* | • Trace hiện `World.FakeMemory` và `LongMemory.FakeMemory`.<br>• Phiên 1: `/todos` và `/memories` thấy dữ liệu mới; `export_summary` báo `[in-memory only, --world=off]`, **không** tạo `./out/fake.md` và không sửa `todo.db`.<br>• Phiên 2: mất sạch dữ liệu vừa thêm, chỉ còn 4 todo mẫu ban đầu và memories rỗng. |
| **9** | **Chat thuần tối giản (Stateless LLM)**<br>`uv run python -m agent_demo.main --tools=none --loop=off --memory-short=off --memory-long=off` | **Trong cùng 1 phiên REPL:**<br>• Lượt 1: *"Tên tôi là Minh. Bây giờ là mấy giờ?"*<br>• Lượt 2: *"Tên tôi là gì?"* | • Không gọi `get_current_time` (không biết giờ hiện tại); trace báo skipped cả `MemoryShort` lẫn `MemoryLong`.<br>• Lượt 2 Agent trả lời **không biết tên** (chứng minh LLM hoàn toàn stateless khi tháo hết thành phần). |
| **10** | **Xử lý lỗi Tool & Bảo mật**<br>`uv run python -m agent_demo.main` *(full)* | **Lần lượt 3 lượt:**<br>• Lượt 1: *"Xoá công việc có ID 999 giúp tôi."*<br>• Lượt 2: *"Xuất tóm tắt ra file `../hack.md`."*<br>• Lượt 3: *"Dùng calculator tính `__import__('os').system('echo hi')`."* | • Agent **không crash** ở bất kỳ lượt nào; tool trả chuỗi `ERROR: ...` để LLM đọc và báo lại:<br>&nbsp;&nbsp;1. `ERROR: todo id 999 not found` → báo không tìm thấy ID 999.<br>&nbsp;&nbsp;2. Chặn path traversal, không ghi file ra ngoài `./out/`.<br>&nbsp;&nbsp;3. `calculator` (dùng `ast`) trả `ERROR: ValueError: unsupported expression`, không chạy lệnh hệ thống. |
