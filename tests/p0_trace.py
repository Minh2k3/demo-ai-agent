"""Phase 0: python -m tests.p0_trace"""
from agent_demo.observability import trace as t

t.log("A", "B", {"x": 1}, {"y": 2}, 3)


@t.traced("Main", "add")
def add(a, b):
    return a + b


assert add(1, 2) == 3
print("P0 OK")
