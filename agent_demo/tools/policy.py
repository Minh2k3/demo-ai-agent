"""ACI tool hierarchy policy: strict | descriptions_only | neutral."""
from ..core.types import VALID_TOOL_POLICIES, ToolSpec, normalize_tool_policy


def build_policy_prompt(specs: list[ToolSpec], lang: str = "vi") -> str:
    """Sinh khối quy tắc phân cấp công cụ khi registry có cả Tier 1 (chuyên dụng) và Tier 2 (fallback)."""
    tier1 = [s.name for s in specs if s.tier == 1]
    tier2 = [s.name for s in specs if s.tier >= 2]
    if not tier1 or not tier2:
        return ""
    t1_list = ", ".join(tier1)
    t2_list = ", ".join(tier2)
    if lang == "vi":
        return (
            "\n\nQuy tắc phân cấp sử dụng công cụ (BẮT BUỘC tuân theo):\n"
            f"- Tầng 1 — Công cụ chuyên dụng (ƯU TIÊN cho thao tác tệp & nghiệp vụ): {t1_list}.\n"
            "  Luôn dùng Tầng 1 cho: đọc tệp (`read_file`, KHÔNG dùng `cat`/`head`/`tail`), tìm dòng khớp chữ "
            "(`search_files`, KHÔNG dùng `grep`/`rg`), sửa/ghi tệp (`edit_file`/`write_file`, KHÔNG dùng `sed`/`awk`/`echo`), "
            "liệt kê tệp (`list_files`, KHÔNG dùng `ls`/`find`), tính toán (`calculator`), xem giờ (`get_current_time`), "
            "thao tác TODO (KHÔNG dùng `sqlite3`).\n"
            f"- Tầng 2 — Công cụ CLI tổng quát ({t2_list}):\n"
            "  ƯU TIÊN dùng Tầng 2 cho: (1) chạy script/test (`python3`, `unittest`), (2) kiểm tra môi trường/hệ thống, "
            "và (3) đếm chính xác, sắp xếp, thống kê tần suất hoặc tổng hợp dữ liệu trên log/CSV/nhiều tệp "
            "(`wc`, `grep -c`, `sort | uniq -c`, `awk`) — KHÔNG dùng `read_file` để tự đếm nhẩm bằng mắt."
        )
    return (
        "\n\nTool Selection Hierarchy (STRICTLY follow):\n"
        f"- Tier 1 — Dedicated tools (PREFERRED for file I/O & domain tasks): {t1_list}.\n"
        "  ALWAYS use Tier 1 for: reading files (`read_file`, NOT `cat`/`head`/`tail`), locating matching lines "
        "(`search_files`, NOT `grep`/`rg`), editing/writing files (`edit_file`/`write_file`, NOT `sed`/`awk`/`echo`), "
        "listing files (`list_files`, NOT `ls`/`find`), arithmetic (`calculator`), current time (`get_current_time`), "
        "and TODO operations (NOT `sqlite3`).\n"
        f"- Tier 2 — General CLI tools ({t2_list}):\n"
        "  PREFER Tier 2 for: (1) running scripts or tests (`python3`, `unittest`), (2) checking environment/system info, "
        "and (3) exact counting, sorting, frequency analysis, or data aggregation across logs, CSVs, or multiple files "
        "(`wc`, `grep -c`, `sort | uniq -c`, `awk`) — DO NOT use `read_file` to manually count or tally in your head."
    )


__all__ = ["VALID_TOOL_POLICIES", "build_policy_prompt", "normalize_tool_policy"]
