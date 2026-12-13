"""Fail-closed checks required before the 003C artifact manifest is sealed."""

REQUIRED_STAGE_STATUSES = {
    "prepare": "prepared",
    "atlas": "rendered",
    "build": "built",
    "reopen": "reopened_and_verified",
    "hd": "rendered",
}


def validate_complete_reports(reports):
    """Return required stage order or refuse incomplete/partial evidence."""
    for stage, expected in REQUIRED_STAGE_STATUSES.items():
        report = reports.get(stage)
        if not isinstance(report, dict) or report.get("status") != expected:
            actual = report.get("status") if isinstance(report, dict) else "missing"
            raise ValueError(f"cannot seal manifest: {stage} status is {actual!r}, expected {expected!r}")
    return tuple(REQUIRED_STAGE_STATUSES)
