"""Held-out relevance probes: each asked as the agents ask today (keywords) and as a plain question.
They are never used to choose fixes in the self-learning loop (mekokit/learning.py)."""
from mekokit.learning import Probe

DP = "leancrew-corpus"
# datapacks whose real agent searches the self-learning loop works through
LEARN_DPS = ['leancrew-corpus']
PROBES = [
    Probe('What was the root cause of incident INC-3101, and how long did it last?', 'INC-3101 payments root cause duration follow-up owning team on-call', DP, 'INC-3101'),
    Probe('What was the root cause of incident INC-3102, and how long did it last?', 'INC-3102 payments root cause duration follow-up owning team on-call', DP, 'INC-3102'),
    Probe('What was the root cause of incident INC-3103, and how long did it last?', 'INC-3103 payments root cause duration follow-up owning team on-call', DP, 'INC-3103'),
    Probe('What was the root cause of incident INC-3104, and how long did it last?', 'INC-3104 payments root cause duration follow-up owning team on-call', DP, 'INC-3104'),
    Probe('What was the root cause of incident INC-3105, and how long did it last?', 'INC-3105 payments root cause duration follow-up owning team on-call', DP, 'INC-3105'),
    Probe('What was the root cause of incident INC-3106, and how long did it last?', 'INC-3106 payments root cause duration follow-up owning team on-call', DP, 'INC-3106'),
    Probe('What was the root cause of incident INC-3107, and how long did it last?', 'INC-3107 auth root cause duration follow-up owning team on-call', DP, 'INC-3107'),
    Probe('What was the root cause of incident INC-3108, and how long did it last?', 'INC-3108 auth root cause duration follow-up owning team on-call', DP, 'INC-3108'),
]
