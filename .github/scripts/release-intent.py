"""Emit release intent for a Tessl version bump shared by both registries."""

import json
import os
import re
import subprocess

VERSION_FIELD = re.compile(
    r"""^(?:version|'version'|"version")[ \t]*:[ \t]*(.*)$""", re.MULTILINE
)
COMPONENT = r"(?:0|[1-9][0-9]*)"
VERSION_SCALAR = re.compile(
    rf"""(['"]?)({COMPONENT}\.{COMPONENT}\.{COMPONENT})\1(?:[ \t]+#.*)?[ \t]*"""
)


def read_manifest(ref: str) -> str:
    result = subprocess.run(["git", "show", ref], text=True, capture_output=True)
    if result.returncode:
        raise SystemExit(
            f"Cannot read {ref}. Check the Git revision and committed manifest."
        )
    return result.stdout


def acr_version(commit: str) -> str:
    ref = f"{commit}:agent-plugin.yaml"
    manifest = read_manifest(ref)
    fields = VERSION_FIELD.findall(manifest)
    match = VERSION_SCALAR.fullmatch(fields[0]) if len(fields) == 1 else None
    if match is None:
        raise SystemExit(f"{ref} must declare one top-level numeric version")
    return match[2]


def tessl_version(commit: str) -> str:
    ref = f"{commit}:.tessl-plugin/plugin.json"
    manifest = read_manifest(ref)
    # JSON objects become tuples of pairs, preserving duplicate keys for validation.
    try:
        fields = json.loads(manifest, object_pairs_hook=tuple)
    except json.JSONDecodeError as error:
        raise SystemExit(f"Fix invalid JSON in {ref}: {error.msg}") from error
    if not isinstance(fields, tuple):
        raise SystemExit(f"{ref} must contain a JSON object")
    versions = [value for key, value in fields if key == "version"]
    value = versions[0] if len(versions) == 1 else None
    if (
        not isinstance(value, str)
        or re.fullmatch(rf"{COMPONENT}\.{COMPONENT}\.{COMPONENT}", value) is None
    ):
        raise SystemExit(f"{ref} must declare one top-level numeric version")
    return value


def main() -> None:
    source = os.environ["SOURCE_COMMIT"]
    version = tessl_version(source)
    if acr_version(source) != version:
        raise SystemExit(
            "Tessl and ACR manifest versions must match. "
            "Set version in .tessl-plugin/plugin.json and agent-plugin.yaml "
            "to the same release version and commit both files."
        )
    before = tuple(map(int, tessl_version(os.environ["BEFORE"]).split(".")))
    current = tuple(map(int, version.split(".")))
    if current < before:
        raise SystemExit("Plugin release version must increase, not decrease")
    if current == before:
        changes = subprocess.check_output(
            [
                "git",
                "diff",
                "--no-renames",
                "--name-only",
                "-z",
                os.environ["BEFORE"],
                source,
                "--",
            ]
        )
        if any(
            path != b".github/pull_request_template.md"
            for path in changes.split(b"\0")
            if path
        ):
            raise SystemExit(
                "Bump both manifest versions for changes beyond the PR template"
            )
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"requested={str(current > before).lower()}", file=output)


if __name__ == "__main__":
    main()
