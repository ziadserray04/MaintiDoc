"""Façade de l'agent : lancer une demande, reprendre après la décision humaine, tracer l'exécution (MLflow)."""
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from langgraph.types import Command

from src.agent.config import Budgets, load_budgets
from src.agent.graph import Runtime, build_graph
from src.agent.tracking import Tracker, index_version
from src.schemas.agent import AgentOutput


@dataclass
class RunResult:
    thread_id: str
    output: AgentOutput | None
    interrupted: bool = False
    pending_draft: dict | None = None
    state: dict = field(default_factory=dict)
    latency_s: float = 0.0

    @property
    def tool_names(self) -> list[str]:
        return [c["tool"] for c in self.state.get("tool_calls", [])]


class Agent:
    def __init__(self, svc, backend, mcp_factory, budgets: Budgets | None = None, tracker: Tracker | None = None, use_llm_check: bool = False):
        self.rt = Runtime(svc=svc, backend=backend, mcp_factory=mcp_factory, budgets=budgets or load_budgets(), use_llm_check=use_llm_check)
        self.graph = build_graph(self.rt)
        self.tracker = tracker or Tracker(enabled=False)
        self._t: dict[str, float] = {}
        self._index = index_version(Path(svc.dir) / "chunks.jsonl")

    def _cfg(self, tid: str) -> dict:
        return {"configurable": {"thread_id": tid}}

    def _result(self, tid: str) -> RunResult:
        st = self.graph.get_state(self._cfg(tid))
        values, interrupted, pending = dict(st.values), bool(st.next), None
        if interrupted:
            for t in st.tasks:
                for i in getattr(t, "interrupts", ()):
                    pending = i.value.get("draft")
        out = AgentOutput.model_validate(values["output"]) if values.get("output") else None
        res = RunResult(tid, out, interrupted, pending, values, self._t.get(tid, 0.0))
        if not interrupted:
            self._log(res)
        return res

    def run(self, question: str, user_id: str, photo: bytes | None = None, thread_id: str | None = None) -> RunResult:
        tid = thread_id or uuid.uuid4().hex
        t0 = time.monotonic()
        self.graph.invoke({"question": question, "photo": photo, "user_id": user_id, "tool_calls": [], "errors": [], "mcp_calls": 0,
                           "model_calls": 0, "auto_seconds": 0.0, "approval_attempts": 0, "node_log": [], "prompts": {}}, self._cfg(tid))
        self._t[tid] = time.monotonic() - t0
        return self._result(tid)

    def resume(self, thread_id: str, approved: bool, draft: dict | None = None, token: str | None = None) -> RunResult:
        """Décision de l'humain : `draft` = contenu exact vu et approuvé, `token` = jeton produit par approve_draft (interface)."""
        t0 = time.monotonic()
        self.graph.invoke(Command(resume={"approved": approved, "draft": draft, "token": token}), self._cfg(thread_id))
        self._t[thread_id] = self._t.get(thread_id, 0.0) + (time.monotonic() - t0)
        return self._result(thread_id)

    def _log(self, r: RunResult) -> None:
        s = r.state
        self.tracker.log_run(
            name=(r.output.status if r.output else "erreur"),
            params={"backend": getattr(self.rt.backend, "name", "?"), "index": self._index,
                    "embedding": getattr(self.rt.svc.embedder, "name", type(self.rt.svc.embedder).__name__),
                    "error_exit": s.get("error_exit") or "", **{f"prompt_{k}": v for k, v in (s.get("prompts") or {}).items()}},
            metrics={"model_calls": s.get("model_calls", 0), "mcp_calls": s.get("mcp_calls", 0), "auto_seconds": s.get("auto_seconds", 0.0),
                     "latency_s": r.latency_s, "n_citations": len(r.output.citations) if r.output else 0},
            trace={"nodes": s.get("node_log", []), "tools": s.get("tool_calls", []), "status": r.output.status if r.output else None,
                   "citations": [c.model_dump() for c in r.output.citations] if r.output else [], "errors": s.get("errors", []),
                   "dropped_citations": s.get("dropped_citations", [])})


def export_graph_mermaid(agent: Agent) -> str:
    return agent.graph.get_graph().draw_mermaid()
