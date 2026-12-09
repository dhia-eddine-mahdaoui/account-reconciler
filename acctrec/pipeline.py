"""End-to-end ingestion: CRM export + market universe -> reconciled accounts + data-quality report."""
import csv
import io
import json
from collections import Counter

from .normalise import normalise_domain, normalise_name, parse_amount, valid_email
from .resolve import find_duplicates, match_to_universe

REQUIRED_CRM = ["id", "name"]
REQUIRED_UNIVERSE = ["id", "name"]


class IngestError(ValueError):
    """Raised for unusable input (missing columns, empty file). Row-level problems are reported, not raised."""


def read_csv(text: str, required, label: str):
    text = text.lstrip("\ufeff")
    if not text.strip():
        raise IngestError(f"{label}: file is empty")
    sample = text[:2048]
    delim = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    cols = [c.strip().lower() for c in (reader.fieldnames or [])]
    missing = [c for c in required if c not in cols]
    if missing:
        raise IngestError(f"{label}: missing required column(s): {', '.join(missing)}")
    rows = []
    for raw in reader:
        rows.append({(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()})
    return rows


def run(crm_text: str, universe_text: str) -> dict:
    crm = read_csv(crm_text, REQUIRED_CRM, "CRM export")
    universe = read_csv(universe_text, REQUIRED_UNIVERSE, "Market universe")
    issues, valid = [], []
    seen_ids = set()
    for i, r in enumerate(crm, start=2):  # line numbers incl. header
        if not r["id"] or not r["name"]:
            issues.append({"row": i, "id": r["id"], "severity": "error", "issue": "missing id or name - row skipped"})
            continue
        if r["id"] in seen_ids:
            issues.append({"row": i, "id": r["id"], "severity": "error", "issue": "duplicate CRM id - row skipped"})
            continue
        seen_ids.add(r["id"])
        if r.get("contact_email") and not valid_email(r["contact_email"]):
            issues.append({"row": i, "id": r["id"], "severity": "warning", "issue": f"invalid contact email '{r['contact_email']}'"})
        if r.get("website") and not normalise_domain(r["website"]):
            issues.append({"row": i, "id": r["id"], "severity": "warning", "issue": f"unusable website '{r['website']}'"})
        amt = parse_amount(r.get("pipeline_value", ""), r.get("currency", "EUR") or "EUR")
        if r.get("pipeline_value") and amt is None:
            issues.append({"row": i, "id": r["id"], "severity": "warning", "issue": f"unparseable pipeline value '{r['pipeline_value']}'"})
        if not r.get("country"):
            issues.append({"row": i, "id": r["id"], "severity": "info", "issue": "country missing (weaker matching)"})
        r["_amount_eur"] = amt
        valid.append(r)

    matches = {m.crm_id: m for m in match_to_universe(valid, universe)}
    dups = find_duplicates(valid)
    # rows that resolve to the same universe entity are duplicates too
    by_u = {}
    for cid, m in matches.items():
        if m.status == "auto":
            by_u.setdefault(m.universe_id, set()).add(cid)
    merged = [set(g) for g in dups]
    for ids in by_u.values():
        if len(ids) > 1:
            for g in [g for g in merged if g & ids]:
                merged.remove(g)
                ids = ids | g
            merged.append(ids)
    dups = sorted(sorted(g) for g in merged)
    uni = {u["id"]: u for u in universe}
    by_id = {r["id"]: r for r in valid}

    absorbed = {}
    for g in dups:
        survivor = max(g, key=lambda x: sum(1 for v in by_id[x].values() if v not in ("", None)))
        for x in g:
            if x != survivor:
                absorbed[x] = survivor

    accounts = {}
    for r in valid:
        if r["id"] in absorbed:
            continue
        m = matches[r["id"]]
        u = uni.get(m.universe_id) if m.status == "auto" else None
        accounts[r["id"]] = {
            "crm_ids": [r["id"]],
            "name": r["name"],
            "normalised_name": normalise_name(r["name"]),
            "domain": normalise_domain(r.get("website", "")) or (u or {}).get("domain", ""),
            "country": r.get("country", "") or (u or {}).get("country", ""),
            "pipeline_eur": r["_amount_eur"] or 0.0,
            "match_status": m.status,
            "match_score": m.score,
            "match_reason": m.reason,
            "universe_id": m.universe_id if m.status == "auto" else "",
            "segment": (u or {}).get("segment", ""),
            "employees": (u or {}).get("employees", ""),
            "candidates": m.candidates,
        }
    for child, surv in absorbed.items():
        a = accounts[surv]
        a["crm_ids"].append(child)
        a["pipeline_eur"] += by_id[child]["_amount_eur"] or 0.0
    for a in accounts.values():
        a["crm_ids"].sort()
        a["pipeline_eur"] = round(a["pipeline_eur"], 2)

    accts = sorted(accounts.values(), key=lambda a: -a["pipeline_eur"])
    status = Counter(a["match_status"] for a in accts)
    total = sum(a["pipeline_eur"] for a in accts)
    covered = sum(a["pipeline_eur"] for a in accts if a["match_status"] == "auto")
    seg = Counter()
    for a in accts:
        if a["segment"]:
            seg[a["segment"]] += a["pipeline_eur"]
    crm_matched_u = {a["universe_id"] for a in accts if a["universe_id"]}
    summary = {
        "crm_rows": len(crm), "valid_rows": len(valid), "rejected_rows": len(crm) - len(valid),
        "unique_accounts": len(accts), "duplicates_merged": len(absorbed),
        "matched": status["auto"], "needs_review": status["review"], "unmatched": status["unmatched"],
        "pipeline_total_eur": round(total, 2),
        "pipeline_matched_pct": round(100 * covered / total, 1) if total else 0.0,
        "pipeline_by_segment_eur": {k: round(v, 2) for k, v in seg.most_common()},
        "universe_accounts": len(universe),
        "universe_whitespace": len(universe) - len(crm_matched_u),
    }
    whitespace = [u for u in universe if u["id"] not in crm_matched_u]
    return {
        "summary": summary, "accounts": accts,
        "review_queue": [a for a in accts if a["match_status"] == "review"],
        "issues": issues, "duplicate_groups": dups, "whitespace": whitespace,
    }


def to_csv(accounts) -> str:
    cols = ["crm_ids", "name", "domain", "country", "segment", "employees", "pipeline_eur", "match_status", "match_score", "universe_id"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for a in accounts:
        w.writerow({**a, "crm_ids": "|".join(a["crm_ids"])})
    return buf.getvalue()


def to_json(result) -> str:
    return json.dumps(result, indent=2, ensure_ascii=False)

