"""Write audit.json only after independent checks, identical rerun, and visual inspection."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from compare_g3 import compare_runs
from products import science_hashes
from verify_g3 import verify_run


def build_audit(run_dir, compare_dir, *, visual_review_passed=False):
    root, other = Path(run_dir), Path(compare_dir)
    if not visual_review_passed:
        raise PermissionError("explicit visual inspection confirmation is required")
    verification = verify_run(root)
    comparison = compare_runs(root, other)
    if verification["status"] != "passed" or comparison["status"] != "passed":
        raise ArithmeticError("independent validation and exact cross-run equality must pass")
    hashes = science_hashes(root)
    return {
        "schema": "paleoearth.gulf-of-lion/audit-v1",
        "status": "passed",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "science_sha256": hashes,
        "independent_verification": verification,
        "cross_run_comparison": comparison,
        "visual_review_passed": True,
        "cross_run_match_passed": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--compare-run", type=Path, required=True)
    parser.add_argument("--visual-review-passed", action="store_true",
                        help="Confirm that all five figures and informe.md were visually inspected.")
    args = parser.parse_args()
    audit = build_audit(args.run_dir, args.compare_run,
                        visual_review_passed=args.visual_review_passed)
    target = args.run_dir / "audit.json"
    with target.open("x", encoding="utf-8") as handle:
        json.dump(audit, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(json.dumps({"status": audit["status"], "audit_path": str(target),
                      "checks_count": audit["independent_verification"]["checks_count"],
                      "matching_items": audit["cross_run_comparison"]["matching_items"]},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
