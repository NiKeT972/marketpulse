"""Chat guardrail (fault F19). The retrieval chat agent is `app.agents.chat_agent`.

Questions that ask for buy/sell/hold calls, targets, timing or sizing get a fixed refusal and never
reach a model.
"""

from __future__ import annotations

import re

REFUSAL = (
    "I can't help with buy, sell or hold decisions, price targets, timing or position sizes. "
    "MarketPulse only reports events and the evidence behind them. "
    "Educational project. Not investment advice."
)

_ADVICE = re.compile(
    r"\b(should\s+i\s+(buy|sell|hold|invest|exit|enter|short|add|book)|"
    r"(buy|sell|hold|short)\s+(or|now|it|this|the|these|those|[A-Z]{3,})|"
    r"(is|are)\s+\w+\s+a\s+(good\s+)?(buy|sell)|good\s+(buy|investment|time\s+to\s+(buy|sell))|"
    r"price\s+target|target\s+price|stop[- ]?loss|entry\s+point|exit\s+point|"
    r"position\s+siz\w*|how\s+many\s+shares|how\s+much\s+(should|to)\s+invest|"
    r"will\s+\w+\s+(go\s+up|go\s+down|rise|fall)|multibagger|accumulate)\b",
    re.IGNORECASE,
)


def is_advice_request(question: str) -> bool:
    """True if the question asks for investment advice of any kind."""
    return bool(_ADVICE.search(question or ""))


def guard(question: str) -> str | None:
    """The fixed refusal if the question asks for advice, else None (let the chat graph answer)."""
    return REFUSAL if is_advice_request(question) else None
