#!/usr/bin/env python3
"""Inspect the published PyPI state for the release workflow.

release.yml is idempotent:

- preflight compares the files published for a version on PyPI with the
  wheel platform matrix in .github/workflows/wheels.yml. When every expected
  wheel is already on PyPI, recovery skips the wheel build and upload;
  otherwise the workflow builds the wheels and publishes with skip-existing,
  so only the missing files are uploaded.
- notes waits for the version and every expected wheel to be visible on
  PyPI, then writes the GitHub release body from the published PyPI state.

usage:
  pypi_release.py preflight --project fontisan --version 0.1.0 \\
      --workflow .github/workflows/wheels.yml [--github-output]
  pypi_release.py notes --project fontisan --version 0.1.0 \\
      --workflow .github/workflows/wheels.yml --output notes.md [--wait 300]
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PYPI_JSON = "https://pypi.org/pypi/{project}/{version}/json"
PLATFORM_TAG = re.compile(r"\bplatform_tag:\s*['\"]?([A-Za-z0-9_.-]+)")


def expected_wheels(workflow, project, version):
    """Return the wheel filenames implied by the wheels.yml build matrix."""
    tags = set()
    for line in Path(workflow).read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("#"):
            continue
        tags.update(PLATFORM_TAG.findall(line))
    if not tags:
        raise SystemExit(f"{workflow}: no platform_tag entries found in the wheel matrix")
    return sorted(f"{project}-{version}-py3-none-{tag}.whl" for tag in tags)


def fetch_pypi(project, version, attempts=4):
    """Fetch the PyPI JSON document for a version; None means 404."""
    url = PYPI_JSON.format(project=project, version=version)
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            last_error = exc
        except (OSError, ValueError) as exc:
            last_error = exc
        if attempt < attempts:
            time.sleep(5 * attempt)
    raise SystemExit(f"PyPI JSON API failed for {url}: {last_error}")


def pypi_state(project, version, workflow):
    expected = expected_wheels(workflow, project, version)
    data = fetch_pypi(project, version)
    urls = data["urls"] if data else []
    present = sorted(item["filename"] for item in urls)
    present_set = set(present)
    missing = [name for name in expected if name not in present_set]
    return data, expected, present, missing


def write_github_output(values):
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        raise SystemExit("--github-output requires GITHUB_OUTPUT")
    with open(path, "a", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(f"{key}={value}\n")


def command_preflight(args):
    data, expected, present, missing = pypi_state(args.project, args.version, args.workflow)
    published = data is not None and bool(present)
    complete = published and not missing
    values = {
        "published": "true" if published else "false",
        "complete": "true" if complete else "false",
        "expected": str(len(expected)),
        "present": str(len(present)),
        "missing": ",".join(missing),
    }
    for key, value in values.items():
        print(f"{key}: {value}")
    if args.github_output:
        write_github_output(values)


def wait_for_published(project, version, workflow, timeout):
    deadline = time.monotonic() + timeout
    while True:
        data, expected, present, missing = pypi_state(project, version, workflow)
        if data is not None and present and not missing:
            return data, expected, present
        if time.monotonic() >= deadline:
            if data is None:
                raise SystemExit(f"PyPI has no {project} {version} after waiting {timeout}s")
            raise SystemExit(
                f"PyPI {project} {version} is incomplete after waiting {timeout}s; "
                "missing expected wheels: " + ", ".join(missing)
            )
        print(
            "waiting for published PyPI state: "
            f"present={len(present)} expected={len(expected)} missing={len(missing)}",
            flush=True,
        )
        time.sleep(10)


def format_size(size):
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{int(value)} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{int(size)} B"


def release_notes(project, version, urls):
    lines = [
        f"Published on PyPI: https://pypi.org/project/{project}/{version}/",
        "",
        f"Distributions on PyPI: {len(urls)}",
        "",
        "| File | Kind | Size | SHA-256 |",
        "| --- | --- | --- | --- |",
    ]
    for item in sorted(urls, key=lambda url: url["filename"]):
        kind = "wheel" if item.get("packagetype") == "bdist_wheel" else "sdist"
        lines.append(
            "| `{}` | {} | {} | `{}` |".format(
                item["filename"],
                kind,
                format_size(item["size"]),
                item["digests"]["sha256"],
            )
        )
    return "\n".join(lines) + "\n"


def command_notes(args):
    data, expected, present = wait_for_published(
        args.project, args.version, args.workflow, args.wait
    )
    body = release_notes(args.project, args.version, data["urls"])
    Path(args.output).write_text(body, encoding="utf-8")
    print(
        f"wrote {args.output}: {len(present)} published files, "
        f"{len(expected)} expected wheels present"
    )


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)

    preflight = sub.add_parser("preflight", help="read the published PyPI state")
    preflight.add_argument("--project", required=True)
    preflight.add_argument("--version", required=True)
    preflight.add_argument("--workflow", required=True)
    preflight.add_argument("--github-output", action="store_true")
    preflight.set_defaults(func=command_preflight)

    notes = sub.add_parser("notes", help="write GitHub release notes from PyPI state")
    notes.add_argument("--project", required=True)
    notes.add_argument("--version", required=True)
    notes.add_argument("--workflow", required=True)
    notes.add_argument("--output", required=True)
    notes.add_argument("--wait", type=int, default=300)
    notes.set_defaults(func=command_notes)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
