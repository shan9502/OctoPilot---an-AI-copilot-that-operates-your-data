"""Concise, containerized terminal logging and observability for the agent execution flow.

Tracks the complete lifecycle:
  Request → Routing → Model Decisions → Tool/Skill Selection → Agent Loop → Validation → Execution → Completion

Formats events as structured, single-line terminal logs suitable for real-time
monitoring in containerized environments (Docker/K8s/CLI) and ready for OpenTelemetry export.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from app.logging import get_logger

# Context-local trace id allowing implicit trace propagation across async & sync boundaries
current_trace_id: ContextVar[str] = ContextVar("current_trace_id", default="local")

logger = get_logger("agent.flow")


def summarize_payload(text: str | None, max_length: int = 48) -> str:
    """Summarize text into a concise, single-line representation without sensitive leaks."""
    if not text:
        return ""
    cleaned = " ".join(str(text).strip().split())
    if len(cleaned) <= max_length:
        return cleaned
    return cleaned[: max_length - 3] + "..."


@dataclass
class AgentEvent:
    """A single structured lifecycle event."""

    category: str
    trace_id: str
    event: str
    attributes: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)
    level: str = "INFO"

    def to_log_line(self) -> str:
        """Format event as a concise, structured terminal log line."""
        badge = f"[{self.category.upper()}]"
        # Align badges neatly up to 12 characters (e.g. '[TRANSITION] ')
        badge_formatted = f"{badge:<12}"

        parts = [badge_formatted, f"trace_id={self.trace_id}", f"event={self.event}"]

        for k, v in self.attributes.items():
            if v is None:
                continue
            if isinstance(v, bool):
                val_str = str(v)
            elif isinstance(v, float):
                val_str = f"{v:.1f}"
            elif isinstance(v, int):
                val_str = str(v)
            elif isinstance(v, (list, tuple, set)):
                val_str = str(list(v))
            else:
                s = str(v).strip()
                if " " in s or "=" in s or '"' in s:
                    escaped = s.replace('"', '\\"')
                    val_str = f'"{escaped}"'
                else:
                    val_str = s
            parts.append(f"{k}={val_str}")

        return " ".join(parts)

    def to_otel_record(self) -> dict[str, Any]:
        """Convert to standard OpenTelemetry LogRecord representation."""
        return {
            "timestamp": self.timestamp,
            "trace_id": self.trace_id,
            "severity_text": self.level,
            "body": self.to_log_line(),
            "attributes": {
                "event.category": self.category,
                "event.name": self.event,
                **self.attributes,
            },
        }


class AgentObserver:
    """Central lifecycle observer and real-time terminal logger for the agent."""

    def __init__(self, max_history: int = 500) -> None:
        self._history: deque[AgentEvent] = deque(maxlen=max_history)
        self._listeners: list[Callable[[AgentEvent], None]] = []

    def emit(
        self,
        category: str,
        event: str,
        *,
        trace_id: str | None = None,
        level: str = "INFO",
        **attributes: Any,
    ) -> AgentEvent:
        """Emit a structured event, output to terminal logs, and record in trace history."""
        resolved_trace = trace_id or current_trace_id.get() or "local"
        agent_event = AgentEvent(
            category=category,
            trace_id=resolved_trace,
            event=event,
            attributes=attributes,
            level=level.upper(),
        )

        log_line = agent_event.to_log_line()
        method_name = "warning" if level.lower() in ("warn", "warning") else level.lower()
        log_func = getattr(logger, method_name, logger.info)
        log_func(log_line)

        self._history.append(agent_event)

        for listener in self._listeners:
            try:
                listener(agent_event)
            except Exception as exc:
                logger.debug("Observer listener failed: %s", exc)

        return agent_event

    def add_listener(self, listener: Callable[[AgentEvent], None]) -> None:
        """Register an external listener or OpenTelemetry log exporter."""
        self._listeners.append(listener)

    def get_events(self, trace_id: str | None = None, limit: int = 100) -> list[AgentEvent]:
        """Retrieve recent events, optionally filtered by trace ID."""
        events = list(self._history)
        if trace_id:
            events = [e for e in events if e.trace_id == trace_id]
        return events[-limit:]

    def clear(self) -> None:
        """Clear recorded events history."""
        self._history.clear()

    # ── Convenience Lifecycle Logging Methods ─────────────────────────

    def log_request(
        self,
        *,
        connection_id: str,
        conversation_id: str | None = None,
        message: str = "",
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log incoming user request with summarized metadata."""
        return self.emit(
            "REQUEST",
            "received",
            trace_id=trace_id,
            conn_id=connection_id,
            conv_id=conversation_id,
            msg_len=len(message),
            summary=summarize_payload(message),
        )

    def log_routing(
        self,
        *,
        intent: str,
        complexity: str,
        risk: str,
        route: str,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log deterministic routing and risk policy classification."""
        return self.emit(
            "ROUTER",
            "decision",
            trace_id=trace_id,
            intent=intent,
            complexity=complexity,
            risk=risk,
            route=route,
        )

    def log_skills(
        self,
        *,
        skills: list[str],
        tools: list[str],
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log retrieved skills and active tools."""
        return self.emit(
            "SKILL",
            "selected",
            trace_id=trace_id,
            skills=skills,
            tools=tools,
        )

    def log_state(
        self,
        *,
        node: str,
        iteration: int = 1,
        trace_id: str | None = None,
        **details: Any,
    ) -> AgentEvent:
        """Log an agent loop state transition or node execution."""
        return self.emit(
            "STATE",
            "step",
            trace_id=trace_id,
            node=node,
            iter=iteration,
            **details,
        )

    def log_transition(
        self,
        *,
        from_node: str,
        to_node: str,
        reason: str | None = None,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log conditional edge routing decision in the agent graph."""
        return self.emit(
            "TRANSITION",
            "route",
            trace_id=trace_id,
            from_node=from_node,
            to_node=to_node,
            reason=reason,
        )

    def log_model_call(
        self,
        *,
        provider: str,
        model: str,
        call_type: str,
        latency_ms: float,
        status: str = "ok",
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        total_tokens: int | None = None,
        error: str | None = None,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log LLM selection and model execution outcome."""
        attrs: dict[str, Any] = {
            "provider": provider,
            "model": model,
            "type": call_type,
            "latency_ms": latency_ms,
            "status": status,
        }
        if total_tokens:
            attrs["tokens"] = total_tokens
        elif prompt_tokens is not None and completion_tokens is not None:
            attrs["tokens"] = prompt_tokens + completion_tokens
        if error:
            attrs["error"] = summarize_payload(error, max_length=40)

        level = "ERROR" if status == "error" else "INFO"
        return self.emit("MODEL", "call", trace_id=trace_id, level=level, **attrs)

    def log_tool(
        self,
        *,
        tool: str,
        action: str,
        target: str | None = None,
        duration_ms: float | None = None,
        status: str = "ok",
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log tool invocation and result."""
        attrs: dict[str, Any] = {"tool": tool, "action": action}
        if target:
            attrs["target"] = target
        if duration_ms is not None:
            attrs["duration_ms"] = duration_ms
        attrs["status"] = status
        return self.emit("TOOL", "execution", trace_id=trace_id, **attrs)

    def log_validation(
        self,
        *,
        valid: bool,
        operation: str | None = None,
        tables: list[str] | None = None,
        errors: list[str] | None = None,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log SQLGlot AST validation decisions."""
        attrs: dict[str, Any] = {"valid": valid}
        if operation:
            attrs["op"] = operation
        if tables:
            attrs["tables"] = tables
        if errors:
            attrs["errors"] = [summarize_payload(e, 30) for e in errors]

        level = "WARN" if not valid else "INFO"
        return self.emit("VALIDATOR", "decision", trace_id=trace_id, level=level, **attrs)

    def log_repair(
        self,
        *,
        attempt: int,
        max_attempts: int,
        errors: list[str] | None = None,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log bounded SQL validation repair attempt."""
        attrs: dict[str, Any] = {
            "repair_attempt": f"{attempt}/{max_attempts}",
            "attempt": attempt,
            "max_attempts": max_attempts,
        }
        if errors:
            attrs["errors"] = [summarize_payload(e, 40) for e in errors]
        return self.emit("REPAIR", "validation_failed", trace_id=trace_id, level="WARN", **attrs)


    def log_safety(
        self,
        *,
        operation: str,
        target_table: str,
        pre_read_count: int,
        dependent_count: int = 0,
        risk: str = "safe",
        is_safe: bool = True,
        blockers: list[str] | None = None,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log pre-write read-and-validate safety assessment."""
        attrs: dict[str, Any] = {
            "op": operation,
            "target": target_table,
            "pre_read": pre_read_count,
            "dependent_count": dependent_count,
            "risk": risk,
            "safe": is_safe,
        }
        if blockers:
            attrs["blocker"] = summarize_payload("; ".join(blockers), 40)

        level = "WARN" if not is_safe else "INFO"
        return self.emit("SAFETY", "assessment", trace_id=trace_id, level=level, **attrs)

    def log_database(
        self,
        *,
        connection_id: str,
        operation: str,
        target_table: str | None = None,
        rows_affected: int = 0,
        duration_ms: float = 0.0,
        status: str = "success",
        error: str | None = None,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log database execution and results."""
        attrs: dict[str, Any] = {
            "conn_id": connection_id,
            "op": operation,
            "rows_affected": rows_affected,
            "latency_ms": duration_ms,
            "status": status,
        }
        if target_table:
            attrs["target"] = target_table
        if error:
            attrs["error"] = summarize_payload(error, 40)

        level = "ERROR" if status != "success" else "INFO"
        return self.emit("DATABASE", "execute", trace_id=trace_id, level=level, **attrs)

    def log_raw_execution(
        self,
        *,
        connection_id: str,
        row_count: int,
        columns: list[str],
        raw_rows: list[dict[str, Any]] | None = None,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log raw execution output returned directly by connector before normalization."""
        sample_preview = summarize_payload(str(raw_rows[:2]) if raw_rows else "[]", 60)
        return self.emit(
            "RAW_EXEC",
            "result",
            trace_id=trace_id,
            conn_id=connection_id,
            cols=columns,
            row_count=row_count,
            sample=sample_preview,
        )

    def log_normalized_result(
        self,
        *,
        connection_id: str,
        row_count: int,
        columns: list[str],
        rows: list[dict[str, Any]] | None = None,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log normalized JSON-safe / LLM-safe execution result."""
        sample_preview = summarize_payload(str(rows[:2]) if rows else "[]", 60)
        return self.emit(
            "NORMALIZED",
            "result",
            trace_id=trace_id,
            conn_id=connection_id,
            cols=columns,
            row_count=row_count,
            sample=sample_preview,
        )

    def log_response_error(
        self,
        *,
        error_type: str,
        message: str,
        fallback_used: bool = True,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log LLM response generation failure separately from database or tool errors."""
        return self.emit(
            "RESPONSE_ERR",
            "llm_failed",
            trace_id=trace_id,
            level="ERROR",
            error_type=error_type,
            msg=summarize_payload(message, 50),
            fallback_used=fallback_used,
        )

    def log_verification(
        self,
        *,
        operation: str,
        expected: int,
        actual: int,
        verified: bool,
        status: str = "success",
        error: str | None = None,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log post-execution verification outcome."""
        attrs: dict[str, Any] = {
            "op": operation,
            "expected": expected,
            "actual": actual,
            "verified": verified,
            "status": status,
        }
        if error:
            attrs["error"] = summarize_payload(error, 40)

        level = "WARN" if not verified else "INFO"
        return self.emit("VERIFY", "outcome", trace_id=trace_id, level=level, **attrs)

    def log_confirmation(
        self,
        *,
        approval_id: str,
        decision: str,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log human confirmation / approval decision."""
        return self.emit(
            "CONFIRM",
            "decision",
            trace_id=trace_id,
            approval_id=approval_id,
            decision=decision,
        )

    def log_retry(
        self,
        *,
        node: str,
        attempt: int,
        max_attempts: int,
        reason: str | None = None,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log agent or LLM retry attempts."""
        attrs: dict[str, Any] = {
            "node": node,
            "attempt": f"{attempt}/{max_attempts}",
        }
        if reason:
            attrs["reason"] = summarize_payload(reason, 36)
        return self.emit("RETRY", "attempt", trace_id=trace_id, level="WARN", **attrs)

    def log_error(
        self,
        *,
        node: str,
        error_type: str,
        message: str,
        trace_id: str | None = None,
    ) -> AgentEvent:
        """Log errors during agent execution."""
        return self.emit(
            "ERROR",
            "failure",
            trace_id=trace_id,
            level="ERROR",
            node=node,
            type=error_type,
            msg=summarize_payload(message, 40),
        )

    def log_status(
        self,
        *,
        status: str,
        duration_ms: float | None = None,
        trace_id: str | None = None,
        **details: Any,
    ) -> AgentEvent:
        """Log final agent lifecycle completion status."""
        attrs: dict[str, Any] = {"status": status}
        if duration_ms is not None:
            attrs["duration_ms"] = duration_ms
        attrs.update(details)
        level = "ERROR" if status == "failed" else "INFO"
        return self.emit("STATUS", "completed", trace_id=trace_id, level=level, **attrs)


# Global default observer instance
observer = AgentObserver()
