from typing import Literal
from pydantic import BaseModel, Field, ConfigDict


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ProjectInput(Contract):
    name: str = Field(min_length=2, max_length=160)
    question: str = Field(default='', max_length=3000)


class Budget(Contract):
    max_calls: int = Field(default=60, ge=5, le=100)
    max_strong_calls: int = Field(default=12, ge=1, le=20)
    max_tokens: int = Field(default=200000, ge=5000, le=500000)
    deadline_seconds: int = Field(default=1200, ge=60, le=3600)


class RunInput(Contract):
    objective: str = Field(min_length=10, max_length=3000)
    budget: Budget = Field(default_factory=Budget)


class Action(Contract):
    action: Literal['cancel', 'resume', 'approve', 'reject']
    artifact_id: str | None = None


class Task(Contract):
    id: str
    capability: Literal['discovery', 'extraction', 'challenge', 'review', 'compose']
    query: str
    depends_on: list[str] = Field(default_factory=list)
    success: str


class InvestigationPlan(Contract):
    queries: list[str] = Field(min_length=1, max_length=3)
    tasks: list[Task] = Field(min_length=1, max_length=12)


class ExtractedClaim(Contract):
    statement: str = Field(min_length=10, max_length=1500)
    evidence_id: str
    quote: str = Field(min_length=10, max_length=1500)
    category: Literal['method', 'finding', 'limitation', 'dataset']


class Extraction(Contract):
    claims: list[ExtractedClaim] = Field(max_length=20)


class Gap(Contract):
    title: str
    description: str
    claim_ids: list[str] = Field(min_length=1)
    counter_query: str
    limitation: str


class GapSet(Contract):
    gaps: list[Gap] = Field(max_length=3)


class Judgment(Contract):
    verdict: Literal['supported', 'contradicted', 'insufficient']
    explanation: str
    evidence_ids: list[str]


class Critique(Contract):
    verdict: Literal['accept_with_limits', 'revise', 'insufficient']
    summary: str
    objections: list[str]


class Experiment(Contract):
    hypothesis: str
    datasets: list[str]
    baselines: list[str]
    metrics: list[str]
    protocol: list[str]
    compute: str
    unresolved: list[str]
