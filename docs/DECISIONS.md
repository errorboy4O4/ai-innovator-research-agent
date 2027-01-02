# Design Decisions

## 1. No agent framework (LangChain, LangGraph, CrewAI)

**Alternatives considered:** LangChain with LCEL, LangGraph, CrewAI.

**Reason:** A plain Python pipeline is easier to explain, debug, and trust. Each stage
is a simple function call. Anyone can read the code top-to-bottom without
needing to understand a framework's abstractions. The pipeline has only 8 stages with
deterministic flow — no routing, branching, or agent loops that would justify a framework.

## 2. Writer never sees raw documents

**Alternatives considered:** Passing all documents to the writer, passing summaries.

**Reason:** The writer receives only the fact table, triage metadata and conflict
records. This is the main defence against prompt injection: the writer does not read
document bodies. Security findings reach it as a kind and a document ID only. (Until
26 Dec 2026 they also quoted up to 200 characters of the flagged text.) The writer is
also pushed to ground its claims in facts from the table, and the verifier checks that
the figures it uses are there. This is not a complete barrier: triage and extraction
read the sanitised text, and the quotes they return are passed on.

## 3. Quotes must be found in the source

**Alternatives considered:** Fuzzy matching, semantic similarity.

**Reason:** The extracted quote must appear in the source document as one unbroken
passage of whole words. Only case, spacing and punctuation style are normalised. The
fact's value must also appear in the quote, so a real quote with a changed figure is
rejected. A fact that fails is dropped and logged. The check is simple and
deterministic, but it cannot tell whether a genuine quote was given the wrong label or
period.

Facts without a figure, such as the date a lease ends or what a policy does not cover, are
asked for in a list of their own, before the figures. In one list the model favoured the
figures and skipped them. The alternatives were to let the writer read the documents, which
would give up the checks on every fact, or a second model call for each document.

## 4. Source priority encoded as data, not prose

**Alternatives considered:** Describing priority rules only in the prompt.

**Reason:** The priority table in `config.py` is a dictionary mapping source class
to numeric rank. This makes the reconciliation logic testable in plain Python without
an LLM. The prompt also describes the rule so the LLM understands it, but the code
enforces it. A correction filing is the one exception to rank and date: it replaces the
figure it corrects.

## 5. Separate system prompt file

**Alternatives considered:** Embedding the prompt in Python code.

**Reason:** The system prompt is the first thing to read to understand how the agent
behaves, so it has its own file. Keeping all prompts in `prompts/` also makes them
easy to version, compare between runs, and iterate on independently of the code.

## 6. Temperature choices

**Alternatives considered:** Default temperature for all calls.

**Reason:** Low temperature (0.1) for triage and extraction, where we want
literal, repeatable output. Low temperature reduces variation but does not remove it. Slightly higher (0.3) for the writer, where
some fluency variation is acceptable. The critic uses 0.2 to balance
thoroughness with consistency.

## 7. Attribution of management claims

**Alternatives considered:** Treating all sources equally.

**Reason:** Management statements are inherently self-serving. Guidance, forecasts,
and qualitative claims must be attributed ("management says") so the reader can
judge their reliability. The system prompt asks for this and the
critic checks it. Both are LLM steps, so it is not guaranteed.

## 8. Treatment of stale sources

**Alternatives considered:** Ignoring publication date entirely.

**Reason:** For current-state metrics (ownership, pledge, price), a source
older than 12 months is stale. Stale data is marked `historical` and never
preferred over a newer fact. This prevents misleading the reader with outdated
figures while still allowing historical context.

## 9. Treatment of wrong-entity documents

**Alternatives considered:** Including them with a caveat.

**Reason:** A document about "Sarvottam Cable Network" (a cable TV operator) is
not about "Sarvottam Cables Ltd" (a cable manufacturer). Including wrong-entity
data, even with a caveat, risks contaminating the brief. We exclude it entirely
and state the reason in the Sources table.

Since 1 Jan 2027 there is one exception. News about the whole industry, such as a new rule,
is used with caution even if it does not name the company. Code accepts it only if the
article is not about one company, and its figures are kept apart from the company's.

## 10. A separate step to compare facts

**Alternatives considered:** Asking the writer to compare facts itself; fixed rules in
code for each comparison.

**Reason:** The second blind evaluation showed that the writer listed facts without
saying what they meant together, although it had them all. One prompt for finding,
choosing and writing was too much for a small model, so finding the links is now its own
step. Code does all arithmetic, because the model gets it wrong. The model only chooses
facts and says what they mean, and a point is dropped if its figures are not in those
facts. The link itself is the model's judgement and is not checked. The step costs one
more model call, and the run goes on without it if it fails. The third blind evaluation
tested it together with the other fixes of that time, and did not show that they helped.

---

## 11. A second reading for what extraction left out

**Alternatives considered:** Only a better prompt; giving the writer the raw documents.

**Reason:** In the third blind evaluation, extraction returned the figures of a table row
but not the date beside them, and no facts from sentences without figures. The prompt now
asks for end dates and conditions in a list of their own, which finds most of them in the
first call, but not in every run. Code can see exactly which sentences and table rows no
fact quotes, and which dates no fact states, so the model is asked about those once more.
New facts pass the same checks as the others. The writer still never sees the documents
(section 2). The step costs up to one more model call per document, and the run goes on
without it if it fails. Blogs and promotional posts are not read again.

---

## 12. Rules and a model together choose what a brief must mention

**Alternatives considered:** More keywords; letting the model choose the whole list.

**Reason:** In the fourth blind evaluation the list held an almost unanimous vote, and not a
price cut or the age of the main furnace. Keywords cannot weigh importance, and each pack has
new kinds of fact that no keyword covers. A model alone could forget an auditor's resignation
or a tax demand, which rules catch. So rules keep those and drop routine
statements, and the model fills the free places. It returns only fact numbers, so it cannot
change a fact. This costs one more model call, and the run goes on without it if it fails.
In a first check on saved facts the model picked no routine statement, but it missed risks
that need two facts read together, and its picks can push out other items.
