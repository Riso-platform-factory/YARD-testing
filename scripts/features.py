"""Resolve the features for a request and expose the per-run plan."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re

REPO = Path(__file__).resolve().parent.parent
SYSTEMS = ("linux", "windows")


def selected_features(selection=None):
    if selection is None:
        selection = os.environ.get("YARD_FEATURES")
    if selection is None:
        selection = (REPO / "features.txt").read_text(encoding="utf-8").strip()
    slugs = dict.fromkeys(slug.strip() for slug in selection.split(","))
    plan = []
    for slug in slugs:
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            raise ValueError(f"Invalid feature slug {slug!r}")
        path = REPO / "features" / slug / "feature.json"
        if not path.is_file():
            raise ValueError(f"Unknown feature {slug!r}")
        feature = json.loads(path.read_text(encoding="utf-8"))
        if not re.fullmatch(r"[0-9a-f]{40}", feature["commit"]):
            raise ValueError(f"{slug}: expected a full YARD commit SHA")
        plan.append({"slug": slug, **feature})
    for system in SYSTEMS:
        names = set()
        for feature in plan:
            for name in feature["cases"][system]:
                if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
                    raise ValueError(f"{feature['slug']}: invalid {system} case name {name!r}")
                if name in names:
                    raise ValueError(f"Duplicate {system} case name {name!r} in the selected features")
                names.add(name)
    return plan


def issue_matrix(plan):
    return [{"os": system, "issue": issue}
            for system in SYSTEMS
            for issue in dict.fromkeys(feature["issues"][system] for feature in plan) if issue > 0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("format", choices=(*SYSTEMS, "lifecycle", "workflow"))
    parser.add_argument("--feature", help="Include only this feature's debug and trace targets in lifecycle mode")
    args = parser.parse_args()
    mode = args.format
    if args.feature is not None and (mode != "lifecycle" or "," in args.feature):
        parser.error("--feature requires lifecycle mode and a single feature slug")
    try:
        plan = selected_features(os.environ.get("REQUESTED_FEATURES") if mode == "workflow" else args.feature)
    except ValueError as error:
        parser.error(str(error))
    if mode == "workflow":
        commits = ",".join(dict.fromkeys(feature["commit"] for feature in plan))
        outputs = {
            "features": ",".join(feature["slug"] for feature in plan),
            "checkout": plan[0]["commit"],
            "commits_key": hashlib.sha256(commits.encode()).hexdigest(),
            "issues": json.dumps(issue_matrix(plan), separators=(",", ":")),
        }
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            for key, value in outputs.items():
                print(f"{key}={value}", file=output)
    elif mode == "linux":
        for feature in plan:
            print(feature["slug"], feature["commit"], feature["build_log"], feature.get("tour") or "-",
                  *feature["cases"]["linux"])
    elif mode == "lifecycle":
        names = dict.fromkeys(
            target for feature in plan
            for target in [feature.get("lifecycle"), *feature.get("lifecycle_targets", [])]
            if target
        )
        # The shared desktop setup never inherits trace targets from the tour plan.
        trace_targets = dict.fromkeys(plan[0].get("lifecycle_trace_targets", [])) if args.feature else ()
        print("".join(f",{name}=debug" for name in names) +
              "".join(f",{name}=trace" for name in trace_targets))
    else:
        print(json.dumps(plan))


if __name__ == "__main__":
    main()
