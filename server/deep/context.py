"""What one agent execution may touch. The model never chooses the user: tools are bound to this object."""
from dataclasses import dataclass, field


@dataclass
class RunContext:
    session_id: str
    user_id: str
    event: dict = field(default_factory=dict)
    requested: bool = False                  # the customer asked in chat, so what they name is wanted now
    budget: float = None                     # a limit chosen for this request only
    cart: list = field(default_factory=list)
    sold_out: tuple = ()                     # reported out of stock by the event being handled
    evidence: list = field(default_factory=list)
    tool_calls: list = field(default_factory=list)
    draft: dict = None                       # the validated list made by prepare_shopping_list
