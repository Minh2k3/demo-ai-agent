"""CLI: ráp các thành phần theo flag rồi chạy Agent."""
import sqlite3

from .agent import Agent
from .config import parse_args
from .llm.base import make_client
from .memory import ConversationMemory, LongMemory
from .tools import build_registry
from .world.db import TodoWorld

_REPL_HELP = """Các lệnh REPL (chạy trực tiếp, không gọi LLM):
  /help                      xem danh sách lệnh này
  /reset                     xoá short-term memory (lịch sử hội thoại)
  /todos [all|open|done|overdue]  xem danh sách todos
  /memories                  xem danh sách long-term memories
  /forget <id|all>           xoá 1 memory theo ID hoặc xoá toàn bộ memories
  /sql <câu lệnh SQL>        chạy trực tiếp SQL lên SQLite DB (SELECT/INSERT/UPDATE/DELETE/...)
  exit | quit                thoát"""


def build_agent(cfg) -> tuple[Agent, TodoWorld | None]:
    llm = make_client(cfg.provider)
    world = None
    if "todo" in cfg.tools:
        world = TodoWorld(db_path=cfg.db, persistent=cfg.world)
        world.seed_if_empty()
    memory = ConversationMemory(cfg.memory_budget) if cfg.memory_short else None  # None = short-term memory TẮT
    long_memory = LongMemory(cfg.db, persistent=cfg.world) if cfg.memory_long else None  # None = TẮT
    tools = cfg.tools
    if long_memory is None and "memory" in tools:
        print("(--memory-long=off: bỏ tool group 'memory', không đăng ký remember/recall)")
        tools = [t for t in tools if t != "memory"]
    agent = Agent(llm, tools=build_registry(tools, world=world, long_memory=long_memory), loop=cfg.loop,
                  max_steps=cfg.max_steps, memory=memory, long_memory=long_memory)
    return agent, world


def _run_sql(sql: str, cfg, world: TodoWorld | None, long_memory: LongMemory | None) -> None:
    if not sql:
        print("Cú pháp: /sql SELECT * FROM todos;")
        return
    conn = world.conn if world else (long_memory.conn if long_memory else None)
    owned = False
    if conn is None:
        conn = sqlite3.connect(cfg.db)
        conn.row_factory = sqlite3.Row
        owned = True
    try:
        cur = conn.execute(sql)
        if cur.description:
            cols = [d[0] for d in cur.description]
            rows = cur.fetchall()
            if not rows:
                print("(0 dòng)")
            else:
                print(" | ".join(cols))
                print("-" * max(20, len(" | ".join(cols))))
                for r in rows:
                    print(" | ".join(str(r[c]) for c in cols))
        else:
            conn.commit()
            print(f"OK (rowcount={cur.rowcount})")
    except sqlite3.Error as e:
        print(f"SQL ERROR: {e}")
    finally:
        if owned:
            conn.close()


def _handle_command(cmd: str, cfg, agent: Agent, world: TodoWorld | None) -> bool:
    """Xử lý lệnh bắt đầu bằng '/'. Trả True nếu đã xử lý."""
    if not cmd.startswith("/"):
        return False
    parts = cmd.split(maxsplit=1)
    name, arg = parts[0].lower(), (parts[1].strip() if len(parts) > 1 else "")

    if name == "/help":
        print(_REPL_HELP)
    elif name == "/reset":
        if agent.memory:
            agent.memory.clear()
        print("(đã xoá lịch sử hội thoại)")
    elif name == "/todos":
        if not world:
            print("(TodoWorld đang tắt — bật tool 'todo' hoặc dùng /sql SELECT * FROM todos)")
        else:
            print(world.list_todos(arg or "all"))
    elif name == "/memories":
        if not agent.long_memory:
            print("(Long-term memory đang tắt — dùng /sql SELECT * FROM memories)")
        else:
            rows = agent.long_memory.all()
            if not rows:
                print("(chưa có memory nào)")
            for r in rows:
                k = f" [{r['key']}]" if r["key"] else ""
                print(f"#{r['id']}{k}: {r['fact']}  ({r['created_at']})")
    elif name == "/forget":
        if not agent.long_memory:
            print("(Long-term memory đang tắt — dùng /sql DELETE FROM memories ...)")
        elif arg.lower() == "all":
            n = agent.long_memory.clear()
            print(f"(đã xoá toàn bộ {n} memories)")
        elif arg.isdigit():
            print(agent.long_memory.forget(int(arg)))
        else:
            print("Cú pháp: /forget <id> hoặc /forget all")
    elif name == "/sql":
        _run_sql(arg, cfg, world, agent.long_memory)
    else:
        print(f"Không có lệnh '{name}'. Gõ /help để xem danh sách lệnh.")
    return True


def main() -> None:
    cfg, question = parse_args()
    agent, world = build_agent(cfg)
    print(cfg.describe(agent.llm))

    def ask(q: str) -> None:
        res = agent.run(q)
        print(f"\nAssistant ({res.steps} bước, {res.stop_reason}): {res.answer}")

    if question:
        return ask(" ".join(question))
    print("(gõ 'exit' để thoát, '/help' để xem các lệnh DB & memory)")
    while True:
        try:
            q = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q or q.lower() in {"exit", "quit"}:
            break
        if _handle_command(q, cfg, agent, world):
            continue
        ask(q)


if __name__ == "__main__":
    main()
