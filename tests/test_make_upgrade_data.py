"""tools/make_upgrade_data.py: the lists of OCA modules and of OpenUpgrade renames.

GitHub is replaced by a small fake, so that nothing here uses the network, and a manifest or
a source file is only ever read as data.
"""

import importlib.util
import json
import pathlib
import re
import subprocess
import sys

import pytest

from edition_readiness.cli import data_path
from edition_readiness.core import parse_oca_modules, parse_openupgrade_renames

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "tools" / "make_upgrade_data.py"
_spec = importlib.util.spec_from_file_location("make_upgrade_data_tool", SCRIPT)
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

SHA_WEB = "a" * 40
SHA_WEB_18 = "9" * 40
SHA_SERVER = "b" * 40
SHA_ONLY_OFF = "c" * 40
SHA_OU_17 = "d" * 40
SHA_OU_18 = "e" * 40

APRIORI = """\
# A comment.
renamed_modules = {
    "note": "project_todo",
    "web_a": "web_b",
}
merged_modules = {
    "website_sale_digital": "website_sale",
}
raise SystemExit("never run")
"""


class FakeGitHub:
    """What the tool asks GitHub for, answered from a few made-up repositories."""

    def __init__(self):
        # repository -> branch -> (commit, {directory: manifest text, or None for no manifest})
        self.repos = {
            "web": {
                "17.0": (
                    SHA_WEB,
                    {
                        "web_ok": "# header\n{'name': 'ok', 'version': '17.0.1'}",
                        "web_off": "{'installable': False}",
                        "web_bad": "__import__('os').getcwd()",
                        "docs": None,
                        "shared": "{'name': 'shared'}",
                    },
                ),
                "18.0": (SHA_WEB_18, {"web_ok": "{'name': 'ok'}"}),
            },
            "server-tools": {
                "17.0": (SHA_SERVER, {"shared": "{'name': 'shared'}", "tool_x": "{'name': 'x'}"})
            },
            "only-off": {"17.0": (SHA_ONLY_OFF, {"never": "{'installable': False}"})},
            "no-branch": {"16.0": ("f" * 40, {"old": "{}"})},
        }
        self.archived = {"gone"}
        self.queries = []

    # the calls the tool makes
    def repositories(self):
        return sorted(self.repos)

    def graphql(self, query):
        self.queries.append(query)
        data = {}
        for alias, name, branch in re.findall(
            r'(r\d+): repository\(owner: "OCA", name: "([^"]+)"\) '
            r'\{ ref\(qualifiedName: "refs/heads/([^"]+)"\)',
            query,
        ):
            found = self.repos.get(name, {}).get(branch)
            if found is None:
                data[alias] = {"ref": None}
                continue
            commit, directories = found
            entries = [{"name": d, "type": "tree"} for d in directories]
            entries += [
                {"name": "setup", "type": "tree"},
                {"name": ".github", "type": "tree"},
                {"name": "README.md", "type": "blob"},
                {"name": "Bad Name", "type": "tree"},
            ]
            data[alias] = {"ref": {"target": {"oid": commit, "tree": {"entries": entries}}}}
        for alias, name, commit, directory in re.findall(
            r'(m\d+): repository\(owner: "OCA", name: "([^"]+)"\) '
            r'\{ object\(expression: "([0-9a-f]+):([^/"]+)/__manifest__\.py"\)',
            query,
        ):
            text = None
            for branches in self.repos.get(name, {}).values():
                if branches[0] == commit:
                    text = branches[1].get(directory)
            data[alias] = {"object": {"text": text} if text is not None else None}
        return data

    def rest(self, path, raw=False):
        self.queries.append(path)
        match = re.fullmatch(r"repos/OCA/OpenUpgrade/commits/(\d+\.\d)", path)
        if match:
            sha = {"17.0": SHA_OU_17, "18.0": SHA_OU_18}[match.group(1)]
            return {"sha": sha, "commit": {"committer": {"date": "2026-03-04T05:06:07Z"}}}
        assert raw and path.startswith("repos/OCA/OpenUpgrade/contents/%s?ref=" % tool.APRIORI_PATH)
        return APRIORI


# -- reading a file as data ------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        ("{'name': 'x'}", {"name": "x"}),
        ("# comment\n'''doc'''\n", None),
        ("# Copyright\n{'installable': False}\n", {"installable": False}),
        ("[]", None),
        ("", None),
        ("{'a': ", None),
        ("{'a': 1 + 2}", None),
        ("dict(a=1)", None),
        ("{'a': __import__('os')}", None),
    ],
)
def test_read_manifest(text, expected):
    assert tool.read_manifest(text) == expected


def test_a_manifest_is_never_executed(tmp_path):
    marker = tmp_path / "marker"
    text = "__import__('pathlib').Path(%r).write_text('x')" % str(marker)
    assert tool.read_manifest(text) is None
    assert not marker.exists()


@pytest.mark.parametrize(
    "manifest, installable",
    [
        ({}, True),
        ({"installable": True}, True),
        ({"installable": False}, False),
        ({"installable": 0}, False),
        ({"installable": None}, False),
    ],
)
def test_is_installable(manifest, installable):
    assert tool.is_installable(manifest) is installable


def test_the_directories_that_may_be_modules():
    entries = [
        {"name": "web_x", "type": "tree"},
        {"name": "a_1", "type": "tree"},
        {"name": "setup", "type": "tree"},
        {"name": "docs", "type": "tree"},
        {"name": ".github", "type": "tree"},
        {"name": "Mixed", "type": "tree"},
        {"name": "with-dash", "type": "tree"},
        {"name": "README", "type": "blob"},
        {"name": "z", "type": "tree"},
    ]
    assert tool.module_directories(entries) == ["a_1", "web_x", "z"]


def test_series_sort_numerically():
    assert sorted(["10.0", "9.0", "17.0"], key=tool.series_key) == ["9.0", "10.0", "17.0"]
    assert tool.iso_date("2026-01-02T03:04:05Z") == "2026-01-02T03:04:05+00:00"
    assert tool.iso_date("2026-01-02T03:04:05+00:00") == "2026-01-02T03:04:05+00:00"


# -- apriori.py ------------------------------------------------------------------------


def test_parse_apriori_reads_the_source_without_running_it():
    found = tool.parse_apriori(APRIORI)
    assert found == {
        "renamed_modules": {"note": "project_todo", "web_a": "web_b"},
        "merged_modules": {"website_sale_digital": "website_sale"},
    }
    assert list(found["renamed_modules"]) == sorted(found["renamed_modules"])


@pytest.mark.parametrize(
    "text, message",
    [
        ("renamed_modules = {}\n", "merged_modules is missing"),
        ("renamed_modules = {}\nmerged_modules = []\n", "merged_modules is missing"),
        ("renamed_modules = {'a': 'b'}\nmerged_modules = dict(a='b')\n", "not a plain literal"),
        ("renamed_modules = {'a': 1}\nmerged_modules = {}\n", "not a pair of names"),
        ("renamed_modules = {'a': 'a'}\nmerged_modules = {}\n", "not a change of name"),
        ("renamed_modules = {'A b': 'c'}\nmerged_modules = {}\n", "not a change of name"),
        ("renamed_modules = {\n", "cannot be read"),
    ],
)
def test_parse_apriori_refuses_what_it_does_not_understand(text, message):
    with pytest.raises(tool.FetchError, match=message):
        tool.parse_apriori(text)


# -- gh --------------------------------------------------------------------------------


class Runner:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, command, **options):
        self.calls.append((command, options))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        code, out, err = answer
        return subprocess.CompletedProcess(command, code, out, err)


def _github(*answers, attempts=3):
    runner = Runner(*answers)
    sleeps = []
    return tool.GitHub(runner, sleeps.append, attempts), runner, sleeps


def test_rest_and_graphql_calls():
    github, runner, _ = _github(
        (0, '{"a": 1}', ""), (0, "raw text", ""), (0, '{"data": {"x": 1}}', "")
    )
    assert github.rest("repos/x") == {"a": 1}
    assert github.rest("repos/y", raw=True) == "raw text"
    assert github.graphql("query { x }") == {"x": 1}
    assert runner.calls[0][0] == ["gh", "api", "repos/x"]
    assert runner.calls[1][0][:4] == ["gh", "api", "-H", "Accept: application/vnd.github.raw"]
    command, options = runner.calls[2]
    assert command == ["gh", "api", "graphql", "--input", "-"]
    assert json.loads(options["input"]) == {"query": "query { x }"}


def test_a_transient_failure_is_tried_again():
    github, runner, sleeps = _github((1, "", "HTTP 502 Bad Gateway"), (0, "[]", ""))
    assert github.rest("x") == []
    assert len(runner.calls) == 2 and sleeps == [10]


def test_a_failure_that_lasts_gives_up():
    github, runner, sleeps = _github(*[(1, "", "HTTP 503") for _ in range(3)])
    with pytest.raises(tool.FetchError, match="failed: HTTP 503"):
        github.rest("x")
    assert len(runner.calls) == 3 and sleeps == [10, 20]


def test_a_failure_that_will_not_pass_is_not_tried_again():
    github, runner, sleeps = _github((1, "", "HTTP 404 Not Found"))
    with pytest.raises(tool.FetchError, match="404"):
        github.rest("x")
    assert len(runner.calls) == 1 and sleeps == []


def test_without_the_github_cli():
    github, _, _ = _github(FileNotFoundError("gh"))
    with pytest.raises(tool.FetchError, match="GitHub CLI"):
        github.rest("x")


def test_graphql_without_data_is_an_error():
    github, _, _ = _github((0, '{"data": null, "errors": [{"message": "no"}]}', ""))
    with pytest.raises(tool.FetchError, match="no data"):
        github.graphql("query { x }")


def test_the_repositories_skip_what_is_not_an_addon_collection():
    def page(first, count, **flags):
        return [
            {"name": "r%03d" % (first + i), "archived": flags.get("archived", False)}
            for i in range(count)
        ]

    full = page(0, 100)
    last = [
        {"name": "OCB"},
        {"name": "OpenUpgrade"},
        {"name": "old", "archived": True},
        {"name": "web", "archived": False},
    ]
    github, runner, _ = _github((0, json.dumps(full), ""), (0, json.dumps(last), ""), attempts=1)
    names = github.repositories()
    assert names == sorted(["r%03d" % i for i in range(100)] + ["web"])
    assert "page=1" in runner.calls[0][0][-1] and "page=2" in runner.calls[1][0][-1]


# -- OCA -------------------------------------------------------------------------------


def test_one_version_of_oca():
    github, log = FakeGitHub(), []
    entry = tool.oca_version(github, github.repositories(), "17.0", "2026-02-02", log.append)
    assert entry == {
        "branch": "17.0",
        "fetched": "2026-02-02",
        "repos": {
            "server-tools": {"commit": SHA_SERVER, "modules": ["shared", "tool_x"]},
            "web": {"commit": SHA_WEB, "modules": ["shared", "web_ok"]},
        },
    }
    assert log[0] == "17.0: 3 repositories have the branch"
    assert "2 repositories with modules, 4 installable modules, 2 not installable" in log[1]
    assert any("left out: web/web_bad" in line for line in log)
    assert any("more than one repository: shared" in line for line in log)


def test_a_version_that_no_repository_has_is_empty_but_not_an_error():
    github = FakeGitHub()
    entry = tool.oca_version(github, github.repositories(), "19.0", "2026-02-02")
    assert entry == {"branch": "19.0", "fetched": "2026-02-02", "repos": {}}


def test_the_queries_are_in_batches(monkeypatch):
    monkeypatch.setattr(tool, "REPOSITORIES_PER_QUERY", 2)
    monkeypatch.setattr(tool, "MANIFESTS_PER_QUERY", 3)
    github = FakeGitHub()
    batched = tool.oca_version(github, github.repositories(), "17.0", "d")
    assert len(github.queries) > 2
    assert all(q.count("repository(") <= 3 for q in github.queries)
    monkeypatch.undo()
    plain = FakeGitHub()
    assert tool.oca_version(plain, plain.repositories(), "17.0", "d") == batched


def test_the_oca_file_is_written_in_one_line_for_each_repository_and_read_back():
    github = FakeGitHub()
    document = tool.build_oca(github, ["18.0", "17.0"], "2026-02-02", log=lambda message: None)
    assert list(document["versions"]) == ["17.0", "18.0"]
    text = tool.dump_oca(document)
    assert json.loads(text) == document
    web = [line for line in text.splitlines() if line.startswith('   "web":')]
    assert len(web) == 2 and SHA_WEB in web[0] and SHA_WEB_18 in web[1]
    # The tool and the package agree on the layout.
    parsed = parse_oca_modules(text)
    assert parsed["17.0"]["modules"]["web_ok"] == ("web",)
    assert parsed["17.0"]["modules"]["shared"] == ("server-tools", "web")
    assert parsed["18.0"]["commits"] == {"web": SHA_WEB_18}
    assert parsed["17.0"]["source"] == "https://github.com/OCA"


def test_merging_keeps_the_other_versions_in_order():
    github = FakeGitHub()
    existing = {"9.0": {"branch": "9.0", "fetched": "x", "repos": {}}, "20.0": {"branch": "20.0"}}
    document = tool.build_oca(github, ["17.0"], "d", existing, lambda message: None)
    assert list(document["versions"]) == ["9.0", "17.0", "20.0"]
    assert document["versions"]["20.0"] == {"branch": "20.0"}


# -- OpenUpgrade -----------------------------------------------------------------------


def test_one_version_of_openupgrade():
    entry = tool.openupgrade_version(FakeGitHub(), "17.0", "2026-02-02")
    assert entry == {
        "branch": "17.0",
        "commit": SHA_OU_17,
        "commit_date": "2026-03-04T05:06:07+00:00",
        "fetched": "2026-02-02",
        "renamed_modules": {"note": "project_todo", "web_a": "web_b"},
        "merged_modules": {"website_sale_digital": "website_sale"},
    }


def test_the_openupgrade_file_is_read_back_by_the_package():
    document = tool.build_openupgrade(FakeGitHub(), ["18.0", "17.0"], "2026-02-02")
    assert list(document["versions"]) == ["17.0", "18.0"]
    parsed = parse_openupgrade_renames(tool.dump_openupgrade(document))
    assert parsed["18.0"]["commit"] == SHA_OU_18
    assert parsed["17.0"]["renamed"]["note"] == "project_todo"
    assert parsed["17.0"]["merged"] == {"website_sale_digital": "website_sale"}
    assert parsed["17.0"]["source"] == "https://github.com/OCA/OpenUpgrade"


# -- the command line ------------------------------------------------------------------


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(tool, "GitHub", FakeGitHub)


def test_the_command_writes_the_oca_file(fake, tmp_path, capsys):
    out = tmp_path / "oca.json"
    assert (
        tool.main(["oca", "--version", "17.0", "--fetched", "2026-02-02", "--out", str(out)]) == 0
    )
    document = json.loads(out.read_text(encoding="utf-8"))
    assert list(document["versions"]) == ["17.0"]
    assert document["versions"]["17.0"]["fetched"] == "2026-02-02"
    assert "written:" in capsys.readouterr().err
    # A second version joins the first with --merge, and replaces it without.
    assert tool.main(["oca", "--version", "18.0", "--merge", "--out", str(out)]) == 0
    assert list(json.loads(out.read_text(encoding="utf-8"))["versions"]) == ["17.0", "18.0"]
    assert tool.main(["oca", "--version", "18.0", "--out", str(out)]) == 0
    assert list(json.loads(out.read_text(encoding="utf-8"))["versions"]) == ["18.0"]
    assert b"\r" not in out.read_bytes()


def test_the_command_writes_the_openupgrade_file(fake, tmp_path):
    out = tmp_path / "renames.json"
    assert tool.main(["openupgrade", "--version", "17.0", "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["versions"]["17.0"]["commit"] == SHA_OU_17


def test_a_failure_leaves_the_file_alone(monkeypatch, tmp_path, capsys):
    class Failing(FakeGitHub):
        def repositories(self):
            raise tool.FetchError("no luck")

    monkeypatch.setattr(tool, "GitHub", Failing)
    out = tmp_path / "oca.json"
    out.write_text("keep", encoding="utf-8")
    assert tool.main(["oca", "--version", "17.0", "--out", str(out)]) == 1
    assert out.read_text(encoding="utf-8") == "keep"
    assert "error: no luck" in capsys.readouterr().err


def test_a_bad_version_is_refused(fake, tmp_path, capsys):
    with pytest.raises(SystemExit) as stopped:
        tool.main(["oca", "--version", "seventeen", "--out", str(tmp_path / "x.json")])
    assert stopped.value.code == 2 and "must look like 18.0" in capsys.readouterr().err
    assert not (tmp_path / "x.json").exists()


def test_the_default_versions_are_those_the_package_serves():
    assert tool.DEFAULT_OCA_VERSIONS == ("16.0", "17.0", "18.0", "19.0", "20.0")
    assert tool.DEFAULT_OPENUPGRADE_VERSIONS == ("17.0", "18.0", "19.0", "20.0")
    assert (
        pathlib.Path(tool.DATA_DIRECTORY).resolve()
        == pathlib.Path(data_path("x.json")).resolve().parent
    )


def test_the_tool_runs_as_a_script():
    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--help"], capture_output=True, text=True
    )
    assert done.returncode == 0 and "openupgrade" in done.stdout


# -- the bundled files are what the tool writes ----------------------------------------


def _bundled_text(name):
    return pathlib.Path(data_path(name)).read_bytes().decode("utf-8").replace("\r\n", "\n")


def test_the_bundled_oca_file_is_in_the_layout_of_the_tool():
    text = _bundled_text("oca_modules.json")
    assert tool.dump_oca(json.loads(text)) == text


def test_the_bundled_renames_are_in_the_layout_of_the_tool():
    text = _bundled_text("openupgrade_renames.json")
    assert tool.dump_openupgrade(json.loads(text)) == text
