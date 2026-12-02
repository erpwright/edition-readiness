"""The mapping table."""

import csv

import pytest

from edition_readiness.cli import data_path
from edition_readiness.core import AuditError, load_mapping, parse_mapping
from edition_readiness.core.mapping import COLUMNS, lookup

from .conftest import by_name

HEADER = ",".join(COLUMNS) + "\n"
ROW = "demo,16.0;17.0,Area,core:web;oca:web/web_responsive,partial,none,1,3,Gaps,no\n"


def test_bundled_table(mapping):
    with open(data_path("ee_ce_map.csv"), encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 45
    assert len({row["ee_module"] for row in rows}) == 35
    assert {row["reviewed"] for row in rows} == {"no"}
    assert not any(entry["reviewed"] for entry in mapping.values())
    # One entry per module and version: the loader refuses a pair listed twice.
    assert len(mapping) == 70
    assert {version for _module, version in mapping} == {"16.0", "17.0"}


def test_lookup_by_module_and_version(mapping):
    assert lookup(mapping, "stock_barcode", "16.0")["coverage"] == "partial"
    on_17 = lookup(mapping, "stock_barcode", "17.0")
    assert (on_17["coverage"], on_17["alternatives"]) == ("none", [])
    assert lookup(mapping, "helpdesk", "18.0") is None
    assert lookup(mapping, "no_such_module", "17.0") is None


def test_alternatives_are_parsed():
    entry = parse_mapping(HEADER + ROW)[("demo", "17.0")]
    assert entry["alternatives"] == [
        {"source": "core", "reference": "web"},
        {"source": "oca", "reference": "web/web_responsive"},
    ]
    assert (entry["effort_low_h"], entry["effort_high_h"], entry["reviewed"]) == (1, 3, False)


def test_byte_order_mark_from_spreadsheet_programs(tmp_path):
    path = tmp_path / "map.csv"
    path.write_text(HEADER + ROW, encoding="utf-8-sig")
    assert ("demo", "16.0") in load_mapping(str(path))


@pytest.mark.parametrize(
    "text, message",
    [
        ("ee_module,versions\ndemo,17.0\n", "lacks column"),
        (HEADER + ROW + ROW, "listed twice"),
        (HEADER + ROW.replace("partial", "most"), "coverage"),
        (HEADER + ROW.replace(",none,1", ",some,1"), "data_migration"),
        (HEADER + ROW.replace(",1,3,", ",5,3,"), "exceeds"),
        (HEADER + ROW.replace(",1,3,", ",x,3,"), "must be a number"),
        (HEADER + ROW.replace(",1,3,", ",nan,3,"), "zero or more"),
        (HEADER + ROW.replace("core:web;", "web;"), "alternative"),
        (HEADER + ROW.replace(",no\n", ",maybe\n"), "reviewed"),
    ],
)
def test_invalid_tables_are_rejected(text, message):
    with pytest.raises(AuditError, match=message):
        parse_mapping(text)


def test_missing_file(tmp_path):
    with pytest.raises(AuditError, match="Cannot read mapping file"):
        load_mapping(str(tmp_path / "absent.csv"))


def test_mapping_applied_to_applications(result):
    applications = by_name(result.enterprise_applications)
    helpdesk = applications["helpdesk"]
    assert helpdesk.mapping["alternatives"] == [
        {"source": "oca", "reference": "helpdesk/helpdesk_mgmt"}
    ]
    assert helpdesk.mapping_note == ""


def test_version_specific_row_reaches_the_report(version, result):
    barcode = by_name(result.enterprise_technical_modules)["stock_barcode"]
    assert barcode.mapping["coverage"] == ("partial" if version == "16.0" else "none")


def test_application_without_a_row(demo_dsns, weights):
    from edition_readiness.cli import connect
    from edition_readiness.core import run_audit

    connection = connect(demo_dsns["17.0"])
    try:
        result = run_audit(connection.cursor(), {}, weights, license_exceptions={}, ce_modules={})
    finally:
        connection.close()
    for application in result.enterprise_applications:
        assert application.mapping is None
        assert application.mapping_note == "No mapping yet — manual review"
