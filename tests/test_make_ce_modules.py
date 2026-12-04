"""tools/make_ce_modules.py: the list of official modules is built from local checkouts."""

import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "tools" / "make_ce_modules.py"
_spec = importlib.util.spec_from_file_location("make_ce_modules_tool", SCRIPT)
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)


def _checkout(folder, branch, modules):
    """A small git repository with the layout of the official source."""
    for root, names in modules.items():
        (folder / root).mkdir(parents=True, exist_ok=True)
        for name, manifest in names.items():
            path = folder / root / name
            path.mkdir(parents=True)
            (path / "__manifest__.py").write_text(manifest, encoding="utf-8")
    for arguments in (
        ["init", "--quiet", "--initial-branch", branch],
        ["add", "."],
        [
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.test",
            "commit",
            "--quiet",
            "-m",
            "test",
        ],
    ):
        subprocess.run(["git", "-C", str(folder), *arguments], check=True, capture_output=True)
    return str(folder)


@pytest.fixture
def checkouts(tmp_path):
    first = _checkout(
        tmp_path / "one",
        "18.0",
        {
            "addons": {"sale": "{'name': 'Sales'}", "web": "{'license': 'LGPL-3'}"},
            "odoo/addons": {},
        },
    )
    second = _checkout(
        tmp_path / "two",
        "9.0",
        {"addons": {"sale": "{'name': 'Sales'}"}, "odoo/addons": {"base": "{'name': 'Base'}"}},
    )
    return first, second


def test_build_reads_manifests_as_data(checkouts):
    document = tool.build([("18.0", checkouts[0])], "2026-01-02")
    entry = document["versions"]["18.0"]
    assert entry["modules"] == ["sale", "web"]
    assert entry["branch"] == "18.0" and entry["fetched"] == "2026-01-02"
    assert len(entry["commit"]) == 40


def test_a_manifest_is_never_executed(tmp_path):
    folder = _checkout(
        tmp_path / "src", "18.0", {"addons": {"evil": "__import__('os')"}, "odoo/addons": {}}
    )
    with pytest.raises(ValueError):
        tool.build([("18.0", folder)], "2026-01-02")


def test_existing_versions_are_kept_and_versions_sorted_by_number(checkouts):
    existing = {
        "versions": {
            "17.0": {"modules": ["keep"], "commit": "a" * 40},
            "10.0": {"modules": ["old"], "commit": "b" * 40},
        }
    }
    document = tool.build([("9.0", checkouts[1]), ("18.0", checkouts[0])], "d", existing)
    assert list(document["versions"]) == ["9.0", "10.0", "17.0", "18.0"]
    assert document["versions"]["17.0"] == existing["versions"]["17.0"]
    assert document["versions"]["9.0"]["modules"] == ["base", "sale"]


def test_a_version_given_again_is_replaced(checkouts):
    existing = {"versions": {"18.0": {"modules": ["stale"], "commit": "a" * 40}}}
    document = tool.build([("18.0", checkouts[0])], "d", existing)
    assert document["versions"]["18.0"]["modules"] == ["sale", "web"]


def test_without_merge_only_the_given_versions_are_written(checkouts, tmp_path):
    out = tmp_path / "out.json"
    out.write_text(json.dumps({"versions": {"17.0": {"modules": ["keep"]}}}), encoding="utf-8")
    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            str(SCRIPT),
            "--version",
            "18.0=" + checkouts[0],
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert list(json.loads(out.read_text(encoding="utf-8"))["versions"]) == ["18.0"]


def test_merge_keeps_the_others_on_the_command_line(checkouts, tmp_path):
    out = tmp_path / "out.json"
    out.write_text(json.dumps({"versions": {"17.0": {"modules": ["keep"]}}}), encoding="utf-8")
    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            str(SCRIPT),
            "--merge",
            "--version",
            "18.0=" + checkouts[0],
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    versions = json.loads(out.read_text(encoding="utf-8"))["versions"]
    assert list(versions) == ["17.0", "18.0"]
    assert versions["17.0"] == {"modules": ["keep"]}
