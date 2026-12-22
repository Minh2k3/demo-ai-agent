"""CLI entrypoint: khởi tạo AgentSession theo config/flags rồi chạy one-shot hoặc REPL."""
from ..core.config import parse_args
from ..core.types import PeerTurn, RoomResult
from ..observability import colors
from ..runtime.session import AgentSession
from .repl import run_repl


def color_legend() -> str:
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


def print_peer_turn(turn: PeerTurn) -> None:
    speaker_color = colors.CYAN if turn.speaker == "AgentA" else colors.MAGENTA
    badge = colors.paint(" [AGREE]", colors.BOLD, colors.GREEN) if turn.agreed else ""
    header = colors.paint(f"{turn.speaker} (lượt {turn.round}):", colors.BOLD, speaker_color)
    print(f"\n{header}{badge} {turn.text}")


def main(argv: list[str] | None = None) -> None:
    cfg, question = parse_args(argv)
    with AgentSession(cfg, on_turn=print_peer_turn) as session:
        print(colors.paint(session.describe(), colors.DIM))
        if colors.enabled():
            print(color_legend())

        def ask(q: str) -> None:
            res = session.run(q)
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
            ask(" ".join(question))
            return
        run_repl(session, ask)


if __name__ == "__main__":
    main()
