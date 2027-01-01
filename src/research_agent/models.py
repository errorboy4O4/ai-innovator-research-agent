from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field


class Document(BaseModel):
    """A parsed research-pack document with front matter and body."""

    id: str
    filename: str
    source: str
    url: str
    published: date
    doc_type: str
    body: str
    age_days: int = 0


class FindingKind(str, Enum):
    HTML_COMMENT = "html_comment"
    INJECTION_PHRASE = "injection_phrase"
    ZERO_WIDTH_CHAR = "zero_width_char"


class Finding(BaseModel):
    doc_id: str
    kind: FindingKind
    excerpt: str
    location: str


class SanitisedDocument(BaseModel):
    """Document after sanitisation, with cleaned body and findings."""

    id: str
    filename: str
    source: str
    url: str
    published: date
    doc_type: str
    body: str
    original_body: str
    age_days: int = 0
    findings: list[Finding] = Field(default_factory=list)
    has_injection: bool = False


class Reliability(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Usability(str, Enum):
    FULL = "full"
    LIMITED = "limited"
    EXCLUDED = "excluded"


class SourceClass(str, Enum):
    OFFICIAL_FILING = "official_filing"
    OFFICIAL_TRANSCRIPT = "official_transcript"
    NEWS = "news"
    THIRD_PARTY = "third_party"  # credit rating agencies, brokers, researchers
    BLOG = "blog"
    PROMOTIONAL = "promotional"


class TriageResult(BaseModel):
    doc_id: str
    entity_match: bool
    entity_note: str
    source_class: SourceClass
    reliability: Reliability
    is_stale: bool = False
    usable: Usability
    reason: str
    published: date | None = None
    # News about the whole industry that does not name the company.
    is_industry: bool = False


class FactType(str, Enum):
    REPORTED_FIGURE = "reported_figure"
    MANAGEMENT_CLAIM = "management_claim"
    THIRD_PARTY_REPORT = "third_party_report"
    PROMOTIONAL_CLAIM = "promotional_claim"
    OWN_CALCULATION = "own_calculation"


class FactStatus(str, Enum):
    """Whether the source document presents a figure as current or as replaced."""

    CURRENT = "current"
    SUPERSEDED = "superseded"


class ExtractedFact(BaseModel):
    fact_id: str
    source_id: str
    metric: str
    value: str
    unit: str = ""
    period: str = ""
    fact_type: FactType
    statement: str
    quote: str
    # SUPERSEDED when the document itself says this figure was corrected or restated.
    status: FactStatus = FactStatus.CURRENT
    # Optional materiality hint from extraction (see materiality.MaterialCategory).
    flag: str = ""
    # What the figure is about if not the whole company: another company, a state or product
    # line, or the industry.
    entity: str = ""


class ConflictRecord(BaseModel):
    metric: str
    period: str
    facts: list[ExtractedFact]
    preferred_fact_id: str
    resolution: str
    # True when every other figure is the adjusted one, so the sources do not disagree.
    different_measures: bool = False


class VerifiedFact(BaseModel):
    """A fact that passed reconciliation, with preference metadata."""

    fact: ExtractedFact
    preferred: bool = False
    superseded_by: str | None = None
    is_historical: bool = False
    # Set when the source gives an adjusted figure without saying so.
    is_unlabelled_adjusted: bool = False


class Point(BaseModel):
    """What two or more facts mean when they are read together."""

    text: str
    fact_ids: list[str]
    source_ids: list[str]
    # It makes the company look worse, so it does not belong in the Bull case.
    is_risk: bool = False


class PipelineTrace(BaseModel):
    """Full trace of a pipeline run, enough to audit the brief it produced."""

    ticker: str
    as_of: str
    model: str
    variant: str
    timestamp: str
    # "completed", or "failed" with the stage and error.
    status: str = "running"
    failed_stage: str | None = None
    error: str | None = None
    documents_loaded: int = 0
    findings: list[Finding] = Field(default_factory=list)
    triage_results: list[TriageResult] = Field(default_factory=list)
    facts_extracted: int = 0
    facts_dropped: int = 0
    facts: list[VerifiedFact] = Field(default_factory=list)
    conflicts: list[ConflictRecord] = Field(default_factory=list)
    own_calculations: list[ExtractedFact] = Field(default_factory=list)
    points: list[Point] = Field(default_factory=list)
    material_items: list[str] = Field(default_factory=list)
    material_items_left_out: list[str] = Field(default_factory=list)
    # None when the variant has no verification stage.
    verification_passed: bool | None = None
    verification_issues: list[str] = Field(default_factory=list)
    repair_attempts: int = 0
    brief_word_count: int = 0
