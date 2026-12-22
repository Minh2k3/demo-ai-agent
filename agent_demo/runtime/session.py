"""Deep module AgentSession: owns composition, reconfiguration, SQL access, and resource cleanup."""
import sqlite3
from typing import Callable

from ..core.config import AgentConfig
from ..core.types import (
    VALID_PEER_MODES,
    AgentResult,
    PeerTurn,
    RoomResult,
    normalize_lang,
    normalize_peer_mode,
    normalize_tool_policy,
)
from ..llm.base import LLMClient, make_client
from ..memory.long_term import LongMemory
from ..memory.short_term import ConversationMemory
from ..observability import colors, configure as configure_observability
from ..tools import build_registry
from ..world.filesystem import FileWorld
from ..world.sqlite import open_sqlite
from ..world.todo import TodoWorld
from .agent import Agent
from .peer_room import PeerRoom


class AgentSession:
    """Đóng gói toàn bộ vòng đời runtime (LLM, Worlds, Memory, Tools, Agent/PeerRoom) sau một interface gọn."""

    def __init__(
        self,
        cfg: AgentConfig,
        *,
        llm: LLMClient | None = None,
        peer_llm: LLMClient | None = None,
        world: TodoWorld | None = None,
        file_world: FileWorld | None = None,
        memory: ConversationMemory | None = None,
        long_memory: LongMemory | None = None,
        on_turn: Callable[[PeerTurn], None] | None = None,
        apply_observability: bool = True,
    ):
        self.cfg = cfg
        self.on_turn = on_turn
        if apply_observability:
            configure_observability(trace_enabled=cfg.trace, color_mode=cfg.color)

        self.llm = llm or make_client(cfg.provider)
        self._peer_llm_override = peer_llm
        self._shared_conn: sqlite3.Connection | None = None

        need_todo = world is None and "todo" in cfg.tools
        need_long_mem = long_memory is None and cfg.memory_long
        if need_todo and need_long_mem:
            self._shared_conn = open_sqlite(cfg.db, persistent=cfg.world)

        if world is None and "todo" in cfg.tools:
            world = TodoWorld(db_path=cfg.db, persistent=cfg.world, conn=self._shared_conn)
            world.seed_if_empty()
        self.world: TodoWorld | None = world

        if file_world is None and any(t in cfg.tools for t in ("files", "bash")):
            file_world = FileWorld(root=cfg.workspace, persistent=cfg.world)
            file_world.seed_if_empty()
        self.file_world: FileWorld | None = file_world

        if memory is None and cfg.memory_short:
            memory = ConversationMemory(cfg.memory_budget)
        self.memory: ConversationMemory | None = memory

        if long_memory is None and cfg.memory_long:
            long_memory = LongMemory(cfg.db, persistent=cfg.world, conn=self._shared_conn)
        self.long_memory: LongMemory | None = long_memory

        self.runner: Agent | PeerRoom = self._build_runner()

    def _effective_tools(self) -> list[str]:
        tools = list(self.cfg.tools)
        if self.long_memory is None and "memory" in tools:
            print(colors.paint("(--memory-long=off: bỏ tool group 'memory', không đăng ký remember/recall)", colors.YELLOW))
            tools = [t for t in tools if t != "memory"]
        return tools

    def _resolve_peer_llm(self) -> LLMClient:
        if self._peer_llm_override is not None:
            return self._peer_llm_override
        if self.cfg.peer_provider:
            return make_client(self.cfg.peer_provider)
        return self.llm

    def _build_runner(self) -> Agent | PeerRoom:
        registry = build_registry(
            self._effective_tools(),
            world=self.world,
            long_memory=self.long_memory,
            file_world=self.file_world,
            tool_policy=self.cfg.tool_policy,
        )
        if not self.cfg.peers:
            return Agent(
                self.llm,
                tools=registry,
                loop=self.cfg.loop,
                max_steps=self.cfg.max_steps,
                memory=self.memory,
                long_memory=self.long_memory,
                lang=self.cfg.lang,
                tool_policy=self.cfg.tool_policy,
            )

        llm_b = self._resolve_peer_llm()
        agent_a = Agent(
            self.llm,
            tools=registry,
            loop=self.cfg.loop,
            max_steps=self.cfg.max_steps,
            memory=None,
            long_memory=self.long_memory,
            lang=self.cfg.lang,
            name="AgentA",
            tool_policy=self.cfg.tool_policy,
        )
        agent_b = Agent(
            llm_b,
            tools=registry,
            loop=self.cfg.loop,
            max_steps=self.cfg.max_steps,
            memory=None,
            long_memory=self.long_memory,
            lang=self.cfg.lang,
            name="AgentB",
            tool_policy=self.cfg.tool_policy,
        )
        return PeerRoom(
            agent_a,
            agent_b,
            mode=self.cfg.peer_mode,
            max_rounds=self.cfg.max_rounds,
            memory=self.memory,
            lang=self.cfg.lang,
            on_turn=self.on_turn,
        )

    @property
    def lang(self) -> str:
        return self.runner.lang

    @property
    def is_peers(self) -> bool:
        return isinstance(self.runner, PeerRoom)

    def run(self, user_input: str) -> AgentResult | RoomResult:
        return self.runner.run(user_input)

    def set_lang(self, lang: str) -> str:
        new_lang = normalize_lang(lang)
        self.cfg.lang = new_lang
        return self.runner.set_lang(new_lang)

    def set_peers(self, mode_or_off: str) -> str:
        arg = mode_or_off.strip().lower()
        if arg == "off":
            self.cfg.peers = False
            self.runner = self._build_runner()
            return "off"
        if arg not in VALID_PEER_MODES:
            raise ValueError(f"Cú pháp: /peers off | {' | '.join(VALID_PEER_MODES)}")
        self.cfg.peers = True
        self.cfg.peer_mode = normalize_peer_mode(arg)
        if isinstance(self.runner, PeerRoom):
            self.runner.set_mode(self.cfg.peer_mode)
        else:
            self.runner = self._build_runner()
        return self.cfg.peer_mode

    def set_policy(self, policy: str) -> str:
        self.cfg.tool_policy = normalize_tool_policy(policy)
        self.runner = self._build_runner()
        return self.cfg.tool_policy

    def reset_memory(self) -> None:
        if self.memory:
            self.memory.clear()

    def describe(self) -> str:
        peer_llm = self.runner.agent_b.llm if isinstance(self.runner, PeerRoom) else None
        return self.cfg.describe(self.llm, peer_llm=peer_llm)

    def run_sql(self, sql: str) -> tuple[list[str], list[sqlite3.Row]] | int:
        """Execute raw SQL against the active SQLite connection (or open cfg.db temporarily)."""
        conn = (
            self._shared_conn
            or (self.world.conn if self.world else None)
            or (self.long_memory.conn if self.long_memory else None)
        )
        owned = False
        if conn is None:
            conn = open_sqlite(self.cfg.db, persistent=True)
            owned = True
        try:
            cur = conn.execute(sql)
            if cur.description:
                cols = [d[0] for d in cur.description]
                return cols, cur.fetchall()
            conn.commit()
            return cur.rowcount
        finally:
            if owned:
                conn.close()

    def close(self) -> None:
        if self.file_world is not None:
            self.file_world.close()
        if self._shared_conn is not None:
            self._shared_conn.close()
            self._shared_conn = None
        else:
            if self.world is not None:
                self.world.close()
            if self.long_memory is not None:
                self.long_memory.close()

    def __enter__(self) -> "AgentSession":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
