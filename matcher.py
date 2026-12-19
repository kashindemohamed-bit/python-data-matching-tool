"""Local, schema-independent matching engine for fictional or authorized data."""
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
import re
import unicodedata

try:
    from rapidfuzz.fuzz import ratio as _ratio
except ImportError:
    # Same normalized Indel similarity, slower Python fallback.
    def _ratio(a, b):
        if not a or not b:
            return 0.0
        previous = [0] * (len(b) + 1)
        for char in a:
            current = [0]
            for j, other in enumerate(b, 1):
                current.append(previous[j - 1] + 1 if char == other
                               else max(previous[j], current[-1]))
            previous = current
        return 200 * previous[-1] / (len(a) + len(b))


def text(value):
    return "" if value is None else str(value).strip()


def normalize_name(value):
    value = unicodedata.normalize("NFKC", text(value)).casefold()
    return " ".join("".join(c if c.isalnum() else " " for c in value).split())


def canonical_name(value):
    return " ".join(sorted(normalize_name(value).split()))


def name_similarity(a, b):
    """Full-string/token-order comparison, never a substring-only score."""
    a, b = normalize_name(a), normalize_name(b)
    if not a or not b:
        return 0.0
    ca, cb = canonical_name(a), canonical_name(b)
    if ca == cb:
        return 100.0
    return min(99.0, max(float(_ratio(a, b)), float(_ratio(ca, cb))))


def parse_dob(value, order="DMY"):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = text(value)
    if not raw:
        return None
    # ISO first, including the timestamp string produced by Excel readers.
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for fmt in (("%d/%m/%Y", "%d-%m-%Y") if order == "DMY"
                else ("%m/%d/%Y", "%m-%d-%Y")):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass
    return None


@dataclass(frozen=True)
class Config:
    threshold: float = 75
    name_weight: float = 0.7
    min_name: float = 80
    dob_tolerance: int = 3
    ambiguity_gap: float = 3
    date_order: str = "DMY"

    def __post_init__(self):
        if not 0 <= self.threshold <= 100 or not 0 <= self.min_name <= 100:
            raise ValueError("Scores must be between 0 and 100.")
        if not 0 < self.name_weight < 1:
            raise ValueError("Name weight must be between 0 and 1.")
        if self.dob_tolerance < 0 or self.ambiguity_gap < 0:
            raise ValueError("Tolerance and gap must be nonnegative.")
        if self.date_order not in ("DMY", "MDY"):
            raise ValueError("Unsupported date order.")


def prepare(rows, name_col, dob_col, id_col, order):
    output = []
    for index, row in enumerate(rows, 1):
        name = text(row.get(name_col))
        raw_dob = row.get(dob_col)
        output.append({
            "row": index, "id": text(row.get(id_col)) or f"ROW-{index:05d}",
            "name": name, "canonical": canonical_name(name),
            "raw_dob": text(raw_dob), "dob": parse_dob(raw_dob, order),
        })
    return output


def compare(source, ref, config, name_cache=None):
    if name_cache is None:
        ns = name_similarity(source["name"], ref["name"])
    else:
        key = (source["name"], ref["name"])
        if key not in name_cache:
            if len(name_cache) >= 50000:
                name_cache.clear()
            name_cache[key] = name_similarity(*key)
        ns = name_cache[key]
    days = (abs((source["dob"] - ref["dob"]).days)
            if source["dob"] and ref["dob"] else None)
    if days == 0:
        ds = 100
    elif days is not None and days <= config.dob_tolerance:
        ds = max(0, 100 - 10 * days)
    else:
        ds = 0
    score = ns * config.name_weight + ds * (1 - config.name_weight)
    return {
        "ref": ref, "name_score": ns, "dob_score": ds,
        "days": days, "score": score,
    }


def match_records(source_rows, reference_rows, source_name, source_dob,
                  reference_name, reference_dob, reference_id=None,
                  config=None, top_n=3, progress=None):
    config = config or Config()
    sources = prepare(source_rows, source_name, source_dob, None, config.date_order)
    refs = prepare(reference_rows, reference_name, reference_dob, reference_id, config.date_order)
    if not refs:
        raise ValueError("Reference dataset is empty.")
    if top_n < 1:
        raise ValueError("At least one candidate is required.")
    # Missing names are invalid evidence, not eligible candidates.
    eligible = [r for r in refs if r["canonical"]]
    ref_keys = Counter((r["canonical"], r["dob"]) for r in eligible if r["dob"])
    ref_ids = Counter(r["id"] for r in refs)
    source_keys = Counter((r["canonical"], r["dob"]) for r in sources
                          if r["canonical"] and r["dob"])
    results, candidates = [], []
    name_cache = {}
    for s in sources:
        ranked = sorted((compare(s, r, config, name_cache) for r in eligible),
                        key=lambda c: (-c["score"], -c["name_score"],
                                       c["ref"]["row"])) if s["canonical"] else []
        best = ranked[0] if ranked else None
        gap = best["score"] - ranked[1]["score"] if len(ranked) > 1 else None
        reasons = []
        status = "No Match"
        accepted = None
        if not s["canonical"]:
            status = "Review Required"
            reasons.append("Missing or unusable source name")
        elif best is None:
            reasons.append("No eligible reference names")
        elif best["name_score"] < config.min_name:
            reasons.append("Name similarity below minimum")
        else:
            r = best["ref"]
            date_problem = not s["dob"] or not r["dob"]
            far_dob = best["days"] is not None and best["days"] > config.dob_tolerance
            if date_problem or far_dob:
                status, accepted = "Review Required", best
                if not s["dob"]:
                    reasons.append("Missing source DOB" if not s["raw_dob"] else "Invalid source DOB")
                if not r["dob"]:
                    reasons.append("Missing or invalid reference DOB")
                if far_dob:
                    reasons.append("DOB outside tolerance")
            elif best["score"] >= config.threshold:
                accepted = best
                status = "Confirmed Match" if best["name_score"] == 100 and best["days"] == 0 else "Potential Match"
                if status == "Potential Match":
                    if best["name_score"] < 100:
                        reasons.append("Name variation")
                    if best["days"] != 0:
                        reasons.append("DOB differs within tolerance")
            else:
                reasons.append("Combined score below threshold")
            if accepted:
                if len(ranked) > 1 and gap <= config.ambiguity_gap:
                    status = "Review Required"
                    reasons.append("Competing candidate with similar score")
                if ref_ids[r["id"]] > 1:
                    status = "Review Required"
                    reasons.append("Reference ID is not unique")
                if r["dob"] and ref_keys[(r["canonical"], r["dob"])] > 1:
                    status = "Review Required"
                    reasons.append("Duplicate name and DOB in reference")
        # Round for presentation only, never for classification.
        repeated_source = bool(s["canonical"] and s["dob"] and source_keys[(s["canonical"], s["dob"])] > 1)
        if repeated_source:
            reasons.append("Repeated normalized name and DOB in input")
            if status == "Confirmed Match":
                status = "Review Required"
        r = accepted["ref"] if accepted else None
        duplicate_ref = bool(r and (ref_ids[r["id"]] > 1 or (r["dob"] and ref_keys[(r["canonical"], r["dob"])] > 1)))
        results.append({
            "Source Row": s["row"], "Suggested Reference ID": r["id"] if r else "",
            "Reference Row": r["row"] if r else None,
            "Reference Name": r["name"] if r else "",
            "Reference DOB": r["raw_dob"] if r else "",
            "Normalized Source DOB": s["dob"].isoformat() if s["dob"] else "",
            "Name Score": round(best["name_score"], 2) if best else 0.0,
            "DOB Score": best["dob_score"] if best else 0,
            "DOB Difference (days)": best["days"] if best else None,
            "Match Score": round(best["score"], 2) if best else 0.0,
            "Candidate Gap": round(gap, 2) if gap is not None else None,
            "Match Status": status,
            "Repeated Source": "Yes" if repeated_source else "No",
            "Reference Duplicate": ("Yes" if duplicate_ref else "No") if r else "N/A",
            "Shared Reference": "No" if r else "N/A",
            "Follow-up": "No" if status == "Confirmed Match" else "Yes",
            "Review Reason": "; ".join(reasons),
        })
        for i, c in enumerate(ranked[:top_n], 1):
            r = c["ref"]
            candidates.append({
                "Source Row": s["row"], "Rank": i, "Reference ID": r["id"],
                "Reference Row": r["row"], "Reference Name": r["name"],
                "Reference DOB": r["raw_dob"], "Name Score": round(c["name_score"], 2),
                "DOB Score": c["dob_score"], "DOB Difference (days)": c["days"],
                "Match Score": round(c["score"], 2),
            })
        if progress is not None:
            progress(s["row"], len(sources))
    # Many-to-one suggestions are visible; no automatic merges.
    targets = Counter(r["Reference Row"] for r in results if r["Reference Row"] is not None)
    for r in results:
        if r["Reference Row"] is not None and targets[r["Reference Row"]] > 1:
            r["Shared Reference"] = "Yes"
            r["Review Reason"] = "; ".join(filter(None, [r["Review Reason"], "Multiple input rows suggest the same reference"]))
            r["Follow-up"] = "Yes"
            if r["Match Status"] == "Confirmed Match":
                r["Match Status"] = "Review Required"
    return results, candidates
