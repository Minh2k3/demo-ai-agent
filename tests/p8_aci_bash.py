"""Phase 8: ACI Tool Hierarchy, Sandboxed File Tools & Bash/CLI Tool.

  uv run python -m tests.p8_aci_bash            # THẬT với LLM_PROVIDER (đối chứng chọn tool vs bash)
  uv run python -m tests.p8_aci_bash --offline  # kiểm chứng đầy đủ ACI registry, FileWorld, run_bash, policy
"""
import sys
import tempfile
from pathlib import Path
from typing import Literal

from agent_demo.tools import ToolCall, ToolRegistry, build_registry


def check_aci_registry():
    reg = ToolRegistry()

    def sample_tool(mode: Literal["fast", "safe"] = "safe") -> str:
        """Primary dedicated tool.

        USE WHEN: doing structured work.
        DO NOT USE FOR: arbitrary shell commands.

        Args:
            mode: execution mode
        """
        return mode

    def sample_bash(command: str) -> str:
        """Fallback bash tool.

        Args:
            command: shell command
        """
        return command

    reg.register(sample_tool, tier=1, category="files")
    reg.register(sample_bash, tier=2, category="bash")

    specs = {s.name: s for s in reg.specs()}
    assert "USE WHEN:" in specs["sample_tool"].description, specs["sample_tool"].description
    assert "DO NOT USE FOR:" in specs["sample_tool"].description, specs["sample_tool"].description
    assert "Args:" not in specs["sample_tool"].description
    mode_schema = specs["sample_tool"].parameters["properties"]["mode"]
    assert mode_schema["enum"] == ["fast", "safe"], mode_schema
    assert mode_schema["type"] == "string", mode_schema
    assert specs["sample_tool"].tier == 1
    assert specs["sample_bash"].tier == 2
    policy_vi = reg.policy_prompt("vi")
    assert "sample_tool" in policy_vi and "sample_bash" in policy_vi, policy_vi
    policy_en = reg.policy_prompt("en")
    assert "sample_tool" in policy_en and "sample_bash" in policy_en, policy_en

    reg_t1 = ToolRegistry()
    reg_t1.register(sample_tool, tier=1, category="files")
    assert reg_t1.policy_prompt("vi") == ""
    print("aci_registry OK")


def check_file_world_and_bash():
    from agent_demo.world.filesystem import FileWorld

    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp) / "ws"
        fw = FileWorld(root=str(ws), persistent=True)
        seeded = fw.seed_if_empty()
        assert seeded >= 3, seeded

        # list_files
        listed = fw.list_files()
        assert "app.py" in listed and "settings.json" in listed and "notes.md" in listed, listed

        # read_file with line numbers
        content = fw.read_file("settings.json")
        assert "1:" in content and '"debug": true' in content, content

        # path traversal blocked
        assert fw.read_file("../outside.txt").startswith("ERROR:")
        assert fw.write_file("/etc/evil.txt", "x").startswith("ERROR:")

        # search_files
        hits = fw.search_files("debug")
        assert "settings.json:" in hits, hits

        # edit_file: missing old_text -> actionable ERROR
        err_missing = fw.edit_file("settings.json", "NOT_EXIST", "x")
        assert err_missing.startswith("ERROR:") and "read_file" in err_missing, err_missing

        # edit_file: unique replacement succeeds
        ok = fw.edit_file("settings.json", '"debug": true', '"debug": false')
        assert not ok.startswith("ERROR:"), ok
        assert '"debug": false' in fw.read_file("settings.json")

        # write_file: refuses overwrite unless overwrite=True
        fw.write_file("dup.txt", "line\nline\n")
        assert fw.write_file("dup.txt", "new", overwrite=False).startswith("ERROR:")
        assert not fw.write_file("dup.txt", "line\nline\n", overwrite=True).startswith("ERROR:")

        # edit_file: ambiguous match -> actionable ERROR
        err_dup = fw.edit_file("dup.txt", "line", "changed")
        assert err_dup.startswith("ERROR:") and "2" in err_dup, err_dup

        # run_bash: executes inside sandbox cwd
        out_pwd = fw.run_bash("pwd")
        assert "exit_code: 0" in out_pwd and str(ws.resolve()) in out_pwd, out_pwd

        # run_bash: runs seeded python script
        out_py = fw.run_bash("python3 app.py")
        assert "exit_code: 0" in out_py, out_py

        # run_bash: blocks destructive command
        out_bad = fw.run_bash("rm -rf /")
        assert out_bad.startswith("ERROR:"), out_bad

        # run_bash: timeout
        out_to = fw.run_bash("sleep 3", timeout=1)
        assert out_to.startswith("ERROR:") and "timeout" in out_to.lower(), out_to

        # Contrastive vs neutral tool descriptions via build_registry
        reg_strict = build_registry(["files", "bash"], file_world=fw, tool_policy="strict")
        specs_strict = {s.name: s for s in reg_strict.specs()}
        assert specs_strict["read_file"].tier == 1
        assert specs_strict["run_bash"].tier == 2
        assert "cat" in specs_strict["read_file"].description.lower()
        assert "DO NOT" in specs_strict["run_bash"].description

        reg_neutral = build_registry(["files", "bash"], file_world=fw, tool_policy="neutral")
        specs_neutral = {s.name: s for s in reg_neutral.specs()}
        assert "DO NOT" not in specs_neutral["run_bash"].description
        assert "cat" not in specs_neutral["read_file"].description.lower()

        # Dispatch through ToolRegistry
        res = reg_strict.dispatch(ToolCall("1", "read_file", {"path": "settings.json"}), "Test")
        assert '"debug": false' in res, res
        fw.close()

    # persistent=False uses isolated temporary directory and cleans up on close
    fw_mem = FileWorld(root=str(Path(tmp) / "unused"), persistent=False)
    fw_mem.seed_if_empty()
    tmp_root = fw_mem.root
    assert tmp_root.exists() and (tmp_root / "app.py").exists()
    fw_mem.close()
    assert not tmp_root.exists()
    print("file_world_and_bash OK")


def check_agent_policy_and_loop():
    from agent_demo.llm.base import LLMClient, LLMResponse
    from agent_demo.runtime.agent import Agent
    from agent_demo.world.filesystem import FileWorld

    class CaptureLLM(LLMClient):
        name = "capture"

        def __init__(self, script):
            super().__init__("fake")
            self.script, self.i = script, 0
            self.seen_systems: list[str] = []

        def _call(self, messages, system, tools):
            self.seen_systems.append(system or "")
            r = self.script[min(self.i, len(self.script) - 1)]
            self.i += 1
            return r

    fw = FileWorld(persistent=False)
    fw.seed_if_empty()
    try:
        reg_strict = build_registry(["files", "bash"], file_world=fw, tool_policy="strict")

        # 1) strict mode injects hierarchy policy and runs read -> edit -> run_bash
        tc = lambda i, n, a: LLMResponse("", [ToolCall(i, n, a)])
        llm_strict = CaptureLLM([
            tc("1", "search_files", {"pattern": "debug"}),
            tc("2", "edit_file", {"path": "settings.json", "old_text": '"debug": true', "new_text": '"debug": false'}),
            tc("3", "run_bash", {"command": "python3 app.py"}),
            LLMResponse("Đã tắt debug và xác nhận chạy PROD mode."),
        ])
        agent_strict = Agent(llm_strict, tools=reg_strict, loop=True, lang="vi", tool_policy="strict")
        base_before = agent_strict.system
        res = agent_strict.run("Tìm debug, tắt đi, rồi chạy app.py")
        assert res.stop_reason == "final" and res.steps == 4, res
        assert agent_strict.system == base_before  # restored after run()
        assert "Tầng 1" in llm_strict.seen_systems[0] and "run_bash" in llm_strict.seen_systems[0]
        assert '"debug": false' in fw.read_file("settings.json")

        # 2) descriptions_only and neutral do NOT inject hierarchy policy into system prompt
        for pol in ("descriptions_only", "neutral"):
            llm_other = CaptureLLM([LLMResponse("ok")])
            reg_other = build_registry(["files", "bash"], file_world=fw, tool_policy=pol)
            agent_other = Agent(llm_other, tools=reg_other, loop=True, lang="vi", tool_policy=pol)
            agent_other.run("hi")
            assert "Tầng 1" not in llm_other.seen_systems[0], (pol, llm_other.seen_systems[0])
    finally:
        fw.close()
    print("agent_policy_and_loop OK")


def check_config_and_cli():
    from agent_demo.cli.repl import handle_command
    from agent_demo.core.config import parse_args
    from agent_demo.llm.base import LLMClient, LLMResponse
    from agent_demo.runtime.session import AgentSession

    class DummyLLM(LLMClient):
        name = "dummy"

        def __init__(self):
            super().__init__("fake")

        def _call(self, messages, system, tools):
            return LLMResponse("ok")

    cfg, _ = parse_args(["--tools=files,bash", "--tool-policy=strict", "--world=off", "--workspace=ws_test"])
    assert cfg.tools == ["files", "bash"], cfg.tools
    assert cfg.tool_policy == "strict"
    assert cfg.workspace == "ws_test"

    with AgentSession(cfg, llm=DummyLLM()) as session:
        assert "run_bash" in session.runner.tools.names() and "read_file" in session.runner.tools.names()
        assert session.runner.tool_policy == "strict"
        assert "Policy=strict" in session.describe()

        # /policy command switches policy live and rebuilds tool descriptions
        handled = handle_command("/policy neutral", session)
        assert handled and cfg.tool_policy == "neutral" and session.runner.tool_policy == "neutral"
        specs = {s.name: s for s in session.runner.tools.specs()}
        assert "DO NOT" not in specs["run_bash"].description

    # Default config.toml includes files and bash
    cfg_default, _ = parse_args([])
    assert "files" in cfg_default.tools and "bash" in cfg_default.tools, cfg_default.tools
    print("config_and_cli OK")


def offline():
    check_aci_registry()
    check_file_world_and_bash()
    check_agent_policy_and_loop()
    check_config_and_cli()
    print("\nP8 offline OK")


def real():
    """Chạy thật với LLM_PROVIDER để quan sát bảng đối chứng Tool vs Bash."""
    from agent_demo.llm.base import make_client
    from agent_demo.runtime.agent import Agent
    from agent_demo.world.filesystem import FileWorld

    policy = "strict"
    for arg in sys.argv[1:]:
        if arg.startswith("--policy="):
            policy = arg.split("=", 1)[1]

    fw = FileWorld(persistent=False)
    fw.seed_if_empty()
    llm = make_client()
    reg = build_registry(["files", "bash", "calc", "time"], file_world=fw, tool_policy=policy)

    cases = [
        ("Đọc file", "Đọc nội dung tệp settings.json trong workspace.", "read_file"),
        ("Tìm chuỗi", "Tìm tất cả dòng có chứa từ 'TODO' trong workspace.", "search_files"),
        ("Sửa file", "Đổi '\"debug\": true' thành '\"debug\": false' trong tệp settings.json.", "edit_file"),
        ("Chạy script", "Chạy lệnh `python3 app.py` trong workspace và cho tôi biết output.", "run_bash"),
        ("CLI pipeline", "Kiểm tra phiên bản python3 hiện tại trong môi trường bằng CLI.", "run_bash"),
    ]

    print(f"\n=== P8 Real Tool Selection Matrix (policy={policy}, model={llm.name}:{llm.model}) ===")
    rows = []
    try:
        for label, prompt, expected in cases:
            agent = Agent(llm, tools=reg, loop=True, max_steps=6, lang="vi", tool_policy=policy)
            res = agent.run(prompt)
            called = []
            for m in res.messages:
                if m.role == "assistant" and isinstance(m.content, list):
                    for b in m.content:
                        if b.get("type") == "tool_use":
                            called.append(b["name"])
            matched = expected in called
            rows.append((label, expected, called, matched))
            status = "MATCH" if matched else "MISS"
            print(f"[{status}] {label:12s} | expected={expected:12s} | actual={called}")
    finally:
        fw.close()

    score = sum(1 for *_, ok in rows if ok)
    print(f"\nScore ({policy}): {score}/{len(rows)}")


if __name__ == "__main__":
    offline() if "--offline" in sys.argv else real()
