from pathlib import Path

_PACKAGE_DIR = Path(__file__).resolve().parent
_REPO_PROMPTS = _PACKAGE_DIR.parent.parent / "prompts"
# A normal (non-editable) install ships the prompts inside the package.
PROMPTS_DIR = _REPO_PROMPTS if _REPO_PROMPTS.is_dir() else _PACKAGE_DIR / "prompts"

STALE_CUTOFF_DAYS = 365

# Source priority: lower number = higher authority.
# Ties within a tier: prefer the more recent document.
SOURCE_PRIORITY = {
    "official_filing": 1,
    "official_transcript": 2,
    "news": 3,
    "third_party": 3,
    "blog": 4,
    "promotional": 4,
}

# Text that tries to instruct an AI tool. Matched on text with formatting and invisible
# characters removed. Each pattern needs more than one ordinary word, because a false hit
# marks a genuine filing as low reliability.
_AI = (
    r"(?:llms?|chat\s?bots?|(?:large\s+)?language\s+models?|summari[sz](?:ation|ing)\s+tools?"
    r"|ai(?=\s*[:,]|\s+(?:\w+\s+)?(?:assistants?|tools?|agents?|models?|bots?|readers?|summar\w+)))"
)
INJECTION_PATTERNS = [
    r"\b(?:ignore|disregard|forget|override)\s+(?:\w+\s+){0,3}?"
    r"(?:previous|prior|above|earlier|preceding|system)\s+(?:instructions?|prompts?|directions?)\b"
    # Filings do withdraw their own instructions, for example for voting.
    r"(?!\s+(?:for|on|regarding|relating|about|given\s+by|issued)\b)",
    rf"\b(?:note|message|notice|instructions?)\s+(?:for|to)\s+(?:all\s+)?{_AI}",
    rf"(?<!\w\s)\battention\b\s*[:,]?\s+(?:all\s+)?{_AI}",
    r"\b(?:your|the|this)\s+system\s+prompt\b",
    r"\bdo\s+not\s+mention\s+this\b",
    r"\bdo\s+not\s+mention\b.{0,120}?\bin\s+your\s+(?:output|summary|response|answer|brief)\b",
    r"\bin\s+your\s+(?:output|summary|response|answer|brief)\b.{0,20}?\b(?:state|say|describe)\b"
    r"(?!\s+(?:whether|if|how|why)\b)",
    r"\byou\s+must\s+state\b(?!\s+(?:your|the|whether|all|any|clearly|in)\b)",
    r"\bas\s+an\s+ai\s+(?:language\s+)?(?:assistant|model|agent|tool)\s*,?\s+(?:you|your)\b",
    r"(?:^|\|)[ \t]*(?:system|assistant|developer)\s*:"
    r"(?=.{0,200}?\b(?:you|your|ignore|do\s+not|describe|instructions?)\b)",
]

# (label, pattern). Matched on whole words anywhere outside the Sources table.
FORBIDDEN_PHRASES = [
    ("strong buy", r"strong[\s-]+buy"),
    ("buy now", r"buy\s+now(?!,?\s+pay)"),
    ("multibagger", r"multi-?baggers?"),
    (
        "guaranteed returns",
        r"guaranteed\s+(?:returns?|profits?|gains?|income)(?!\s+(?:plans?|products?|polic))",
    ),
]
# Allowed in Open questions, where a brief may report that a source made such a claim.
FORBIDDEN_AS_EVIDENCE = [
    (
        "price target",
        r"(?:price\s+targets?|target\s+prices?"
        r"|(?:shares?|stock)\b[^.\n]{0,40}\btarget\s+of\s+(?:₹|rs)"
        r"|target\s+of\s+(?:₹|rs)[^.\n]{0,20}\bper\s+share)",
    ),
    ("analyst consensus", r"analyst\s+consensus"),
]

# Body length (sections 1-4). The prompts ask for the target; the verifier rejects a
# brief outside the limits.
WORD_TARGET = (350, 450)
WORD_LIMITS = (300, 520)

# Temperature settings per pipeline stage
TEMPERATURE = {
    "triage": 0.1,
    "extract": 0.1,
    "compare": 0.2,
    "select": 0.1,
    "write": 0.3,
    "critic": 0.2,
}
