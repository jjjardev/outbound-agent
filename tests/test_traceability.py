"""AC traceability (spec 3.57/3.58, AC-58, D112/D116).

Every normative RULE in spec.md sections 1-5 and 9 must be covered by an AC
(an AC cites one of the rule's decision numbers) or carry the literal
`(manual)` token. AC lines in section 7 are coverage, not rules.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = (ROOT / "spec" / "spec.md").read_text(encoding="utf-8")

RULE_RE = re.compile(r"^\s*(?:\d+\.\d+\.|(?:- )?(?:G|NG|AC|PT|DC)-\d+\.)")
AC_RE = re.compile(r"^\s*- (AC-\d+)\. (.*)$")
CITE_RE = re.compile(r"\(D(\d+)\)")


def _unfenced(text):
    out, fence = [], None
    for lineno, ln in enumerate(text.splitlines(), 1):
        m = re.match(r"(`{3,}|~{3,})", ln.strip())
        if m:
            if fence is None:
                fence = m.group(1)
            elif m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        if not fence:
            out.append((lineno, ln))
    return out


def _parsed():
    rules, acs = [], []
    section = 0
    for lineno, ln in _unfenced(SPEC):
        m = re.match(r"^## (\d+)\.", ln)
        if m:
            section = int(m.group(1))
            continue
        ac = AC_RE.match(ln)
        if section == 7 and ac:
            acs.append((ac.group(1), {int(d) for d in CITE_RE.findall(ac.group(2))}))
            continue
        if section in (1, 2, 3, 4, 5, 9) and RULE_RE.match(ln):
            rules.append((lineno, ln.strip(), {int(d) for d in CITE_RE.findall(ln)},
                          "(manual)" in ln))
    return rules, acs


def test_the_parse_is_not_vacuous():
    rules, acs = _parsed()
    assert len(rules) > 50, f"only {len(rules)} rules parsed"
    assert len(acs) > 50, f"only {len(acs)} ACs parsed"
    assert any(m for _, _, _, m in rules), "no (manual) rule parsed"


def test_every_rule_is_covered_by_an_ac_or_manual():
    rules, acs = _parsed()
    ac_decisions = set()
    for _, decisions in acs:
        ac_decisions |= decisions
    uncovered = [
        f"line {lineno}: {text[:80]} (D{sorted(decisions)})"
        for lineno, text, decisions, manual in rules
        if not manual and not (decisions & ac_decisions)
    ]
    assert not uncovered, "uncovered normative rules:\n  " + "\n  ".join(uncovered)
