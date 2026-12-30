#!/usr/bin/env python3
import json
import sys
from pathlib import Path
from typing import Any


def load_json(path: str) -> dict[str, Any]:
    try:
        with Path(path).open(encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Unable to read JSON file {path}: {error}") from error

    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return data


def finding_key(finding: Any) -> tuple[str, str]:
    if not isinstance(finding, dict):
        raise ValueError("Checkov findings must be JSON objects")
    check_id = finding.get("check_id")
    resource = finding.get("resource")
    if not isinstance(check_id, str) or not isinstance(resource, str):
        raise ValueError("Checkov findings must include string check_id and resource fields")
    return check_id, resource


def main() -> int:
    if len(sys.argv) != 3:
        print(f"Usage: {Path(sys.argv[0]).name} REPORT.json BASELINE.json", file=sys.stderr)
        return 2

    try:
        report = load_json(sys.argv[1])
        baseline = load_json(sys.argv[2])
        summary = report.get("summary")
        results = report.get("results")
        expected = baseline.get("findings")
        if not isinstance(summary, dict) or not isinstance(results, dict):
            raise ValueError("Checkov report is missing summary or results")
        expected_version = baseline.get("checkov_version")
        if not isinstance(expected_version, str) or summary.get("checkov_version") != expected_version:
            raise ValueError(
                "Checkov version does not match the reviewed baseline: "
                f"{summary.get('checkov_version')} != {expected_version}"
            )
        if summary.get("parsing_errors", 0) != 0:
            raise ValueError(f"Checkov reported parsing errors: {summary['parsing_errors']}")
        if not isinstance(results.get("failed_checks"), list) or not isinstance(expected, list):
            raise ValueError("Checkov report or baseline is missing its findings list")
        if summary.get("failed") != len(results["failed_checks"]):
            raise ValueError("Checkov failed count does not match the report findings")

        current = {finding_key(item) for item in results["failed_checks"]}
        baseline_keys: set[tuple[str, str]] = set()
        for item in expected:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("rationale"), str)
                or not item["rationale"].strip()
            ):
                raise ValueError("Each baseline finding must include a rationale")
            key = finding_key(item)
            if key in baseline_keys:
                raise ValueError(f"Duplicate baseline finding: {key[0]} on {key[1]}")
            baseline_keys.add(key)

        new_findings = sorted(current - baseline_keys)
        resolved_findings = sorted(baseline_keys - current)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    print(
        f"Checkov {summary['checkov_version']}: {len(current)} findings, "
        f"{len(new_findings)} unreviewed, {len(resolved_findings)} resolved from baseline."
    )
    if new_findings:
        for check_id, resource in new_findings:
            print(f"Unreviewed finding: {check_id} on {resource}", file=sys.stderr)
        return 1
    for check_id, resource in resolved_findings:
        print(f"Resolved finding: {check_id} on {resource}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
