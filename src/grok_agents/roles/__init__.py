"""The desk. Five roles, each with a charter and a boundary.

Roles never call each other. They emit messages; funnel.route decides what runs
next. That is what makes the funnel readable and the handoff order enforceable.
"""

from .auditor import Auditor
from .base import BaseRole, Context, Role
from .flow import FlowAnalyst
from .reporter import Reporter
from .scout import Scout
from .social import SocialAnalyst

__all__ = [
    "Auditor",
    "BaseRole",
    "Context",
    "FlowAnalyst",
    "Reporter",
    "Role",
    "Scout",
    "SocialAnalyst",
]
