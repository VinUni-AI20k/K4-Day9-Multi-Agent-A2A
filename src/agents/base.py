"""
src/agents/base.py
Base agent class for domain agents.
"""

from typing import Tuple, Any
from src.contracts import OrderBundle, Handoff


class BaseAgent:
    def __init__(self, agent_name: str):
        self.agent_name = agent_name

    def run(self, bundle: OrderBundle, question: str = "") -> Tuple[Any, Handoff]:
        """
        Runs the agent logic on the given OrderBundle.
        Must be overridden by subclasses.
        Returns (payload, handoff).
        """
        raise NotImplementedError("Subclasses must implement run()")
