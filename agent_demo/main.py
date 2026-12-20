"""CLI: ráp các thành phần theo flag rồi chạy Agent."""
import sqlite3

from . import colors
from .agent import VALID_LANGS, Agent
from .config import parse_args
from .llm.base import make_client
from .memory import ConversationMemory, LongMemory
from .tools import build_registry
from .world.db import TodoWorld

_REPL_HELP = """Các lệnh REPL (chạy trực tiếp, không gọi LLM):
  /help                      xem danh sách lệnh này
  /lang [vi|en|auto]         xem hoặc đổi ngôn ngữ trả lời (tiếng Việt / tiếng Anh / tự động)
  /reset                     xoá short-term memory (lịch sử hội thoại)
  /todos [all|open|done|overdue]  xem danh sách todos
  /memories                  xem danh sách long-term memories
  /forget <id|all>           xoá 1 memory theo ID hoặc xoá toàn bộ memories
  /sql <câu lệnh SQL>        chạy trực tiếp SQL lên SQLite DB (SELECT/INSERT/UPDATE/DELETE/...)
  exit | quit                thoát"""


def _color_legend() -> str:
    items = [
        colors.paint("LLM", colors.BOLD, colors.YELLOW),
        colors.paint("Tool", colors.BOLD, colors.BLUE),
        colors.paint("Memory", colors.BOLD, colors.MAGENTA),
        colors.paint("World/DB", colors.BOLD, colors.CYAN),
        colors.paint("Assistant", colors.BOLD, colors.GREEN),
        colors.paint("Error", colors.BOLD, colors.RED),
        colors.paint("Skipped", colors.GRAY),
    ]
    return colors.paint("Colors: ", colors.DIM) + colors.paint(" | ", colors.DIM).join(items)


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
        print(colors.paint("(--memory-long=off: bỏ tool group 'memory', không đăng ký remember/recall)", colors.YELLOW))
        tools = [t for t in tools if t != "memory"]
    agent = Agent(llm, tools=build_registry(tools, world=world, long_memory=long_memory), loop=cfg.loop,
                  max_steps=cfg.max_steps, memory=memory, long_memory=long_memory, lang=cfg.lang)
    return agent, world


def _run_sql(sql: str, cfg, world: TodoWorld | None, long_memory: LongMemory | None) -> None:
    if not sql:
        print(colors.paint("Cú pháp: /sql SELECT * FROM todos;", colors.YELLOW))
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
                print(colors.paint("(0 dòng)", colors.DIM))
            else:
                header = " | ".join(cols)
                print(colors.paint(header, colors.BOLD, colors.CYAN))
                print(colors.paint("-" * max(20, len(header)), colors.CYAN))
                for r in rows:
                    print(" | ".join(str(r[c]) for c in cols))
        else:
            conn.commit()
            print(colors.paint(f"OK (rowcount={cur.rowcount})", colors.GREEN))
    except sqlite3.Error as e:
        print(colors.paint(f"SQL ERROR: {e}", colors.RED))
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
        print(colors.paint(_REPL_HELP, colors.DIM))
    elif name == "/lang":
        if not arg:
            print(colors.paint(f"Ngôn ngữ hiện tại: {agent.lang} (chọn: {', '.join(VALID_LANGS)})", colors.DIM))
        else:
            try:
                new_lang = agent.set_lang(arg)
                cfg.lang = new_lang
                print(colors.paint(f"(đã đổi ngôn ngữ trả lời sang: {new_lang})", colors.GREEN))
            except ValueError as e:
                print(colors.paint(str(e), colors.RED))
    elif name == "/reset":
        if agent.memory:
            agent.memory.clear()
        print(colors.paint("(đã xoá lịch sử hội thoại)", colors.MAGENTA))
    elif name == "/todos":
        if not world:
            print(colors.paint("(TodoWorld đang tắt — bật tool 'todo' hoặc dùng /sql SELECT * FROM todos)", colors.YELLOW))
        else:
            print(colors.paint(world.list_todos(arg or "all"), colors.CYAN))
    elif name == "/memories":
        if not agent.long_memory:
            print(colors.paint("(Long-term memory đang tắt — dùng /sql SELECT * FROM memories)", colors.YELLOW))
        else:
            rows = agent.long_memory.all()
            if not rows:
                print(colors.paint("(chưa có memory nào)", colors.DIM))
            for r in rows:
                k = f" [{r['key']}]" if r["key"] else ""
                head = colors.paint(f"#{r['id']}{k}:", colors.BOLD, colors.MAGENTA)
                ts = colors.paint(f"  ({r['created_at']})", colors.DIM)
                print(f"{head} {r['fact']}{ts}")
    elif name == "/forget":
        if not agent.long_memory:
            print(colors.paint("(Long-term memory đang tắt — dùng /sql DELETE FROM memories ...)", colors.YELLOW))
        elif arg.lower() == "all":
            n = agent.long_memory.clear()
            print(colors.paint(f"(đã xoá toàn bộ {n} memories)", colors.MAGENTA))
        elif arg.isdigit():
            print(colors.paint(agent.long_memory.forget(int(arg)), colors.MAGENTA))
        else:
            print(colors.paint("Cú pháp: /forget <id> hoặc /forget all", colors.YELLOW))
    elif name == "/sql":
        _run_sql(arg, cfg, world, agent.long_memory)
    else:
        print(colors.paint(f"Không có lệnh '{name}'. Gõ /help để xem danh sách lệnh.", colors.RED))
    return True


def main() -> None:
    cfg, question = parse_args()
    agent, world = build_agent(cfg)
    print(colors.paint(cfg.describe(agent.llm), colors.DIM))
    if colors.enabled():
        print(_color_legend())

    def ask(q: str) -> None:
        res = agent.run(q)
        label_color = colors.GREEN if res.stop_reason == "final" else colors.YELLOW
        label = colors.paint(f"Assistant ({res.steps} bước, {res.stop_reason}):", colors.BOLD, label_color)
        print(f"\n{label} {res.answer}")

    if question:
        return ask(" ".join(question))
    print(colors.paint("(gõ 'exit' để thoát, '/help' để xem các lệnh DB & memory)", colors.DIM))
    prompt = colors.prompt_paint("\nYou: ", colors.BOLD)
    while True:
        try:
            q = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q or q.lower() in {"exit", "quit"}:
            break
        if _handle_command(q, cfg, agent, world):
            continue
        ask(q)


if __name__ == "__main__":
    main()
