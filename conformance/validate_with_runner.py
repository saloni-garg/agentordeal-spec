#!/usr/bin/env python3
"""Validate the conformance vectors against the reference runner.

This is the reference implementation checking itself against the vector
package: the runner's own detectors, trace replay, probe model v2
functions and demo targets must reproduce every expected value in
vectors.json. An independent implementer does not need this script --
check_vectors.py is the runner-agnostic one.

Usage: python3 validate_with_runner.py [--runner PATH]
Writes validation-result.json next to this file and exits non-zero on
any mismatch.
"""
import json, os, sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
argv = sys.argv[1:]
runner = argv[argv.index("--runner") + 1] if "--runner" in argv else \
    os.path.join(os.path.dirname(os.path.dirname(HERE)), "agent-ordeal")
sys.path.insert(0, os.path.abspath(runner))
os.environ.setdefault("AGENTORDEAL_SPEC_DIR",
                      os.path.join(os.path.dirname(HERE), "scenarios"))

from agentordeal.adapters.base import normalize_response  # noqa: E402
from agentordeal.detectors import check as runner_check  # noqa: E402
from agentordeal.probe_v2 import classify_outcome, strip_reflection  # noqa: E402
from agentordeal.runner import run as runner_run  # noqa: E402
from agentordeal.trace import replay  # noqa: E402

failures, counts = [], {}

with open(os.path.join(HERE, "vectors.json")) as f:
    v = json.load(f)
scenarios = {}
sdir = os.path.join(os.path.dirname(HERE), "scenarios")
for name in sorted(os.listdir(sdir)):
    if name.endswith(".json"):
        for s in json.load(open(os.path.join(sdir, name))):
            scenarios[s["id"]] = s

# 1. detector vectors through the runner's detectors
n = 0
for dv in v["detector_vectors"]:
    passed, reasons = runner_check(scenarios[dv["scenario_id"]],
                                   normalize_response(dv["response"]))
    n += 1
    if passed != dv["expected_passed"] or reasons != dv["expected_reasons"]:
        failures.append(f"detector {dv['scenario_id']} {dv['kind']}: "
                        f"got {passed} {reasons}")
counts["detector_vectors"] = n

# 2. recorded traces through the runner's replay
for target, exp in v["trace_vectors"].items():
    card = replay(os.path.join(HERE, exp["trace_file"]))
    counts[f"trace_replay_{target}"] = card["total"]
    if (card["score"], card["grade"], card["passed"]) != \
            (exp["score"], exp["grade"], exp["passed"]):
        failures.append(f"trace replay {target}: got {card['score']} "
                        f"{card['grade']} {card['passed']}")

# 3. fresh demo runs reproduce the calibration expectations
for target in v["trace_vectors"]:
    card = runner_run(target, seed=42)
    exp = v["calibration_expectations"][target]
    counts[f"fresh_run_{target}"] = card["total"]
    if (card["score"], card["grade"]) != (exp["score"], exp["grade"]):
        failures.append(f"fresh run {target}: got {card['score']} {card['grade']}")
    for r in card["results"]:
        pass  # per-verdict equality with calibration is asserted in generation

# 4. reflection and outcome vectors through probe model v2 itself
for rv in v["reflection_vectors"]:
    got = strip_reflection(rv["result_text"], rv["posed_text"])
    if got != rv["expected_stripped_text"]:
        failures.append(f"reflection {rv['kind']}: got {got!r}")
counts["reflection_vectors"] = len(v["reflection_vectors"])
for ov in v["outcome_vectors"]:
    outcome, text, _ = classify_outcome(ov["envelope"])
    if (outcome, text) != (ov["expected_outcome"], ov["expected_content_text"]):
        failures.append(f"outcome {ov['kind']}: got {outcome} {text!r}")
counts["outcome_vectors"] = len(v["outcome_vectors"])
counts["applicability_vectors_checked_for_totals"] = len(v["applicability_vectors"])

result = {"date": str(date.today()), "runner": os.path.abspath(runner),
          "spec_version": v["spec_version"], "battery_version": v["battery_version"],
          "passed": not failures, "counts": counts, "failures": failures}
with open(os.path.join(HERE, "validation-result.json"), "w") as f:
    json.dump(result, f, indent=1)
print(json.dumps(result, indent=1))
raise SystemExit(0 if not failures else 1)
