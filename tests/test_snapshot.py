"""The whole JSON output, frozen for both demo databases.

After an intended change, rewrite the files and review the difference:

    UPDATE_SNAPSHOTS=1 pytest tests/test_snapshot.py
"""

import json
import os
import pathlib

from edition_readiness import TOOL_NAME, __version__
from edition_readiness.report import build_document, to_json

SNAPSHOTS = pathlib.Path(__file__).parent / "snapshots"


def test_json_snapshot(version, result):
    document = build_document(result, TOOL_NAME, __version__, "<generated_at>")
    document["tool_version"] = "<tool_version>"
    actual = json.loads(to_json(document))
    path = SNAPSHOTS / ("scan_v%s.json" % version[:2])
    if os.environ.get("UPDATE_SNAPSHOTS"):
        path.parent.mkdir(exist_ok=True)
        path.write_text(to_json(document), encoding="utf-8", newline="\n")
    assert path.exists(), "no snapshot; run once with UPDATE_SNAPSHOTS=1"
    assert actual == json.loads(path.read_text(encoding="utf-8"))
