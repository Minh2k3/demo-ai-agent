"""AgentConfig: gom các cấu hình bật/tắt thành phần (CLI > config.toml > env > mặc định)."""
import argparse
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .agent import VALID_LANGS, normalize_lang

DEFAULT_CONFIG_FILE = "config.toml"


def _onoff(v) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).lower() in {"on", "true", "1", "yes"}


def _parse_color(v) -> str:
    if isinstance(v, bool):
        return "auto" if v else "off"
    s = str(v).strip().lower()
    if s in {"off", "false", "0", "no", "never"}:
        return "off"
    if s in {"on", "true", "1", "yes", "always"}:
        return "on"
    return "auto"


def _parse_tools(v) -> list[str]:
    if isinstance(v, list):
        return [str(t).strip() for t in v if str(t).strip() and str(t).strip() != "none"]
    return [t.strip() for t in str(v).split(",") if t.strip() and t.strip() != "none"]


def _load_toml(path: str | None) -> tuple[dict, str | None]:
    explicit = path is not None
    target = Path(path or DEFAULT_CONFIG_FILE)
    if not target.exists():
        if explicit:
            raise FileNotFoundError(f"Không tìm thấy file config: {target}")
        return {}, None
    with target.open("rb") as f:
        return tomllib.load(f), str(target)


@dataclass
class AgentConfig:
    provider: str | None = None
    tools: list[str] = field(default_factory=list)  # [] = Tools TẮT
    loop: bool = True
    max_steps: int = 8
    world: bool = True
    db: str = "todo.db"
    memory_short: bool = True
    memory_budget: int = 4000  # token ước lượng
    memory_long: bool = False
    lang: str = "vi"
    trace: bool = True
    color: str = "auto"
    config_source: str | None = None

    def describe(self, llm) -> str:
        t = ",".join(self.tools) if self.tools else "OFF"
        w = f"sqlite({self.db})" if self.world else "OFF(in-memory)"
        ms = f"on(budget={self.memory_budget}tok)" if self.memory_short else "OFF"
        src = f" [{self.config_source}]" if self.config_source else ""
        ml = f"on({self.db})" if self.memory_long else "OFF"
        return (f"Components{src}: LLM={llm.name}:{llm.model} | Tools=[{t}] | "
                f"Loop={'on(max_steps=%d)' % self.max_steps if self.loop else 'OFF'} | World={w} | "
                f"MemShort={ms} | MemLong={ml} | Lang={self.lang}")


def parse_args(argv: list[str] | None = None) -> tuple[AgentConfig, list[str]]:
    ap = argparse.ArgumentParser(prog="agent_demo.main")
    ap.add_argument("question", nargs="*", help="câu hỏi (bỏ trống = REPL)")
    ap.add_argument("--config", default=None, help=f"file config TOML (mặc định tự đọc {DEFAULT_CONFIG_FILE} nếu có)")
    ap.add_argument("--provider", default=None, help="anthropic|gemini|ollama")
    ap.add_argument("--tools", default=None, help="none | calc,time,todo,...")
    ap.add_argument("--loop", default=None, help="on|off")
    ap.add_argument("--max-steps", type=int, default=None)
    ap.add_argument("--world", default=None, help="on (SQLite thật) | off (FakeWorld in-memory)")
    ap.add_argument("--db", default=None, help="đường dẫn file SQLite")
    ap.add_argument("--memory-short", default=None, help="on|off: giữ lịch sử giữa các lượt REPL")
    ap.add_argument("--memory-budget", type=int, default=None, help="ngưỡng token ước lượng trước khi trim")
    ap.add_argument("--memory-long", default=None, help="on|off: nạp facts + tool remember/recall")
    ap.add_argument("--lang", default=None, choices=VALID_LANGS, help="vi|en|auto: ngôn ngữ trả lời")
    ap.add_argument("--trace", default=None, help="on|off: in trace log")
    ap.add_argument("--color", default=None, choices=("auto", "on", "off"), help="auto|on|off: tô màu REPL & trace")
    a = ap.parse_args(argv)

    file_cfg, src = _load_toml(a.config)

    def pick(cli_val, key: str, env_key: str, default):
        if cli_val is not None:
            return cli_val
        if key in file_cfg and file_cfg[key] != "":
            return file_cfg[key]
        if env_key in os.environ and os.environ[env_key] != "":
            return os.environ[env_key]
        return default

    provider = pick(a.provider, "provider", "LLM_PROVIDER", None)
    tools = _parse_tools(pick(a.tools, "tools", "TOOLS", []))
    loop = _onoff(pick(a.loop, "loop", "LOOP", True))
    max_steps = int(pick(a.max_steps, "max_steps", "MAX_STEPS", 8))
    world = _onoff(pick(a.world, "world", "WORLD", True))
    db = str(pick(a.db, "db", "DB_PATH", "todo.db"))
    memory_short = _onoff(pick(a.memory_short, "memory_short", "MEMORY_SHORT", True))
    memory_budget = int(pick(a.memory_budget, "memory_budget", "MEMORY_BUDGET", 4000))
    memory_long = _onoff(pick(a.memory_long, "memory_long", "MEMORY_LONG", False))
    lang = normalize_lang(str(pick(a.lang, "lang", "AGENT_LANG", "vi")))
    trace = _onoff(pick(a.trace, "trace", "TRACE", True))
    color = _parse_color(pick(a.color, "color", "COLOR", "auto"))

    os.environ["TRACE"] = "1" if trace else "0"
    if color == "off":
        os.environ["COLOR"] = "0"
    elif color == "on":
        os.environ["COLOR"] = "1"

    cfg = AgentConfig(
        provider=provider, tools=tools, loop=loop, max_steps=max_steps,
        world=world, db=db, memory_short=memory_short, memory_budget=memory_budget,
        memory_long=memory_long, lang=lang, trace=trace, color=color, config_source=src,
    )
    return cfg, a.question
