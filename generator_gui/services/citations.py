"""Cite-key generation and inline-citation resolution.

Why this module exists: the drafting agents never see the final reference
numbering, so they cannot emit ``[1]``/``[2]`` meaningfully -- anything numeric
they produce is invented. Instead they cite with a Pandoc-style marker,
``[@<cite_key>]``, where the key is handed to them alongside the retrieved text
(see ``rag_search.search_paper_chunks``). Export rewrites those markers into
``\\cite{...}``, which is the only thing that actually links ``main.tex`` to
``references.bib`` -- BibTeX prints nothing for an uncited entry.

Keys are generated here and nowhere else. The RAG layer, the BibTeX writer, the
LaTeX writer, and the editor's citation dropdown must all agree on them, or
every citation silently breaks.

Deliberately free of Django imports so it can be unit-tested standalone; the
functions duck-type any object exposing ``id``, ``title`` and ``arxiv_id``.
"""

import re

# The contract handed to the writer agent. It lives next to the parser that
# enforces it so the two cannot drift apart.
CITATION_INSTRUCTION = (
    "Cite every factual claim with the exact cite key shown in the retrieved "
    "context, written as [@cite_key] -- for example [@arxiv_2010_11929]. Group "
    "multiple sources as [@key_one; @key_two]. NEVER write numeric citations "
    "like [1] or [2]: they resolve to nothing and are reported as fabricated. "
    "If no retrieved chunk supports a claim, drop the claim."
)

# One marker -- "[@key]" -- or a group -- "[@key_one; @key_two]".
CITATION_MARKER_RE = re.compile(r"\[@([^\[\]]+)\]")

# Bare numeric brackets are what a model emits when it ignores the contract
# above. The number maps to nothing, so we cannot repair them; they get
# reported and left in the text where the user can see them.
NUMERIC_CITATION_RE = re.compile(r"\[\s*\d+(?:\s*[,;-]\s*\d+)*\s*\]")

_KEY_SEPARATOR_RE = re.compile(r"[;,]")


def build_cite_key(paper) -> str:
    """Returns the stable BibTeX cite key for a paper.

    Must stay deterministic: keys are embedded in section text at drafting time
    and resolved against the bibliography minutes-to-days later at export time.
    """
    arxiv_id = getattr(paper, "arxiv_id", None)
    if arxiv_id:
        return "arxiv_" + re.sub(r"[^a-zA-Z0-9]", "_", arxiv_id)

    words = (getattr(paper, "title", None) or "").split()
    first_word = re.sub(r"[^a-zA-Z0-9]", "", words[0].lower()) if words else ""
    return f"{first_word or 'paper'}_{paper.id}"


def build_citekey_map(papers) -> dict:
    """Maps paper id -> cite key for an iterable of papers."""
    mapping = {}
    used = set()

    for paper in papers:
        key = build_cite_key(paper)
        if key in used:
            # A duplicate key is a hard BibTeX error, not a cosmetic issue.
            key = f"{key}_{paper.id}"
        used.add(key)
        mapping[paper.id] = key

    return mapping


class CitationReport:
    """Accumulates citation health across every section of one export."""

    def __init__(self):
        self.cited_keys = set()       # keys that resolved to a real paper
        self.unknown_keys = set()     # keys the model invented
        self.numeric_markers = set()  # "[1]"-style markers we cannot resolve
        self.marker_count = 0         # total [@...] markers seen

    @property
    def ok(self) -> bool:
        return not self.unknown_keys and not self.numeric_markers

    def summary(self, total_papers: int = None) -> str:
        if total_papers is not None:
            bits = [f"{len(self.cited_keys)} of {total_papers} papers cited"]
        else:
            bits = [f"{len(self.cited_keys)} papers cited"]

        if self.unknown_keys:
            sample = ", ".join(sorted(self.unknown_keys)[:5])
            bits.append(f"{len(self.unknown_keys)} unknown cite key(s): {sample}")
        if self.numeric_markers:
            sample = ", ".join(sorted(self.numeric_markers)[:5])
            bits.append(f"{len(self.numeric_markers)} ungrounded numeric marker(s): {sample}")

        return "; ".join(bits)

    def as_dict(self, total_papers: int = None) -> dict:
        return {
            "ok": self.ok,
            "markers_found": self.marker_count,
            "papers_cited": len(self.cited_keys),
            "papers_total": total_papers,
            "unknown_keys": sorted(self.unknown_keys),
            "numeric_markers": sorted(self.numeric_markers),
            "summary": self.summary(total_papers),
        }


def resolve_citations(text: str, valid_keys, report: CitationReport = None) -> str:
    """Rewrites ``[@key]`` markers in ``text`` into LaTeX ``\\cite{key}``.

    ``valid_keys`` is the set of cite keys that exist in this project's
    bibliography. A marker naming anything else is a fabricated citation: it is
    recorded on ``report`` and left verbatim in the output, because deleting it
    would quietly strip a claim's only attribution and make the draft look
    sourced when it is not.
    """
    if not text:
        return ""

    # Case-insensitive lookup: models are inconsistent about key casing, and a
    # case mismatch is a formatting slip rather than a fabricated source.
    lookup = {key.lower(): key for key in valid_keys}
    report = report if report is not None else CitationReport()

    def _replace(match):
        report.marker_count += 1
        resolved = []

        for raw in _KEY_SEPARATOR_RE.split(match.group(1)):
            candidate = raw.strip().lstrip("@").strip()
            if not candidate:
                continue
            key = lookup.get(candidate.lower())
            if key:
                resolved.append(key)
                report.cited_keys.add(key)
            else:
                report.unknown_keys.add(candidate)

        if not resolved:
            return match.group(0)

        # dict.fromkeys de-duplicates while preserving order.
        return "\\cite{" + ",".join(dict.fromkeys(resolved)) + "}"

    resolved_text = CITATION_MARKER_RE.sub(_replace, text)
    report.numeric_markers.update(m.group(0) for m in NUMERIC_CITATION_RE.finditer(resolved_text))

    return resolved_text
