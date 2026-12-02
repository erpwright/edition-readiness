"""tools/check_mapping.py, the development script that checks the alternatives on GitHub.

Nothing here reaches the network: the script takes the function that fetches a page.
"""

import importlib.util
import io
import json
import pathlib
import urllib.error

import pytest

from edition_readiness.cli import data_path

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "tools" / "check_mapping.py"
_spec = importlib.util.spec_from_file_location("check_mapping_tool", SCRIPT)
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)

HEADER = "ee_module,versions,functional_area,alternatives,coverage,data_migration,"
HEADER += "effort_low_h,effort_high_h,gaps,reviewed\n"
TABLE = (
    HEADER
    + "alpha,16.0;17.0,Area,core:web;oca:web/web_responsive,partial,none,1,3,Gaps,no\n"
    + "beta,17.0,Area,oca:web/web_responsive;third_party:acme,partial,none,1,3,Gaps,no\n"
    + "gamma,16.0;17.0,Area,,none,none,1,3,Gaps,no\n"
)
RAW = "https://raw.githubusercontent.com/%s/%s/%s/%s/__manifest__.py"


def pages(**found):
    """A fake ``get``: the given ``url -> (status, text)``, and 404 for everything else."""

    def get(url):
        return found.get(url, (404, ""))

    return get


def manifest(text):
    return (200, text)


def test_collect_lists_each_lookup_once():
    checks, usages, ignored, rows_without = tool.collect(TABLE)
    assert checks == [
        ("core", "web", "16.0"),
        ("core", "web", "17.0"),
        ("oca", "web/web_responsive", "16.0"),
        ("oca", "web/web_responsive", "17.0"),
    ]
    assert len(usages) == 5  # alpha on two versions with two alternatives, beta with one
    assert ("beta", "17.0", "oca", "web/web_responsive") in usages
    assert ignored == 1  # third_party:acme
    assert rows_without == [("gamma", "16.0;17.0")]


def test_a_module_without_the_installable_key_is_installable():
    get = pages(
        **{RAW % ("OCA", "web", "16.0", "web_responsive"): manifest('{"version": "16.0.1"}')}
    )
    result = tool.check_module("oca", "web/web_responsive", "16.0", get)
    assert (result["status"], result["installable"], result["version"]) == ("ok", True, "16.0.1")


@pytest.mark.parametrize("value", ["False", "0"])
def test_installable_off_is_refused(value):
    url = RAW % ("OCA", "web", "17.0", "web_responsive")
    get = pages(**{url: manifest("{'installable': %s, 'version': '17.0.1'}" % value)})
    result = tool.check_module("oca", "web/web_responsive", "17.0", get)
    assert (result["status"], result["installable"]) == ("not_installable", False)


def test_core_modules_are_also_looked_for_in_odoo_addons():
    get = pages(
        **{RAW % ("odoo", "odoo", "17.0", "odoo/addons/base"): manifest("{'name': 'Base'}")}
    )
    assert tool.check_module("core", "base", "17.0", get)["status"] == "ok"
    assert tool.check_module("core", "web", "17.0", get)["status"] != "ok"


def test_a_comment_in_the_manifest_is_fine_and_code_is_never_run():
    url = RAW % ("OCA", "web", "16.0", "web_responsive")
    assert (
        tool.check_module("oca", "web/web_responsive", "16.0", pages(**{url: manifest("# c\n{}")}))[
            "status"
        ]
        == "ok"
    )
    hostile = manifest("__import__('os').system('echo no')")
    result = tool.check_module("oca", "web/web_responsive", "16.0", pages(**{url: hostile}))
    assert result["status"] == "unreadable"


def test_missing_branch_folder_and_manifest_are_told_apart():
    tree = "https://github.com/OCA/web/tree/16.0"
    reference = "web/web_responsive"
    assert tool.check_module("oca", reference, "16.0", pages())["status"] == "missing_branch"
    assert (
        tool.check_module("oca", reference, "16.0", pages(**{tree: (200, "")}))["status"]
        == "missing_folder"
    )
    folder = pages(**{tree + "/web_responsive": (200, "")})
    assert tool.check_module("oca", reference, "16.0", folder)["status"] == "missing_manifest"


def test_a_reference_without_a_repository_is_refused():
    assert tool.check_module("oca", "web_responsive", "16.0", pages())["status"] == "bad_reference"
    assert tool.check_module("oca", "web/a/b", "16.0", pages())["status"] == "bad_reference"


@pytest.mark.parametrize("status", [0, 403, 429, 500])
def test_an_unreachable_server_is_not_a_missing_module(status):
    url = RAW % ("OCA", "web", "16.0", "web_responsive")
    result = tool.check_module("oca", "web/web_responsive", "16.0", pages(**{url: (status, "x")}))
    assert result["status"] == "unreadable"
    assert result["status"] not in tool.FAILED


def _main(tmp_path, text, get, capsys):
    path = tmp_path / "map.csv"
    path.write_text(text, encoding="utf-8")
    code = tool.main(["--csv", str(path), "--workers", "2"], get=get)
    return code, capsys.readouterr().out


def test_exit_status_and_summary(tmp_path, capsys):
    good = '{"version": "1"}'
    urls = {
        RAW % ("odoo", "odoo", "16.0", "addons/web"): manifest(good),
        RAW % ("odoo", "odoo", "17.0", "addons/web"): manifest(good),
        RAW % ("OCA", "web", "16.0", "web_responsive"): manifest(good),
        RAW % ("OCA", "web", "17.0", "web_responsive"): manifest(good),
    }
    code, out = _main(tmp_path, TABLE, pages(**urls), capsys)
    assert code == 0
    assert "2 modules on 4 (module, branch) lookups, used 5 times" in out
    assert "4 ok, 0 failed, 0 could not be checked" in out
    assert "1 alternatives of another kind; 1 rows without any alternative" in out

    urls[RAW % ("OCA", "web", "17.0", "web_responsive")] = manifest("{'installable': False}")
    code, out = _main(tmp_path, TABLE, pages(**urls), capsys)
    assert code == 1
    assert "FAILED:" in out
    assert "oca:web/web_responsive on 17.0: not_installable (used by alpha 17.0, beta 17.0)" in out

    urls[RAW % ("OCA", "web", "17.0", "web_responsive")] = (503, "")
    code, out = _main(tmp_path, TABLE, pages(**urls), capsys)
    assert code == 2 and "COULD NOT BE CHECKED:" in out and "FAILED:" not in out

    urls[RAW % ("OCA", "web", "16.0", "web_responsive")] = (404, "")
    code, _out = _main(tmp_path, TABLE, pages(**urls), capsys)
    assert code == 1, "a missing module outranks one that could not be checked"


def test_the_json_file(tmp_path, capsys):
    path = tmp_path / "result.json"
    table = tmp_path / "map.csv"
    table.write_text(TABLE, encoding="utf-8")
    tool.main(["--csv", str(table), "--json-out", str(path)], get=pages())
    capsys.readouterr()
    results = json.loads(path.read_text(encoding="utf-8"))["results"]
    assert len(results) == 4 and {r["status"] for r in results} == {"missing_branch"}


def test_the_bundled_table_is_read_in_full():
    with open(data_path("ee_ce_map.csv"), encoding="utf-8") as handle:
        checks, usages, ignored, rows_without = tool.collect(handle.read())
    assert {source for source, _reference, _branch in checks} == {"core", "oca"}
    assert {branch for _source, _reference, branch in checks} == {"16.0", "17.0"}
    assert len(usages) > len(checks) > 50
    assert ignored == 0 and rows_without


def test_the_token_goes_to_raw_github_only(monkeypatch):
    seen = []

    class Reply(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def urlopen(request, timeout):
        seen.append(dict(request.unredirected_hdrs))
        return Reply(b"{}")

    monkeypatch.setattr(tool.urllib.request, "urlopen", urlopen)
    assert tool.fetch(RAW % ("OCA", "web", "16.0", "x"), token="secret") == (200, "{}")
    assert tool.fetch("https://github.com/OCA/web/tree/16.0", token="secret") == (200, "{}")
    assert tool.fetch(RAW % ("OCA", "web", "16.0", "x")) == (200, "{}")
    assert seen[0] == {"Authorization": "token secret"}
    assert seen[1] == {} and seen[2] == {}


def test_fetch_gives_up_on_a_missing_page_at_once_and_retries_a_busy_one(monkeypatch):
    calls = []

    def urlopen(request, timeout):
        calls.append(request.full_url)
        code = 404 if "missing" in request.full_url else 503
        raise urllib.error.HTTPError(request.full_url, code, "x", {}, None)

    monkeypatch.setattr(tool.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(tool.time, "sleep", lambda seconds: None)
    assert tool.fetch("https://github.com/missing")[0] == 404 and len(calls) == 1
    assert tool.fetch("https://github.com/busy")[0] == 503 and len(calls) == 4
