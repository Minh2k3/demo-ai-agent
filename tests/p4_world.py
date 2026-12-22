"""Phase 4: Thế giới bên ngoài (SQLite + file export).

  python -m tests.p4_world            # THẬT với LLM_PROVIDER (dời todo quá hạn sang thứ Hai)
  python -m tests.p4_world --offline  # kiểm SQLite, lỗi ID không tồn tại, chặn path traversal, FakeWorld
"""
import sqlite3
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

from agent_demo.runtime.agent import Agent
from agent_demo.llm.base import LLMClient, LLMResponse, make_client
from agent_demo.tools import ToolCall, build_registry
from agent_demo.world.todo import TodoWorld


class ScriptedLLM(LLMClient):
    name = "scripted"

    def __init__(self, script):
        super().__init__("fake")
        self.script, self.i = script, 0

    def _call(self, messages, system, tools):
        r = self.script[min(self.i, len(self.script) - 1)]
        self.i += 1
        return r


def _next_monday() -> str:
    today = date.today()
    days = (7 - today.weekday()) % 7 or 7
    return (today + timedelta(days=days)).isoformat()


def offline():
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "todo.db"
        out_dir = Path(tmp) / "out"

        # 1) World ON (SQLite thật + file thật)
        w = TodoWorld(db_path=str(db), out_dir=str(out_dir), persistent=True)
        assert w.seed_if_empty() == 4
        assert "OVERDUE" in w.list_todos("overdue")
        assert "not found" in w.update_todo(99, due="2026-12-21")
        assert "not found" in w.delete_todo(99)
        assert "ERROR" in w.export_summary("../evil.md", "nope")

        # 2) Multi-step agent loop với ScriptedLLM: list -> update x2 -> export -> final
        reg = build_registry(["todo"], world=w)
        mon = _next_monday()
        tc = lambda i, n, a: LLMResponse("", [ToolCall(i, n, a)])
        llm = ScriptedLLM([
            tc("1", "list_todos", {"filter": "overdue"}),
            tc("2", "update_todo", {"todo_id": 1, "due": mon}),
            tc("3", "update_todo", {"todo_id": 2, "due": mon}),
            tc("4", "export_summary", {"filename": "weekly.md", "content": f"# Summary\nMoved #1,#2 -> {mon}"}),
            LLMResponse(f"Đã dời #1, #2 sang {mon} và xuất weekly.md."),
        ])
        res = Agent(llm, reg, loop=True, max_steps=8).run("Dời việc quá hạn sang thứ Hai rồi xuất tóm tắt")
        assert res.stop_reason == "final" and res.steps == 5, res
        assert (out_dir / "weekly.md").exists()
        w.close()

        # Kiểm chứng trực tiếp trong SQLite file trên đĩa
        rows = sqlite3.connect(db).execute("SELECT id, due FROM todos WHERE id IN (1, 2) ORDER BY id").fetchall()
        assert rows == [(1, mon), (2, mon)], rows

        # 3) World OFF (FakeWorld in-memory: không tạo file DB hay file export)
        fake_db = Path(tmp) / "should_not_exist.db"
        fake_out = Path(tmp) / "fake_out"
        fw = TodoWorld(db_path=str(fake_db), out_dir=str(fake_out), persistent=False)
        fw.seed_if_empty()
        out = fw.export_summary("test.md", "hello")
        assert "in-memory only" in out
        assert not fake_db.exists() and not fake_out.exists()
        fw.close()

    print("\nP4 offline OK")


def real():
    db = Path("p4_demo.db")
    if db.exists():
        db.unlink()
    w = TodoWorld(db_path=str(db), out_dir="out", persistent=True)
    w.seed_if_empty()
    print("=== DB trước khi chạy ===")
    print(w.list_todos("all"))

    reg = build_registry(["todo"], world=w)
    llm = make_client()
    mon = _next_monday()
    prompt = f"Hãy liệt kê các việc đang quá hạn (overdue), dời hạn của từng việc quá hạn sang thứ Hai ({mon}), rồi tóm tắt ngắn gọn kết quả cho tôi."
    res = Agent(llm, reg, loop=True, max_steps=10).run(prompt)
    print(f"\n-> {res.steps} bước, {res.stop_reason}: {res.answer}")

    print("\n=== DB sau khi chạy ===")
    print(w.list_todos("all"))
    rows = w.conn.execute("SELECT id, due FROM todos WHERE id IN (1, 2) ORDER BY id").fetchall()
    w.close()
    assert res.stop_reason == "final", res
    assert any(r["due"] == mon for r in rows), f"Kỳ vọng ít nhất 1 việc quá hạn được dời sang {mon}, thực tế: {[dict(r) for r in rows]}"
    print("\nP4 OK")


if __name__ == "__main__":
    offline() if "--offline" in sys.argv else real()
