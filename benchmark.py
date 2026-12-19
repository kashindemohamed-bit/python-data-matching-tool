"""Deterministic synthetic benchmark for the Intelligent Data Matching Tool v2.1.

Run from the project root: python benchmark.py --size 100
No third-party packages are needed beyond the existing matching engine.
"""
from argparse import ArgumentParser
from collections import Counter
from datetime import date, timedelta
import csv
import json
from pathlib import Path
import random
from time import perf_counter

from matcher import Config, match_records


def write_csv(path, rows, fields=None):
    if fields is None:
        fields = list(rows[0]) if rows else []
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def make_data(size, seed):
    rng = random.Random(seed)
    syllables = ("ba ce di fo gu ha je ki lo mu ne po ra se ti va we xi yo zu").split()
    used = set()
    refs = []
    for i in range(size):
        while True:
            name = " ".join("".join(rng.choices(syllables, k=3)).capitalize() for _ in range(2))
            if name not in used:
                used.add(name)
                break
        dob = date(1965, 1, 1) + timedelta(days=rng.randrange(365*35))
        refs.append({"RecordID": f"REF{i+1:06d}", "Full Name": name, "DOB": dob.isoformat()})

    # 5% duplicated reference keys, with distinct identifiers.
    n_ambiguous = size // 20
    ambiguous_base = size * 80 // 100
    duplicate_start = size - n_ambiguous
    for j in range(n_ambiguous):
        original = refs[ambiguous_base+j]
        refs[duplicate_start+j]["Full Name"] = original["Full Name"]
        refs[duplicate_start+j]["DOB"] = original["DOB"]

    inputs = []
    truth = []
    groups = [
        ("Exact", 30), ("Reordered", 15), ("Spelling variant", 15),
        ("Near DOB", 10), ("Missing DOB", 5), ("Distant DOB", 5),
        ("Ambiguous duplicate", 5), ("Hard negative", 5), ("Unrelated", 10)
    ]
    rownum = 0
    for label, pct in groups:
        for j in range(size*pct//100):
            idx = rownum
            name, dob = refs[idx]["Full Name"], refs[idx]["DOB"]
            expected = [refs[idx]["RecordID"]]
            expected_review = label in {"Missing DOB", "Distant DOB", "Ambiguous duplicate", "Hard negative"}
            if label == "Reordered":
                name = " ".join(reversed(name.split()))
            elif label == "Spelling variant":
                name += "x"
            elif label == "Near DOB":
                dob = (date.fromisoformat(dob) + timedelta(days=rng.choice([1, 2, 3]))).isoformat()
            elif label == "Missing DOB":
                dob = ""
            elif label == "Distant DOB":
                dob = (date.fromisoformat(dob) + timedelta(days=365*4)).isoformat()
            elif label == "Ambiguous duplicate":
                expected.append(refs[duplicate_start+j]["RecordID"])
            elif label == "Hard negative":
                # Same name, but known distinct fictional person absent from reference.
                dob = (date.fromisoformat(dob) + timedelta(days=365*12)).isoformat()
                expected = []
            elif label == "Unrelated":
                name = "Qqzzz " + "".join(rng.choices("qzxw", k=9))
                dob = "1940-01-01"
                expected = []
            test_id = f"TEST{rownum+1:06d}"
            inputs.append({"TestID":test_id,"Full Name":name,"DOB":dob,"Test Case":label})
            truth.append({"TestID":test_id,"Test Case":label,
                          "Expected Reference IDs":"|".join(expected),
                          "Expected Review":"Yes" if expected_review else "No"})
            rownum += 1
    # Shuffling prevents a benchmark from accidentally benefiting from input ordering.
    rng.shuffle(inputs)
    rng.shuffle(refs)
    assert len(inputs) == len(refs) == len(truth) == size
    return inputs, refs, truth


def percentage(n, d):
    return round(n / d * 100, 2) if d else None


def evaluate(inputs, results, truth):
    truth_by_id = {r["TestID"]:r for r in truth}
    rows = []
    for inp, match in zip(inputs, results):
        expected = truth_by_id[inp["TestID"]]
        ids = set(filter(None, expected["Expected Reference IDs"].split("|")))
        suggested = match["Suggested Reference ID"]
        correct_candidate = bool(ids and suggested in ids)
        correct_unmatched = not ids and not suggested
        confirmed = match["Match Status"] == "Confirmed Match"
        # "Confirmed" on a deliberately ambiguous duplicate is unsafe even if
        # the suggested identifier is one of the acceptable candidates.
        correct_confirmed = confirmed and len(ids) == 1 and correct_candidate
        rows.append({**inp, **match, **expected,
                     "Known Candidate":bool(ids), "Suggestion Present":bool(suggested),
                     "Correct Suggestion":correct_candidate,
                     "Correct No Suggestion":correct_unmatched,
                     "Correct Confirmed":correct_confirmed,
                     "Expected Review Flagged":expected["Expected Review"]=="Yes" and match["Follow-up"]=="Yes"})
    return rows


def metrics(rows):
    known = sum(r["Known Candidate"] for r in rows)
    suggested = sum(r["Suggestion Present"] for r in rows)
    correct = sum(r["Correct Suggestion"] for r in rows)
    correct_none = sum(r["Correct No Suggestion"] for r in rows)
    confirmed = sum(r["Match Status"]=="Confirmed Match" for r in rows)
    confirmed_correct = sum(r["Correct Confirmed"] for r in rows)
    expected_review = sum(r["Expected Review"]=="Yes" for r in rows)
    review_flagged = sum(r["Expected Review Flagged"] for r in rows)
    return {
        "input_records":len(rows),
        "known_reference_candidates":known,
        "suggestions":suggested,
        "correct_suggestions":correct,
        "incorrect_suggestions":suggested-correct,
        "correct_no_suggestion":correct_none,
        "missed_correct_candidates":known-correct,
        "candidate_precision_pct":percentage(correct,suggested),
        "candidate_recall_pct":percentage(correct,known),
        "row_routing_consistency_pct":percentage(correct+correct_none,len(rows)),
        "confirmed_matches":confirmed,
        "correct_unambiguous_confirmed":confirmed_correct,
        "incorrect_or_ambiguous_confirmed":confirmed-confirmed_correct,
        "confirmed_precision_pct":percentage(confirmed_correct,confirmed),
        "expected_review_cases":expected_review,
        "expected_review_cases_flagged":review_flagged,
        "expected_review_flag_rate_pct":percentage(review_flagged,expected_review),
        "followup_records":sum(r["Follow-up"]=="Yes" for r in rows),
        "reference_duplicate_flagged":sum(r.get("Reference Duplicate")=="Yes" for r in rows),
    }


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--size",type=int,default=100,choices=[100,500,1000])
    p.add_argument("--seed",type=int,default=2026)
    p.add_argument("--generate-only",action="store_true")
    p.add_argument("--output",type=Path,default=Path("benchmark_artifacts"))
    args=p.parse_args()
    out=args.output/f"size_{args.size}"
    out.mkdir(parents=True,exist_ok=True)
    inputs,refs,truth=make_data(args.size,args.seed)
    write_csv(out/"input_records.csv",inputs)
    write_csv(out/"reference_records.csv",refs)
    write_csv(out/"ground_truth.csv",truth)
    if args.generate_only:
        print(f"Generated {args.size} input rows and {args.size} reference rows in {out}")
        return
    # Time the matching call only; data generation and report writes excluded.
    start=perf_counter()
    results,candidates=match_records(inputs,refs,"Full Name","DOB","Full Name","DOB","RecordID",Config(),3)
    elapsed=perf_counter()-start
    assert len(results)==len(inputs)
    joined=evaluate(inputs,results,truth)
    summary=metrics(joined)
    try:
        import rapidfuzz
        backend=f"RapidFuzz {rapidfuzz.__version__}"
    except ImportError:
        backend="Python Indel fallback"
    summary.update({
        "reference_records":len(refs),
        "possible_comparisons":len(inputs)*len(refs),
        "elapsed_seconds":round(elapsed,4),
        "input_records_per_second":round(len(inputs)/elapsed,2) if elapsed else None,
        "candidate_rows":len(candidates),
        "backend":backend,
        "random_seed":args.seed,
        "status_counts":dict(Counter(r["Match Status"] for r in joined))
    })
    breakdown=[]
    for label in dict.fromkeys(r["Test Case"] for r in truth):
        g=[r for r in joined if r["Test Case"]==label]
        breakdown.append({"test_case":label,**metrics(g)})
    write_csv(out/"benchmark_results.csv",joined)
    write_csv(out/"ranked_candidates.csv",candidates)
    write_csv(out/"case_breakdown.csv",breakdown)
    write_csv(out/"benchmark_summary.csv", [{"metric":k,"value":json.dumps(v) if isinstance(v,dict) else v} for k,v in summary.items()])
    (out/"benchmark_summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(json.dumps(summary,indent=2))
    print(f"Reports and test datasets: {out.resolve()}")
    print("Candidate metrics count review suggestions as suggestions, not confirmed identities.")
    print("Hard negatives are deliberately similar nonmatches, so review suggestions may reduce precision.")

if __name__=="__main__":
    main()
