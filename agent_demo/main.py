"""CLI: ráp các thành phần theo flag rồi chạy Agent."""
import sqlite3

from . import colors
from .agent import VALID_LANGS, Agent
from .config import parse_args
from .llm.base import make_client
from .memory import ConversationMemory, LongMemory
from .peer_room import VALID_PEER_MODES, PeerRoom, PeerTurn, RoomResult
from .tools import VALID_TOOL_POLICIES, build_registry, normalize_tool_policy
from .world.db import TodoWorld
from .world.files import FileWorld

_REPL_HELP = """Các lệnh REPL (chạy trực tiếp, không gọi LLM):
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


def _print_peer_turn(turn: PeerTurn) -> None:
    speaker_color = colors.CYAN if turn.speaker == "AgentA" else colors.MAGENTA
    badge = colors.paint(" [AGREE]", colors.BOLD, colors.GREEN) if turn.agreed else ""
    header = colors.paint(f"{turn.speaker} (lượt {turn.round}):", colors.BOLD, speaker_color)
    print(f"\n{header}{badge} {turn.text}")


def build_agent(cfg, llm=None, peer_llm=None, world=None, memory=None, long_memory=None,
                file_world=None) -> tuple[Agent | PeerRoom, TodoWorld | None]:
    llm = llm or make_client(cfg.provider)
    if world is None and "todo" in cfg.tools:
        world = TodoWorld(db_path=cfg.db, persistent=cfg.world)
        world.seed_if_empty()
    if file_world is None and any(t in cfg.tools for t in ("files", "bash")):
        file_world = FileWorld(root=cfg.workspace, persistent=cfg.world)
        file_world.seed_if_empty()
    if memory is None and cfg.memory_short:
        memory = ConversationMemory(cfg.memory_budget)
    if long_memory is None and cfg.memory_long:
        long_memory = LongMemory(cfg.db, persistent=cfg.world)
    tools = cfg.tools
    if long_memory is None and "memory" in tools:
        print(colors.paint("(--memory-long=off: bỏ tool group 'memory', không đăng ký remember/recall)", colors.YELLOW))
        tools = [t for t in tools if t != "memory"]
    registry = build_registry(tools, world=world, long_memory=long_memory,
                              file_world=file_world, tool_policy=cfg.tool_policy)

    if not cfg.peers:
        agent = Agent(llm, tools=registry, loop=cfg.loop, max_steps=cfg.max_steps,
                      memory=memory, long_memory=long_memory, lang=cfg.lang,
                      tool_policy=cfg.tool_policy)
        agent.file_world = file_world
        return agent, world

    llm_b = peer_llm or (make_client(cfg.peer_provider) if cfg.peer_provider else llm)
    agent_a = Agent(llm, tools=registry, loop=cfg.loop, max_steps=cfg.max_steps,
                    memory=None, long_memory=long_memory, lang=cfg.lang, name="AgentA",
                    tool_policy=cfg.tool_policy)
    agent_b = Agent(llm_b, tools=registry, loop=cfg.loop, max_steps=cfg.max_steps,
                    memory=None, long_memory=long_memory, lang=cfg.lang, name="AgentB",
                    tool_policy=cfg.tool_policy)
    room = PeerRoom(agent_a, agent_b, mode=cfg.peer_mode, max_rounds=cfg.max_rounds,
                    memory=memory, lang=cfg.lang, on_turn=_print_peer_turn)
    room.file_world = file_world
    return room, world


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


def _handle_command(cmd: str, cfg, agent: Agent | PeerRoom, world: TodoWorld | None) -> tuple[bool, Agent | PeerRoom]:
    """Xử lý lệnh bắt đầu bằng '/'. Trả (handled, agent_hiện_tại)."""
    if not cmd.startswith("/"):
        return False, agent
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
    elif name == "/peers":
        if not arg:
            if isinstance(agent, PeerRoom):
                a_id = f"{agent.agent_a.llm.name}:{agent.agent_a.llm.model}"
                b_id = f"{agent.agent_b.llm.name}:{agent.agent_b.llm.model}"
                print(colors.paint(
                    f"Peers: ON (mode={agent.mode}, max_rounds={agent.max_rounds}, A={a_id}, B={b_id})",
                    colors.DIM,
                ))
            else:
                print(colors.paint(f"Peers: OFF (chọn: /peers off | {' | '.join(VALID_PEER_MODES)})", colors.DIM))
        elif arg.lower() == "off":
            cfg.peers = False
            agent, _ = build_agent(cfg, llm=agent.llm, world=world, memory=agent.memory,
                                   long_memory=agent.long_memory,
                                   file_world=getattr(agent, "file_world", None))
            print(colors.paint("(đã tắt Peers — chuyển về chế độ 1 Agent)", colors.GREEN))
        elif arg.lower() in VALID_PEER_MODES:
            cfg.peers = True
            cfg.peer_mode = arg.lower()
            if isinstance(agent, PeerRoom):
                agent.set_mode(cfg.peer_mode)
            else:
                agent, _ = build_agent(cfg, llm=agent.llm, world=world, memory=agent.memory,
                                       long_memory=agent.long_memory,
                                       file_world=getattr(agent, "file_world", None))
            print(colors.paint(f"(đã bật Peers: mode={cfg.peer_mode}, max_rounds={cfg.max_rounds})", colors.GREEN))
        else:
            print(colors.paint(f"Cú pháp: /peers off | {' | '.join(VALID_PEER_MODES)}", colors.RED))
    elif name == "/policy":
        if not arg:
            print(colors.paint(
                f"Tool policy hiện tại: {cfg.tool_policy} (chọn: {', '.join(VALID_TOOL_POLICIES)})",
                colors.DIM,
            ))
        else:
            try:
                cfg.tool_policy = normalize_tool_policy(arg)
                agent, _ = build_agent(cfg, llm=agent.llm, world=world, memory=agent.memory,
                                       long_memory=agent.long_memory,
                                       file_world=getattr(agent, "file_world", None))
                print(colors.paint(f"(đã đổi tool_policy sang: {cfg.tool_policy})", colors.GREEN))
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
    return True, agent


def main() -> None:
    cfg, question = parse_args()
    agent, world = build_agent(cfg)
    peer_llm = agent.agent_b.llm if isinstance(agent, PeerRoom) else None
    print(colors.paint(cfg.describe(agent.llm, peer_llm=peer_llm), colors.DIM))
    if colors.enabled():
        print(_color_legend())

    def ask(q: str) -> None:
        res = agent.run(q)
        if isinstance(res, RoomResult):
            label_color = colors.GREEN if res.stop_reason == "consensus" else colors.YELLOW
            label = colors.paint(
                f"Consensus ({len(res.turns)} lượt, {res.steps} bước, {res.stop_reason}):",
                colors.BOLD, label_color,
            )
        else:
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
        handled, agent = _handle_command(q, cfg, agent, world)
        if handled:
            continue
        ask(q)


if __name__ == "__main__":
    main()
