"""Conflict-aware, effective-date reasoning over structured memory."""
from dataclasses import asdict, dataclass
from datetime import date
from math import isfinite
import re
from uuid import uuid4


def parse_date(value):
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("Use YYYY-MM-DD dates.")
    result = date.fromisoformat(value)
    if result.isoformat() != value:
        raise ValueError("Use YYYY-MM-DD dates.")
    return result


def label(value, field):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 160:
        raise ValueError(f"{field} must be 1–160 characters.")
    return value.strip()


@dataclass(frozen=True)
class Claim:
    id: str
    entity: str
    attribute: str
    context: str
    value: str
    effective: str
    source: str
    confidence: float
    replaces: str | None = None
    depends_on: str | None = None

    @property
    def key(self):
        return tuple(getattr(self, part).casefold() for part in ('entity', 'attribute', 'context'))


class Mesh:
    def __init__(self, claims=()):
        self.claims = list(claims)
        self.index = {c.id: c for c in self.claims}
        self.ends = {c.replaces: c.effective for c in self.claims if c.replaces}

    def end_date(self, claim):
        return self.ends.get(claim.id)

    def active(self, c, as_of):
        end = self.end_date(c)
        return c.effective <= as_of and (end is None or as_of < end)

    def ingest(self, entity, attribute, context, value, effective, source, confidence,
               replaces=None, depends_on=None):
        fields = {
            name: label(content, name)
            for name, content in dict(entity=entity, attribute=attribute, context=context,
                                      value=value, source=source).items()
        }
        parse_date(effective)
        if isinstance(confidence, bool):
            raise ValueError("Confidence must be between 0 and 1.")
        try:
            confidence = float(confidence)
        except (TypeError, ValueError) as exc:
            raise ValueError("Confidence must be between 0 and 1.") from exc
        if not isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1.")
        replaces = replaces or None
        depends_on = depends_on or None
        for reference in (replaces, depends_on):
            if reference is not None and (not isinstance(reference, str) or reference not in self.index):
                raise ValueError("An evidence reference was not found.")
        claim = Claim(uuid4().hex[:12], **fields, effective=effective, confidence=confidence,
                      replaces=replaces, depends_on=depends_on)
        for old in self.claims:
            if (old.key, old.value.casefold(), old.source.casefold(), old.effective,
                old.replaces, old.depends_on, old.confidence) == (
                    claim.key, value.strip().casefold(), source.strip().casefold(), effective,
                    replaces, depends_on, confidence):
                return {"decision": "duplicate", "id": old.id}
        if replaces:
            old = self.index[replaces]
            if old.key != claim.key or claim.effective <= old.effective or self.end_date(old):
                raise ValueError("A revision must target an unrevised claim for the same entity, field and context and begin later.")
            if depends_on == replaces:
                raise ValueError("A replacement cannot depend on the claim it ends.")
        peers = [c for c in self.claims if c.key == claim.key and c.id != replaces
                 and (self.end_date(c) is None or self.end_date(c) > effective)]
        conflict = [c.id for c in peers if c.value.casefold() != claim.value.casefold()]
        if conflict:
            decision = "conflict_after_revision" if replaces else "conflict"
        elif replaces:
            decision = "revised"
        elif peers:
            decision = "corroborated"
        else:
            decision = "stored"
        self.claims.append(claim)
        self.index[claim.id] = claim
        if replaces:
            self.ends[replaces] = effective
        return {"decision": decision, "id": claim.id, "conflicts": conflict}

    def query(self, entity, attribute, context, as_of=None):
        as_of = as_of or date.today().isoformat()
        parse_date(as_of)
        key = tuple(label(v, name).casefold()
                    for v, name in zip((entity, attribute, context), ('entity', 'attribute', 'context')))
        relevant = [c for c in self.claims if c.key == key]
        active = [c for c in relevant if self.active(c, as_of)]

        def dependency_ok(c):
            while c.depends_on:
                c = self.index[c.depends_on]
                if not self.active(c, as_of):
                    return False
                # Be conservative: a disputed prerequisite cannot silently justify another claim.
                if any(p.key == c.key and self.active(p, as_of) and
                       p.value.casefold() != c.value.casefold() for p in self.claims):
                    return False
            return True

        supported = [c for c in active if dependency_ok(c)]
        values = {c.value.casefold() for c in supported}
        status, answer = 'unknown', None
        if len(values) > 1:
            status = 'conflict'
        elif len(values) == 1 and len(supported) != len(active):
            status = 'dependency_gap'
        elif supported:
            status = 'supported'
            answer = max(supported, key=lambda c: c.confidence).value
        elif active:
            status = 'dependency_gap'

        def detail(c):
            return asdict(c) | {"valid_until_exclusive": self.end_date(c),
                                "active": c in active, "dependency_ok": dependency_ok(c)}
        return {"status": status, "answer": answer, "as_of": as_of,
                "confidence": max((c.confidence for c in supported), default=None) if answer else None,
                "evidence": [detail(c) for c in sorted(relevant, key=lambda c: c.effective)]}

    def graph(self):
        edges = []
        for i, a in enumerate(self.claims):
            if a.replaces:
                edges.append({"from": a.id, "to": a.replaces, "relation": "revises"})
            if a.depends_on:
                edges.append({"from": a.id, "to": a.depends_on, "relation": "depends_on"})
            for b in self.claims[:i]:
                if a.key != b.key:
                    continue
                start = max(a.effective, b.effective)
                if self.active(a, start) and self.active(b, start):
                    edges.append({"from": a.id, "to": b.id, "relation":
                                  "corroborates" if a.value.casefold() == b.value.casefold() else "conflicts"})
        return {"nodes": [asdict(c) | {"valid_until_exclusive": self.end_date(c)} for c in self.claims],
                "edges": edges}


QUESTION = re.compile(
    r"What (?:is|was) (?:the )?(?P<attribute>.+?) for (?P<entity>.+?)"
    r" in (?P<context>.+?)(?: as of (?P<as_of>\d{4}-\d{2}-\d{2}))?\??",
    re.IGNORECASE,
)


def parse_question(text):
    """Translate just one documented sentence pattern; never invent missing fields."""
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 540:
        raise ValueError("Enter one question, up to 540 characters.")
    match = QUESTION.fullmatch(text.strip())
    if not match:
        raise ValueError("Use: What is [attribute] for [entity] in [context] as of YYYY-MM-DD?")
    result = match.groupdict()
    if result["as_of"]:
        parse_date(result["as_of"])
    if any(" as of " in part.casefold() or "?" in part for part in
           (result["attribute"], result["entity"], result["context"])):
        raise ValueError("Use one question and a date in YYYY-MM-DD format.")
    return {k: label(v, k) for k, v in result.items() if v is not None}


CASES = [
    ("Current", "Harbor Helpdesk", "return window", "UK web", "2026-12-03", "supported", "30 days"),
    ("Historical", "Harbor Helpdesk", "return window", "UK web", "2026-11-10", "supported", "14 days"),
    ("Contradiction", "Harbor Helpdesk", "collection method", "UK web", "2026-12-03", "conflict", None),
]


def seed_demo():
    m = Mesh()
    def add(attribute, context, value, effective, source, confidence=.9, **links):
        return m.ingest("Harbor Helpdesk", attribute, context, value, effective, source, confidence, **links)["id"]
    old = add("return window", "UK web", "14 days", "2026-10-01", "Synthetic handbook v1")
    new = add("return window", "UK web", "30 days", "2026-11-21", "Synthetic revision R-114", .95, replaces=old)
    add("return window", "Marketplace", "21 days", "2026-10-01", "Synthetic marketplace SOP", .85)
    add("refund reminder", "UK web", "Send at day 25", "2026-11-21", "Synthetic workflow W-25", .82, depends_on=new)
    add("collection method", "UK web", "Courier pickup", "2026-11-22", "Synthetic team note A", .82)
    add("collection method", "UK web", "Drop-off", "2026-11-23", "Synthetic team note B", .79)
    return m
