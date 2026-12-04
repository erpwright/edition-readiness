"""tools/check_dist.py, the development script that checks what a release carries."""

import importlib.util
import pathlib
import tarfile
import zipfile

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "tools" / "check_dist.py"
_spec = importlib.util.spec_from_file_location("check_dist_tool", SCRIPT)
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

DATA = ["branding.json", "ce_modules.json", "ee_ce_map.csv", "effort_weights.json"]
DATA += ["ce_license_exceptions.csv", "oca_modules.json", "openupgrade_renames.json"]


def wheel_members():
    names = ["edition_readiness/__init__.py", "edition_readiness/cli.py"]
    names += ["edition_readiness/core/__init__.py", "edition_readiness/report/__init__.py"]
    names += ["edition_readiness/data/" + name for name in DATA]
    dist = "edition_readiness-0.1.0.dist-info/"
    names += [dist + "METADATA", dist + "WHEEL", dist + "RECORD", dist + "entry_points.txt"]
    names += [dist + "licenses/LICENSE", dist + "licenses/LICENSE.GPL-3"]
    return {name: 100 for name in names}


def sdist_members():
    names = ["edition_readiness/__init__.py", "edition_readiness/cli.py"]
    names += ["edition_readiness/data/" + name for name in DATA]
    names += ["PKG-INFO", "pyproject.toml", "README.md", "CHANGELOG.md", "LICENSE"]
    names += ["LICENSE.GPL-3", "setup.cfg", "MANIFEST.in"]
    names += ["edition_readiness.egg-info/SOURCES.txt", "edition_readiness.egg-info/PKG-INFO"]
    return {name: 100 for name in names}


def test_a_clean_wheel_and_sdist_pass():
    assert tool.problems("wheel", wheel_members()) == []
    assert tool.problems("sdist", sdist_members()) == []


def test_files_that_must_not_ship_are_found():
    for kind, members in (("wheel", wheel_members()), ("sdist", sdist_members())):
        for leak in (
            "tests/fixtures/demo_db.py",
            "_private/notes.md",
            "out/report.html",
            "tools/sync_core.py",
            "docker-compose.yml",
            "edition_readiness/data/secret.txt",
            "edition_readiness/__pycache__/cli.cpython-310.pyc",
        ):
            found = tool.problems(kind, {**members, leak: 10})
            assert any(leak in problem for problem in found), (kind, leak)


def test_a_large_file_is_found():
    members = wheel_members()
    members["edition_readiness/data/ce_modules.json"] = tool.MAX_BYTES + 1
    assert any("larger than" in problem for problem in tool.problems("wheel", members))


def test_a_missing_file_is_found():
    for kind, members in (("wheel", wheel_members()), ("sdist", sdist_members())):
        members.pop("edition_readiness/data/ee_ce_map.csv")
        assert tool.problems(kind, members) == ["missing: edition_readiness/data/ee_ce_map.csv"]
    members = wheel_members()
    members.pop("edition_readiness-0.1.0.dist-info/licenses/LICENSE.GPL-3")
    assert any("LICENSE.GPL-3" in problem for problem in tool.problems("wheel", members))


def test_read_members_and_the_tag(tmp_path, capsys):
    wheel = tmp_path / "edition_readiness-0.1.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for name in wheel_members():
            archive.writestr(name, "x")
    sdist = tmp_path / "edition_readiness-0.1.0.tar.gz"
    with tarfile.open(sdist, "w:gz") as archive:
        for name in sdist_members():
            source = tmp_path / "member"
            source.write_text("x")
            archive.add(source, arcname="edition_readiness-0.1.0/" + name)
    assert tool.read_members(str(wheel))[:2] == ("wheel", "0.1.0")
    assert tool.read_members(str(sdist))[:2] == ("sdist", "0.1.0")
    assert tool.main([str(wheel), str(sdist), "--tag", "v0.1.0"]) == 0
    assert tool.main([str(wheel), str(sdist), "--tag", "v0.2.0"]) == 1
    assert "does not match the tag" in capsys.readouterr().out
    assert tool.main([str(wheel)]) == 1
