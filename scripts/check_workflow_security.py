#!/usr/bin/env python3
"""Fail-closed static guardrails for GitHub Actions workflow configuration."""
from __future__ import annotations

import re
from pathlib import Path

WORKFLOWS = Path(".github/workflows")
SHA = re.compile(r"^[0-9a-f]{40}$")
USES = re.compile(r"(?m)^\s*uses:\s*([^\s#]+)(?:\s+#.*)?\s*$")
CHECKOUT = re.compile(r"(?m)^\s*uses:\s*actions/checkout@[^\s#]+")
PERMISSIONS = re.compile(r"(?ms)^permissions:\s*\n((?:^[ \t]+[^\n]*\n)+)")

def fail(errors: list[str]) -> None:
    for error in errors:
        print(f"ERROR: {error}")
    raise SystemExit(1 if errors else 0)

def main() -> None:
    errors: list[str] = []
    files = sorted((*WORKFLOWS.glob("*.yml"), *WORKFLOWS.glob("*.yaml")))
    if not files:
        fail(["No workflow files found under .github/workflows."])

    for path in files:
        source = path.read_text(encoding="utf-8")
        label = str(path)

        if re.search(r"(?m)^\s*pull_request_target\s*:", source):
            errors.append(f"{label}: pull_request_target requires a separate security review.")

        match = PERMISSIONS.search(source)
        if not match:
            errors.append(f"{label}: declare explicit top-level workflow permissions.")
        else:
            block = match.group(1)
            if re.search(r"(?m)^\s+write-all\s*$", block):
                errors.append(f"{label}: write-all permissions are forbidden.")
            if not re.search(r"(?m)^\s+contents:\s*read\s*$", block):
                errors.append(f"{label}: contents: read must be explicit.")
            writes = re.findall(r"(?m)^\s+([a-z-]+):\s*write\s*$", block)
            allowed = ["security-events"] if path.name == "codeql.yml" else []
            unexpected = sorted(set(writes) - set(allowed))
            if unexpected:
                errors.append(
                    f"{label}: unexpected write permissions: {', '.join(unexpected)}."
                )

        # Every external GitHub Action must be pinned to an immutable commit SHA.
        for action in USES.findall(source):
            if action.startswith("./") or action.startswith("docker://"):
                continue
            if "@" not in action:
                errors.append(f"{label}: action reference is not pinned: {action}.")
                continue
            owner_repo, version = action.rsplit("@", 1)
            if "/" not in owner_repo or not SHA.fullmatch(version):
                errors.append(
                    f"{label}: pin external action to a full 40-character commit SHA: {action}."
                )

        # Checkout must not leave the workflow token persisted in local Git config.
        checkout_matches = list(CHECKOUT.finditer(source))
        for index, checkout in enumerate(checkout_matches):
            next_step = re.search(r"(?m)^\s+- name:", source[checkout.end():])
            end = checkout.end() + next_step.start() if next_step else len(source)
            step = source[checkout.start():end]
            if not re.search(r"(?m)^\s+persist-credentials:\s*false\s*$", step):
                errors.append(
                    f"{label}: actions/checkout must set persist-credentials: false."
                )

    if errors:
        fail(errors)
    print(f"Workflow security policy passed: {len(files)} workflow file(s) checked.")

if __name__ == "__main__":
    main()
