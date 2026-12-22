"""REPL command router and interactive loop delegating state operations to AgentSession."""
import sqlite3
from typing import Callable

from ..core.types import VALID_LANGS, VALID_PEER_MODES, VALID_TOOL_POLICIES
from ..observability import colors
from ..runtime.peer_room import PeerRoom
from ..runtime.session import AgentSession

REPL_HELP = """Các lệnh REPL (chạy trực tiếp, không gọi LLM):
  /help                      xem danh sách lệnh này
  /lang [vi|en|auto]         xem hoặc đổi ngôn ngữ trả lời (tiếng Việt / tiếng Anh / tự động)
  /peers [off|verify|collab] xem hoặc bật/tắt chế độ 2 agent ngang hàng (PeerRoom)
  /policy [strict|descriptions_only|neutral] xem hoặc đổi chính sách phân cấp ACI tool vs bash
  /reset                     xoá short-term memory (lịch sử hội thoại)
  /todos [all|open|done|overdue]  xem danh sách todos
  /memories                  xem danh sách long-term memories
  /forget <id|all>           xoá 1 memory theo ID hoặc xoá toàn bộ memories
  /sql <câu lệnh SQL>        chạy trực tiếp SQL lên SQLite DB (SELECT/INSERT/UPDATE/DELETE/...)
  exit | quit                thoát"""


def _print_sql(sql: str, session: AgentSession) -> None:
    if not sql:
        print(colors.paint("Cú pháp: /sql SELECT * FROM todos;", colors.YELLOW))
        return
    try:
        res = session.run_sql(sql)
    except sqlite3.Error as e:
        print(colors.paint(f"SQL ERROR: {e}", colors.RED))
        return
    if isinstance(res, tuple):
        cols, rows = res
        if not rows:
            print(colors.paint("(0 dòng)", colors.DIM))
            return
        header = " | ".join(cols)
        print(colors.paint(header, colors.BOLD, colors.CYAN))
        print(colors.paint("-" * max(20, len(header)), colors.CYAN))
        for r in rows:
            print(" | ".join(str(r[c]) for c in cols))
    else:
        print(colors.paint(f"OK (rowcount={res})", colors.GREEN))


def handle_command(cmd: str, session: AgentSession) -> bool:
    """Xử lý lệnh bắt đầu bằng '/'. Trả True nếu đã xử lý."""
    if not cmd.startswith("/"):
        return False
    parts = cmd.split(maxsplit=1)
    name, arg = parts[0].lower(), (parts[1].strip() if len(parts) > 1 else "")

    if name == "/help":
        print(colors.paint(REPL_HELP, colors.DIM))
    elif name == "/lang":
        if not arg:
            print(colors.paint(f"Ngôn ngữ hiện tại: {session.lang} (chọn: {', '.join(VALID_LANGS)})", colors.DIM))
        else:
            try:
                new_lang = session.set_lang(arg)
                print(colors.paint(f"(đã đổi ngôn ngữ trả lời sang: {new_lang})", colors.GREEN))
            except ValueError as e:
                print(colors.paint(str(e), colors.RED))
    elif name == "/peers":
        if not arg:
            if isinstance(session.runner, PeerRoom):
                a_id = f"{session.runner.agent_a.llm.name}:{session.runner.agent_a.llm.model}"
                b_id = f"{session.runner.agent_b.llm.name}:{session.runner.agent_b.llm.model}"
                print(colors.paint(
                    f"Peers: ON (mode={session.runner.mode}, max_rounds={session.runner.max_rounds}, A={a_id}, B={b_id})",
                    colors.DIM,
                ))
            else:
                print(colors.paint(f"Peers: OFF (chọn: /peers off | {' | '.join(VALID_PEER_MODES)})", colors.DIM))
        else:
            try:
                status = session.set_peers(arg)
                if status == "off":
                    print(colors.paint("(đã tắt Peers — chuyển về chế độ 1 Agent)", colors.GREEN))
                else:
                    print(colors.paint(f"(đã bật Peers: mode={status}, max_rounds={session.cfg.max_rounds})", colors.GREEN))
            except ValueError as e:
                print(colors.paint(str(e), colors.RED))
    elif name == "/policy":
        if not arg:
            print(colors.paint(
                f"Tool policy hiện tại: {session.cfg.tool_policy} (chọn: {', '.join(VALID_TOOL_POLICIES)})",
                colors.DIM,
            ))
        else:
            try:
                new_pol = session.set_policy(arg)
                print(colors.paint(f"(đã đổi tool_policy sang: {new_pol})", colors.GREEN))
            except ValueError as e:
                print(colors.paint(str(e), colors.RED))
    elif name == "/reset":
        session.reset_memory()
        print(colors.paint("(đã xoá lịch sử hội thoại)", colors.MAGENTA))
    elif name == "/todos":
        if not session.world:
            print(colors.paint("(TodoWorld đang tắt — bật tool 'todo' hoặc dùng /sql SELECT * FROM todos)", colors.YELLOW))
        else:
            print(colors.paint(session.world.list_todos(arg or "all"), colors.CYAN))
    elif name == "/memories":
        if not session.long_memory:
            print(colors.paint("(Long-term memory đang tắt — dùng /sql SELECT * FROM memories)", colors.YELLOW))
        else:
            rows = session.long_memory.all()
            if not rows:
                print(colors.paint("(chưa có memory nào)", colors.DIM))
            for r in rows:
                k = f" [{r['key']}]" if r["key"] else ""
                head = colors.paint(f"#{r['id']}{k}:", colors.BOLD, colors.MAGENTA)
                ts = colors.paint(f"  ({r['created_at']})", colors.DIM)
                print(f"{head} {r['fact']}{ts}")
    elif name == "/forget":
        if not session.long_memory:
            print(colors.paint("(Long-term memory đang tắt — dùng /sql DELETE FROM memories ...)", colors.YELLOW))
        elif arg.lower() == "all":
            n = session.long_memory.clear()
            print(colors.paint(f"(đã xoá toàn bộ {n} memories)", colors.MAGENTA))
        elif arg.isdigit():
            print(colors.paint(session.long_memory.forget(int(arg)), colors.MAGENTA))
        else:
            print(colors.paint("Cú pháp: /forget <id> hoặc /forget all", colors.YELLOW))
    elif name == "/sql":
        _print_sql(arg, session)
    else:
        print(colors.paint(f"Không có lệnh '{name}'. Gõ /help để xem danh sách lệnh.", colors.RED))
    return True


def run_repl(session: AgentSession, ask_fn: Callable[[str], None]) -> None:
    print(colors.paint("(gõ 'exit' để thoát, '/help' để xem các lệnh DB & memory)", colors.DIM))
    prompt = colors.prompt_paint("\nYou: ", colors.BOLD)
    while True:
        try:
            q = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q or q.lower() in {"exit", "quit"}:
            break
        if handle_command(q, session):
            continue
        ask_fn(q)
