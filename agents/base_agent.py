"""
Base Agent — abstract base class for all domain agents.
Provides tracing/logging infrastructure and a standard process() interface.
"""

from datetime import datetime, timezone
from itertools import count


_TRACE_SEQUENCE = count(1)


class BaseAgent:
    """Every agent inherits from this and implements process()."""

    def __init__(self, name, data_loader):
        self.name = name
        self.data_loader = data_loader
        self.trace_entries = []

    def process(self, context: dict) -> dict:
        """Process the given context and return results.
        Must be overridden by each domain agent.
        """
        raise NotImplementedError

    def log_action(self, case_id, action, details=None):
        """Append a trace entry for this agent action."""
        entry = {
            "case_id": case_id,
            "agent": self.name,
            "action": action,
            # A process-wide sequence is authoritative on platforms whose
            # wall clock returns the same timestamp for several fast actions.
            "sequence": next(_TRACE_SEQUENCE),
            # Microseconds preserve the real execution order when traces from
            # independent agents are merged on high-resolution platforms.
            "timestamp": datetime.now(timezone.utc).isoformat(
                timespec="microseconds"
            ).replace("+00:00", "Z"),
            "details": details or {}
        }
        self.trace_entries.append(entry)
        return entry

    def handoff(self, case_id, target_agent_name, payload_summary):
        """Record a handoff event from this agent to another."""
        self.log_action(case_id, f"handoff_to_{target_agent_name}", {
            "from": self.name,
            "to": target_agent_name,
            "payload_keys": list(payload_summary.keys()) if isinstance(payload_summary, dict) else str(payload_summary)
        })

    def get_trace(self):
        return list(self.trace_entries)

    def clear_trace(self):
        self.trace_entries = []
