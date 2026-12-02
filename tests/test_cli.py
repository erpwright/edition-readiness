"""The command line, run as a user runs it."""

import json
import subprocess
import sys

import pytest
from psycopg2.extensions import parse_dsn

from edition_readiness import __version__


def run(*arguments, env=None):
    return subprocess.run(
        [sys.executable, "-m", "edition_readiness.cli", *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


def test_scan_writes_both_reports(version, demo_dsns, tmp_path):
    html_path = tmp_path / "new folder" / "report.html"
    json_path = tmp_path / "report.json"
    completed = run(
        "scan",
        "--dsn",
        demo_dsns[version],
        "--out",
        str(html_path),
        "--json",
        str(json_path),
        "--title",
        "Demo Co readiness",
    )
    assert completed.returncode == 0, completed.stderr
    assert "Enterprise applications with data: 3 of 5" in completed.stdout
    page = html_path.read_text(encoding="utf-8")
    assert page.startswith("<!DOCTYPE html>") and "Demo Co readiness" in page
    assert 'id="next-steps"' in page, "branding is full by default"
    assert '<a href="mailto:hello@erpwright.com">' in page
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["overview"]["series"] == version
    assert data["generated_at"].endswith("+00:00")
    assert data["tool_version"] == __version__


def test_connection_from_environment_variables(demo_dsns, tmp_path):
    import os

    parts = parse_dsn(demo_dsns["17.0"])
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    env.update(
        PGHOST=parts["host"],
        PGPORT=parts["port"],
        PGUSER=parts["user"],
        PGPASSWORD=parts["password"],
        PGDATABASE=parts["dbname"],
    )
    completed = run("scan", "--json", str(tmp_path / "r.json"), env=env)
    assert completed.returncode == 0, completed.stderr


def test_options_reach_the_audit(demo_dsns, tmp_path, weights):
    heavy = dict(weights, fixed_hours={"low": 1000, "high": 2000})
    weights_path = tmp_path / "weights.json"
    weights_path.write_text(json.dumps(heavy), encoding="utf-8")
    mapping_path = tmp_path / "map.csv"
    mapping_path.write_text(
        "ee_module,versions,functional_area,alternatives,coverage,data_migration,"
        "effort_low_h,effort_high_h,gaps,reviewed\n"
        "helpdesk,17.0,Services,third_party:demo_desk,full,light,1,2,None known,yes\n",
        encoding="utf-8",
    )
    json_path = tmp_path / "r.json"
    html_path = tmp_path / "r.html"
    completed = run(
        "scan",
        "--dsn",
        demo_dsns["17.0"],
        "--json",
        str(json_path),
        "--out",
        str(html_path),
        "--weights",
        str(weights_path),
        "--mapping",
        str(mapping_path),
        "--estimate-counts",
        "--timeout",
        "30",
        "--branding",
        "none",
    )
    assert completed.returncode == 0, completed.stderr
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["options"]["estimate_counts"] is True
    assert data["effort"]["lines"][0]["low_h"] == 1000
    apps = {a["module"]: a for a in data["enterprise_applications"]}
    assert apps["helpdesk"]["mapping"]["reviewed"] is True
    assert apps["documents"]["mapping"] is None
    page = html_path.read_text(encoding="utf-8")
    assert "ERPwright" not in page and "hello@erpwright.com" not in page


@pytest.mark.parametrize(
    "arguments, code, message",
    [
        ((), 2, "required"),
        (("scan", "--dsn", "dbname=x"), 2, "--out and --json"),
        (("scan", "--dsn", "dbname=x", "--out", "x.html", "--timeout", "0"), 2, "above 0"),
        (("scan", "--dsn", "dbname=x", "--out", "x.html", "--branding", "loud"), 2, "invalid"),
        (
            (
                "scan",
                "--dsn",
                "host=127.0.0.1 port=1 dbname=x connect_timeout=3",
                "--out",
                "x.html",
            ),
            1,
            "could not connect",
        ),
        (
            ("scan", "--dsn", "dbname=x", "--out", "x.html", "--mapping", "absent.csv"),
            1,
            "Cannot read mapping file",
        ),
    ],
)
def test_errors(arguments, code, message):
    completed = run(*arguments)
    assert completed.returncode == code, completed.stderr
    assert message in completed.stderr
    assert "Traceback" not in completed.stderr


def test_no_connection_information(tmp_path):
    import os

    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    completed = run("scan", "--out", str(tmp_path / "r.html"), env=env)
    assert completed.returncode == 2 and "--dsn" in completed.stderr


def test_wrong_database_leaves_no_report(admin_dsn, tmp_path):
    out = tmp_path / "r.html"
    completed = run("scan", "--dsn", admin_dsn, "--out", str(out))
    assert completed.returncode == 1
    assert "was not found" in completed.stderr and "Traceback" not in completed.stderr
    assert not out.exists()


def test_version_flag():
    completed = run("--version")
    assert completed.stdout.strip() == "edition-readiness %s" % __version__
