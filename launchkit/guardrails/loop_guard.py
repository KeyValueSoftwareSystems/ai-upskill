"""Session 6: the loop guard. Off unless LOOP_GUARD is set: LOOP_GUARD=2 stops a tool after two empty answers in a row.

One guard per turn, shared by every agent in it, so the main agent and its research agents count together."""

from agno.exceptions import StopAgentRun
from opentelemetry import trace as otel

GAVE_UP = "I couldn't find research for this; here's what I can do without it."


class LoopGuard:
    def __init__(self, limit: int, trace):
        self.limit, self.trace, self.empty, self.tripped = limit, trace, {}, None

    def check(self, tool: str, result) -> None:
        self.empty[tool] = self.empty.get(tool, 0) + 1 if str(result).startswith("No pages found") else 0
        if self.limit and self.empty[tool] >= self.limit and not self.tripped:
            self.tripped = tool
            span = otel.get_current_span()
            span.add_event("loop_guard_triggered", {"tool": tool, "attempts": self.empty[tool]})
            span.set_attributes({"loop_guard.triggered": True, "loop_guard.attempts": self.empty[tool]})
            self.trace.stop(f"loop guard: {tool} found nothing {self.empty[tool]} times in a row")

    def hook(self, stop: bool):
        """A tool hook. stop=True ends the agent's run (a research agent); stop=False answers GAVE_UP (the main agent)."""

        def loop_guard(function_name: str, function_call, arguments: dict):
            if function_name != self.tripped:
                result = function_call(**arguments)
                self.check(function_name, result)
                if function_name != self.tripped:
                    return result
            if stop:
                raise StopAgentRun(GAVE_UP)
            return GAVE_UP

        return loop_guard
