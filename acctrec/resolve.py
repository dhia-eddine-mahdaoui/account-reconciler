"""Entity resolution: dedupe CRM accounts and match them to an external market universe."""
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .normalise import name_tokens, normalise_domain, normalise_name

AUTO_THRESHOLD = 0.90
REVIEW_THRESHOLD = 0.72


def name_similarity(a: str, b: str) -> float:
    ta, tb = set(name_tokens(a)), set(name_tokens(b))
    if not ta or not tb:
        return 0.0
    jac = len(ta & tb) / len(ta | tb)
    na, nb = normalise_name(a), normalise_name(b)
    compact = SequenceMatcher(None, na.replace(" ", ""), nb.replace(" ", "")).ratio()
    seq = max(SequenceMatcher(None, na, nb).ratio(), compact)
    if compact >= 0.95:  # spacing variants: "Lifesciences" vs "Life Sciences"
        jac = max(jac, compact)
    return round(0.5 * jac + 0.5 * seq, 4)


@dataclass
class Match:
    crm_id: str
    status: str  # auto | review | unmatched
    universe_id: str = ""
    score: float = 0.0
    reason: str = ""
    candidates: list = field(default_factory=list)


def match_to_universe(crm_rows, universe_rows):
    """Match each CRM row against universe rows: domain first, then fuzzy name (+country bonus)."""
    by_domain = {}
    for u in universe_rows:
        d = normalise_domain(u.get("domain", ""))
        if d:
            by_domain.setdefault(d, u)
    out = []
    for r in crm_rows:
        dom = normalise_domain(r.get("website", "")) or normalise_domain(r.get("contact_email", ""))
        if dom and dom in by_domain:
            u = by_domain[dom]
            out.append(Match(r["id"], "auto", u["id"], 1.0, f"domain match {dom}"))
            continue
        scored = []
        for u in universe_rows:
            s = name_similarity(r.get("name", ""), u.get("name", ""))
            c1, c2 = (r.get("country") or "").strip().upper(), (u.get("country") or "").strip().upper()
            if c1 and c2:
                s = min(1.0, s + 0.05) if c1 == c2 else max(0.0, s - 0.15)
            scored.append((round(s, 4), u))
        scored.sort(key=lambda x: -x[0])
        top = scored[:3]
        cands = [{"universe_id": u["id"], "name": u["name"], "score": s} for s, u in top if s >= 0.5]
        if top and top[0][0] >= AUTO_THRESHOLD and (len(top) < 2 or top[0][0] - top[1][0] >= 0.05):
            out.append(Match(r["id"], "auto", top[0][1]["id"], top[0][0], "name match", cands))
        elif top and top[0][0] >= REVIEW_THRESHOLD:
            out.append(Match(r["id"], "review", top[0][1]["id"], top[0][0], "ambiguous or weak name match", cands))
        else:
            out.append(Match(r["id"], "unmatched", score=top[0][0] if top else 0.0, reason="no candidate above threshold", candidates=cands))
    return out


def find_duplicates(crm_rows):
    """Cluster CRM duplicates (same domain, or near-identical name in same country) via union-find."""
    parent = {r["id"]: r["id"] for r in crm_rows}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    for i, a in enumerate(crm_rows):
        da = normalise_domain(a.get("website", ""))
        for b in crm_rows[i + 1:]:
            db = normalise_domain(b.get("website", ""))
            if da and da == db:
                union(a["id"], b["id"])
                continue
            same_country = (a.get("country") or "").upper() == (b.get("country") or "").upper()
            if same_country and name_similarity(a.get("name", ""), b.get("name", "")) >= 0.9:
                union(a["id"], b["id"])
    groups = {}
    for r in crm_rows:
        groups.setdefault(find(r["id"]), []).append(r["id"])
    return [sorted(g) for g in groups.values() if len(g) > 1]

