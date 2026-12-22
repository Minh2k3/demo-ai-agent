"""Built-in pure tools (calculator, get_current_time) with no external world side effects."""
import ast
import operator
from datetime import datetime

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.FloorDiv: operator.floordiv,
}


def _eval(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    raise ValueError("unsupported expression")


def calculator(expression: str) -> str:
    """Evaluate a basic arithmetic expression, e.g. '(17*23)+5'.

    Args:
        expression: math expression containing only numbers and + - * / ** % //
    """
    return str(_eval(ast.parse(expression, mode="eval").body))


def get_current_time() -> str:
    """Get the current local date and time in ISO format."""
    return datetime.now().isoformat(timespec="seconds")


BUILTIN = {"calc": calculator, "time": get_current_time}
