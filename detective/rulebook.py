"""Rulebook retrieval, FR4. Section 7.3.

Two matchers, unioned and scored. Pure function, no I/O beyond the one JSON
load, so it is straightforward to unit test one case per rule.
"""
from __future__ import annotations

import json
import keyword
import re
from functools import lru_cache
from pathlib import Path

from detective.config import RULEBOOK_PATH
from detective.models import RuleMatch, RulebookEntry

_TOKEN_RE = re.compile(r"[a-zA-Z]+")

_STOPWORDS = {
    "self",
    "cls",
    "true",
    "false",
    "none",
    "and",
    "or",
    "not",
    "if",
    "else",
    "the",
    "a",
    "an",
    "is",
    "in",
}

# Small alias map: a concrete token implies a broader rule tag even if the
# literal tag string never appears in the code (section 7.3).
_TAG_ALIASES: dict[str, list[str]] = {
    "del": ["delete"],
    "pop": ["delete"],
    "remove": ["delete"],
    "open": ["io"],
    "read": ["io"],
    "write": ["io"],
    "eval": ["unsafe-call"],
    "exec": ["unsafe-call"],
    "pickle": ["unsafe-call"],
    "subprocess": ["unsafe-call"],
}


@lru_cache(maxsize=1)
def load_rulebook() -> list[RulebookEntry]:
    data = json.loads(Path(RULEBOOK_PATH).read_text(encoding="utf-8"))
    return [RulebookEntry.model_validate(item) for item in data]


def tokenize(*texts: str) -> set[str]:
    tokens: set[str] = set()
    for text in texts:
        if not text:
            continue
        for raw in _TOKEN_RE.findall(text.lower()):
            tokens.update(_TAG_ALIASES.get(raw, []))
            if raw in _STOPWORDS or keyword.iskeyword(raw):
                continue
            tokens.add(raw)
    return tokens


def _tag_matches(tag: str, tokens: set[str]) -> bool:
    if tag in tokens:
        return True
    parts = tag.split("-")
    return len(parts) > 1 and all(part in tokens for part in parts)


def retrieve_rules(
    finding_codes: list[str],
    code_text: str,
    enclosing_symbol: str | None,
    rulebook: list[RulebookEntry] | None = None,
) -> list[RuleMatch]:
    rulebook = rulebook if rulebook is not None else load_rulebook()
    tokens = tokenize(code_text, enclosing_symbol or "")
    finding_code_set = set(finding_codes)

    scored: dict[str, tuple[int, list[str]]] = {}
    for rule in rulebook:
        score = 0
        reasons: list[str] = []

        matched_linter_codes = finding_code_set & set(rule.linter_codes)
        if matched_linter_codes:
            score += 3
            reasons.append("linter:" + ",".join(sorted(matched_linter_codes)))

        for tag in rule.tags:
            if tag == "always-consider":
                continue
            if _tag_matches(tag, tokens):
                score += 1
                reasons.append(f"tag:{tag}")

        if score >= 1:
            scored[rule.rule_id] = (score, reasons)

    if not scored:
        always = [r for r in rulebook if "always-consider" in r.tags][:2]
        return [
            RuleMatch(rule_id=r.rule_id, match_reason="always-consider (no other rule scored)", score=0)
            for r in always
        ]

    ranked = sorted(scored.items(), key=lambda kv: kv[1][0], reverse=True)[:3]
    return [
        RuleMatch(rule_id=rule_id, match_reason=", ".join(reasons), score=score)
        for rule_id, (score, reasons) in ranked
    ]
