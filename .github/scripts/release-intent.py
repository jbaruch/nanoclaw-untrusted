#!/usr/bin/env python3
"""Emit release intent from the Tessl manifest versions at both ends of a push."""

import json
import os
import re
import subprocess


def version(commit: str) -> tuple[int, ...]:
    ref = f"{commit}:.tessl-plugin/plugin.json"
    manifest = subprocess.check_output(["git", "show", ref], text=True)
    # JSON objects become tuples of pairs, preserving duplicate keys for validation.
    fields = json.loads(manifest, object_pairs_hook=tuple)
    if not isinstance(fields, tuple):
        raise SystemExit(f"{ref} must contain a JSON object")
    versions = [value for key, value in fields if key == "version"]
    value = versions[0] if len(versions) == 1 else None
    if not isinstance(value, str) or re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value) is None:
        raise SystemExit(f"{ref} must declare one top-level numeric version")
    return tuple(map(int, value.split(".")))


def main() -> None:
    before = version(os.environ["BEFORE"])
    current = version(os.environ["SOURCE_COMMIT"])
    if current < before:
        raise SystemExit("Plugin release version must increase, not decrease")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"requested={str(current > before).lower()}", file=output)


if __name__ == "__main__":
    main()
