"""tools/sync_core.py, which copies the core into the Odoo module branches.

No test here needs the network or a database. A temporary folder stands for the
checkout of a module branch.
"""

import importlib.util
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "sync_core.py"
_spec = importlib.util.spec_from_file_location("sync_core_tool", SCRIPT)
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

PACKAGE = ROOT / "edition_readiness"
DATA_FILES = {
    "ce_license_exceptions.csv",
    "ce_modules.json",
    "ee_ce_map.csv",
    "effort_weights.json",
    "branding.json",
    "oca_modules.json",
    "openupgrade_renames.json",
}

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or not (ROOT / ".git").exists(),
    reason="needs git and a clone of the repository",
)


@pytest.fixture
def lib(tmp_path):
    """Sync into an empty checkout and return the lib folder."""
    folder, _commit, _dirty, _count = tool.sync(tmp_path, allow_dirty=True)
    return pathlib.Path(folder)


def test_copies_the_code_and_the_data(lib):
    for name in ("core", "report"):
        sources = sorted(p.name for p in (PACKAGE / name).glob("*.py"))
        assert sources == sorted(p.name for p in (lib / name).glob("*.py"))
        for source in sources:
            assert (lib / name / source).read_bytes() == (PACKAGE / name / source).read_bytes()
    assert {p.name for p in (lib / "data").iterdir()} == DATA_FILES
    assert (lib / "__init__.py").is_file()
    assert not list(lib.rglob("__pycache__"))
    assert not list(lib.rglob("*.pyc"))


def test_data_files_are_the_ones_the_module_loads():
    on_disk = {p.name for p in (PACKAGE / "data").iterdir() if p.suffix in (".csv", ".json")}
    assert on_disk == DATA_FILES


def test_source_file_names_the_commit(lib):
    values = tool.parse_source((lib / "SOURCE").read_text(encoding="utf-8"))
    commit = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    assert values["commit"].split("+")[0] == commit
    assert values["commit_date"].startswith("20")
    assert values["tool_version"] == tool.tool_version()
    assert len(values["tree_sha256"]) == 64
    assert values["source"].startswith("erpwright/edition-readiness")


def test_two_syncs_give_the_same_files(tmp_path):
    first, second = tmp_path / "a", tmp_path / "b"
    first.mkdir()
    second.mkdir()
    tool.sync(first, allow_dirty=True)
    tool.sync(second, allow_dirty=True)
    one = tool.installed_files(tool.lib_folder(first))
    two = tool.installed_files(tool.lib_folder(second))
    assert one == two
    assert (pathlib.Path(tool.lib_folder(first)) / "SOURCE").read_bytes() == (
        pathlib.Path(tool.lib_folder(second)) / "SOURCE"
    ).read_bytes()


def test_check_passes_right_after_a_sync(tmp_path, lib, capsys):
    assert tool.check(tmp_path) == []
    assert tool.main([str(tmp_path), "--check"]) == 0
    assert "main holds" in capsys.readouterr().out


def test_check_catches_a_hand_edit(tmp_path, lib):
    path = lib / "core" / "audit.py"
    path.write_bytes(path.read_bytes() + b"# edited by hand\n")
    problems = tool.check(tmp_path)
    assert "differs from main: core/audit.py" in problems
    assert any("SOURCE does not match" in p for p in problems)
    assert tool.main([str(tmp_path), "--check"]) == 1


def test_check_catches_a_missing_and_an_extra_file(tmp_path, lib):
    (lib / "data" / "ee_ce_map.csv").unlink()
    (lib / "report" / "extra.py").write_text("x = 1\n", encoding="utf-8")
    problems = tool.check(tmp_path)
    assert "missing: data/ee_ce_map.csv" in problems
    assert "not in main: report/extra.py" in problems


def test_check_ignores_bytecode(tmp_path, lib):
    cache = lib / "core" / "__pycache__"
    cache.mkdir()
    (cache / "audit.cpython-310.pyc").write_bytes(b"\x00")
    assert tool.check(tmp_path) == []


def test_check_without_a_sync_asks_for_one(tmp_path):
    problems = tool.check(tmp_path)
    assert len(problems) == 1
    assert "does not exist" in problems[0]


def test_a_later_sync_removes_what_main_no_longer_has(tmp_path, lib):
    (lib / "core" / "removed_upstream.py").write_text("x = 1\n", encoding="utf-8")
    tool.sync(tmp_path, allow_dirty=True)
    assert not (lib / "core" / "removed_upstream.py").exists()
    assert tool.check(tmp_path) == []


def test_it_does_not_wipe_a_folder_it_did_not_write(tmp_path):
    folder = tmp_path / tool.MODULE / "lib"
    folder.mkdir(parents=True)
    (folder / "mine.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(tool.SyncError, match="not touching it"):
        tool.sync(tmp_path, allow_dirty=True)
    assert (folder / "mine.py").exists()


def test_it_refuses_uncommitted_changes(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tool, "source_state", lambda: ("a" * 40, "2026-12-02T00:00:00+00:00", True))
    assert tool.main([str(tmp_path)]) == 1
    assert "not committed" in capsys.readouterr().err
    assert not (tmp_path / tool.MODULE).exists()
    assert tool.main([str(tmp_path), "--allow-dirty"]) == 0
    values = tool.parse_source((pathlib.Path(tool.lib_folder(tmp_path)) / "SOURCE").read_text())
    assert values["commit"] == "a" * 40 + "+dirty"


def test_it_needs_an_existing_target(tmp_path, capsys):
    assert tool.main([str(tmp_path / "missing")]) == 1
    assert "is not a folder" in capsys.readouterr().err


def test_line_endings_are_normalised(tmp_path, monkeypatch):
    """A checkout with Windows line endings must give the same files as one without."""
    assert tool._lf(b"a\r\nb\n") == b"a\nb\n"
    lib_files = tool.installed_files(tool.lib_folder(tmp_path)) if False else None  # noqa: F841
    assert all(b"\r" not in data for data in tool.source_files().values())


def test_the_copy_imports_under_another_package_name(tmp_path, lib):
    """core/ and report/ use relative imports only, so lib/ can sit anywhere in a module."""
    code = (
        "import sys; sys.path.insert(0, %r); import lib.core, lib.report; "
        "print(sorted(lib.core.__all__)[:2])" % str(lib.parent)
    )
    completed = subprocess.run(
        [sys.executable, "-I", "-S", "-c", code], capture_output=True, text=True
    )
    assert completed.returncode == 0, completed.stderr
