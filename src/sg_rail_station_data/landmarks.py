"""Exit-scoped POI proposals. A parsed name is never, by itself, an approval."""

from __future__ import annotations

from hashlib import sha256
import json
import re

from .contracts import exact_int, exact_str, fail, require_fields, string_list
from .sources.sgwiki_parser import POI_HEADERS


def validate_cell(entry, context):
    cell = require_fields(entry["landmark_cell"], {
        "column", "header", "parts", "links", "unexpected_tags", "markup_sha256",
    }, context)
    col = exact_int(cell["column"], context, minimum=0)
    parts = string_list(cell["parts"], context, unique=False)
    string_list(cell["unexpected_tags"], context)
    if (exact_str(cell["header"], context) not in POI_HEADERS or col >= len(entry["row_verbatim"])
            or " ".join(parts) != entry["row_verbatim"][col]):
        fail(context, "nearby POI evidence differs from source row")
    links = cell["links"]
    if (type(links) is not list or any(type(i) is not int or not 0 <= i < len(parts) for i in links)
            or links != sorted(set(links))):
        fail(context, "invalid linked name indices")
    if not re.fullmatch(r"[0-9a-f]{64}", exact_str(cell["markup_sha256"], context)):
        fail(context, "invalid POI markup digest")


def split_cell(cell):
    """Scan top-level separators. Linked anchor text is an opaque unit, not more syntax."""
    names, issues = [], [f"unexpected_tag:{tag}" for tag in cell["unexpected_tags"]]
    buf, stack = [], []
    pairs = {"(": ")", "[": "]", '"': '"', "“": "”", "‘": "’", "'": "'"}

    def finish():
        text = "".join(buf).strip()
        if not text:
            issues.append("empty_entry")
        elif text in names:
            issues.append("duplicate_name")
        else:
            names.append(text)
        buf.clear()

    for index, part in enumerate(cell["parts"]):
        if index:
            buf.append(" ")
        if index in cell["links"]:
            if index - 1 in cell["links"]:
                issues.append("adjacent_links")
            buf.append(part)
            continue
        if ((index - 1 in cell["links"] and part.startswith(("& ", "and ")))
                or (index + 1 in cell["links"] and part.endswith((" &", " and")))):
            issues.append("linked_conjunction")
        for i, c in enumerate(part):
            if stack and stack[-1] == c:
                # Apostrophes in a quoted name, e.g. 'St John's, North'.
                if not (c in "'’" and i and part[i-1].isalnum() and part[i+1:i+2].isalnum()):
                    stack.pop()
            elif stack and stack[-1] in ('"', "”", "’", "'"):
                pass
            elif c in "'’" and i and part[i-1].isalnum():
                pass
            elif c in pairs:
                stack.append(pairs[c])
            elif c in ")]”’":
                issues.append("unmatched_delimiter")
            elif not stack and c == ",":
                finish()
                continue
            elif not stack and c in ";；，|":
                issues.append("unexpected_separator")
            buf.append(c)
    if stack:
        issues.append("unclosed_delimiter")
    if cell["parts"]:
        finish()
    return names, sorted(set(issues))


def validate_reviews(value):
    if type(value) is not dict:
        fail("landmark_reviews", "expected an object keyed by station ID/scoped exit ID")
    for key, rule in value.items():
        if not re.fullmatch(r"[a-z0-9-]+/(MRT|LRT|SHARED):[A-Z0-9]+", key):
            fail("landmark_reviews", f"invalid scoped identity {key}")
        require_fields(rule, {"guard", "action", "names", "evidence"}, key)
        if not re.fullmatch(r"[0-9a-f]{64}", exact_str(rule["guard"], key)):
            fail(key, "invalid landmark guard")
        action = exact_str(rule["action"], key)
        if action not in {"accept", "correct", "exclude", "split", "merge"}:
            fail(key, "unsupported landmark decision")
        names = string_list(rule["names"], key)
        if (action == "exclude") != (not names):
            fail(key, "only exclusion permits an empty name list")
        string_list(rule["evidence"], key, nonempty=True)
    return value


def proposal(station_id, codes, page_id, exit_id, entries):
    """Ignore page edits and row renumbering, never identity, literal evidence or markup drift."""
    names, issues, rows = [], [], []
    for entry in entries:
        cell = entry.get("landmark_cell")
        if cell is None:
            continue
        values, flags = split_cell(cell)
        rows.append({"row_verbatim": entry["row_verbatim"], "cell": cell,
                     "labels": entry["labels"], "scopes": entry["scopes"]})
        names.extend(values)
        issues.extend(flags)
    if not names and not issues:
        return None
    guard = [station_id, codes, page_id, exit_id, rows]
    raw = json.dumps(guard, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return {"guard": sha256(raw.encode()).hexdigest(), "names": list(dict.fromkeys(names)),
            "issues": sorted(set(issues))}


def apply_reviews(station_id, codes, source, exits, entries_by_exit, rules, legacy=None):
    """Only exact decisions produce consumer data. Stale and removed rules block release."""
    reviews = []
    for exit_row in exits:
        exit_id = exit_row["id"]
        key = f"{station_id}/{exit_id}"
        entries = entries_by_exit.get(exit_id, [])
        candidate = proposal(station_id, codes, source["page_id"], exit_id, entries)
        rule = rules.pop(key, None)
        exit_row["nearby_landmarks"] = []
        if candidate is None and rule is None:
            continue
        if legacy and exit_id == legacy["exit_id"] and candidate:
            # The existing revision-and-row-pinned exception was already checked separately.
            if rule is not None:
                fail(key, "conflicting legacy and per-exit landmark decisions")
            exit_row["nearby_landmarks"] = list(legacy["names"])
            continue
        if candidate is None:
            reason = "landmark_removed"
        elif rule is None:
            reason = "landmark_pending"
        elif rule["guard"] != candidate["guard"]:
            reason = "landmark_changed"
        elif rule["action"] == "accept" and (candidate["issues"] or rule["names"] != candidate["names"]):
            reason = "landmark_acceptance_mismatch"
        else:
            exit_row["nearby_landmarks"] = list(rule["names"])
            continue
        reviews.append({"severity": "WARNING", "reason": reason, "exit_id": exit_id,
                        "page_id": source["page_id"], "revision_id": source["revision_id"],
                        "source_rows": exit_row["source_rows"], "candidate": candidate, "previous": rule})
    return reviews
