"""Reads the role set-up statements from the README, so that what users copy is tested."""

import pathlib
import re

README = pathlib.Path(__file__).resolve().parent.parent / "README.md"


def readonly_role_statements(database, role, password):
    text = README.read_text(encoding="utf-8")
    block = re.search(r"<!-- readonly-role-sql -->\s*```sql\n(.*?)```", text, re.DOTALL)
    assert block, "the README lost its marked SQL block"
    sql = "\n".join(
        line for line in block.group(1).splitlines() if not line.lstrip().startswith("--")
    )
    sql = (
        sql.replace("your_database", '"%s"' % database)
        .replace("readiness_ro", role)
        .replace("change-me", password)
    )
    return [statement.strip() for statement in sql.split(";") if statement.strip()]
