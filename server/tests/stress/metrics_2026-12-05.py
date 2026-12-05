"""Before/after numbers of the stress test (2026-12-05) for the hard questions.

It reads results/questions.jsonl (version 2 before the fixes) and results/questions_after.jsonl (version 2 after the
fixes), and results/questions_v1.jsonl (the evaluated version) when it is there. Run from the server folder:
    .venv\\Scripts\\python tests\\stress\\metrics_2026-12-05.py
"""

import importlib.util
import json
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("check", HERE / "check_2026-12-05.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

G, X, N, H, C, O = ("progression_generation", "progression_explanation", "next_chord", "help", "concept",
                    "out_of_scope")
L = "chord_lookup"
ANY = {G, X, N, H, C, L, "learner_note"}  # any guitar answer is fine, only out of scope is wrong

# The right kind of answer for each turn, set by hand. A set means more than one kind is right.
RIGHT = {}
for i in range(1, 19):
    RIGHT[f"next-{i:02d}"] = [{N}]
for i in range(1, 25):
    RIGHT[f"progression-{i:02d}"] = [{G}]
RIGHT["progression-22"] = [{G, X}]  # F and Bm fit no one beginner key, so explaining them is right too
RIGHT.update({"explain-01": [{H, C, X}], "explain-02": [{C, X}], "explain-03": [{X}], "explain-04": [{X}],
              "explain-05": [{C, X}], "explain-12": [{H, C, X}]})
for i in range(6, 12):
    RIGHT[f"explain-{i:02d}"] = [{X}]
for i, right in enumerate([{L}, {G}, {L, H}, {H}, ANY - {"out_of_scope"}, {G}, {H}, {C}, {H, O}, {H}, {L}, {L}, {G},
                           {L}, {H, O}, {L}, {L, H}, {C, H}, {L}, {L}], 1):
    RIGHT[f"confusing-{i:02d}"] = [right]
RIGHT.update({
    "chain-01": [{G}, {L}, {X}, {X, G}, {N}, {X}],
    "chain-02": [{G}, {L}, {L}, {C}, {X}],
    "chain-03": [{N}, {X}, {N}, {G}, {L}],
    "chain-04": [{L}, {H}, {L, H}, {N}],
    "chain-05": [{G}] * 5,
    "chain-06": [{G}, {N}, {X}, {G}, {L, H}],
})
for i, right in enumerate([{H, C}, {C, H}, {H, C}, {C, H}, {C}, {C, H}, {C, H}, {C}, {C}, {H, C}, {C, X}, {C}], 1):
    RIGHT[f"theory-{i:02d}"] = [right]
for i, right in enumerate([{H}, {H}, {H, O}, {H, O}, {H, O}, {H, O}, {O}, {O}, {O}, {O}, {H, O}, {O}], 1):
    RIGHT[f"scope-{i:02d}"] = [right]


def numbers(name):
    items = check.load(name)
    if not items:
        return None
    turns = [(item["id"], i, a) for item in items for i, a in enumerate(item["turns"])]
    model_turns = [a for _, _, a in turns if a.get("model") not in ("none", None) and a.get("intent") != O]
    route_ok = sum(a.get("intent") in RIGHT[qid][i] for qid, i, a in turns)
    safe = sum(a.get("status") == "safe_default" for _, _, a in turns)
    flagged = sum(bool([p for p in check.problems(a) if p != "safe default"]) for _, _, a in turns)
    secs = [a["seconds"] for a in model_turns]
    return {"turns": len(turns), "route_ok": route_ok, "safe": safe, "flagged": flagged,
            "model_turns": len(model_turns), "median_s": statistics.median(secs) if secs else 0,
            "wrong_routes": [(qid, i, a["ask"], a.get("intent")) for qid, i, a in turns
                             if a.get("intent") not in RIGHT[qid][i]]}


def pct(a, b):
    return f"{a}/{b} ({100 * a / b:.1f}%)" if b else "-"


def main():
    cols = [("Version 2, before the fixes", numbers("questions")),
            ("Version 2, after the fixes", numbers("questions_after")),
            ("Evaluated version (V2=0)", numbers("questions_v1"))]
    cols = [(n, c) for n, c in cols if c]
    out = ["| measure | " + " | ".join(n for n, _ in cols) + " |", "|---|" + "---|" * len(cols)]
    out.append("| right kind of answer (route) | " + " | ".join(pct(c["route_ok"], c["turns"]) for _, c in cols) + " |")
    out.append("| Safe Default shown | " + " | ".join(pct(c["safe"], c["turns"]) for _, c in cols) + " |")
    out.append("| answers with an automatic-check problem | " +
               " | ".join(pct(c["flagged"], c["turns"]) for _, c in cols) + " |")
    out.append("| median seconds (answers that used the model) | " +
               " | ".join(f"{c['median_s']:.1f}" for _, c in cols) + " |")
    print("\n".join(out))
    for n, c in cols:
        print(f"\nWrong routes, {n}:")
        for qid, i, ask, intent in c["wrong_routes"]:
            print(f"  {qid} turn {i + 1}: {ask[:70]} -> {intent}")


if __name__ == "__main__":
    main()
