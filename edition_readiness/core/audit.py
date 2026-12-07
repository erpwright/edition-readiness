"""Runs the audit and assembles the result."""

import dataclasses
import re

from . import catalog, effort, studio, upgrade
from .counting import Counter
from .db import NO_ACCESS, TIMEOUT, Database, is_safe_identifier
from .errors import AuditError
from .mapping import NO_MAPPING_TEXT, lookup
from .modules import (
    CATEGORIES,
    ENTERPRISE,
    ENTERPRISE_LICENSE,
    ODOO_COMMUNITY,
    STUDIO_MODULE,
    apply_ce_modules,
    apply_license_exceptions,
    dependents_of,
    load_dependencies,
    load_modules,
    related_applications,
)
from .notices import Notices
from .results import (
    Application,
    AuditResult,
    Count,
    DataFootprint,
    DependentModule,
    ModuleInfo,
    Overview,
    ReclassifiedModule,
    RemovedField,
    RemovedModel,
    Summary,
    TechnicalModule,
)
from .schema import COLUMN_OK, TABLE_MISSING, TABLE_OK, TABLE_VIEW, Schema

TESTED_SERIES = ("16.0", "17.0")
# Count problems that leave open whether there is any data.
_UNKNOWN = "unknown"
_UNVERIFIED_PROBLEMS = (NO_ACCESS, TIMEOUT, _UNKNOWN)
UNSUPPORTED_NAME = "unsupported_name"

EDITION_ENTERPRISE = "enterprise"
EDITION_COMMUNITY = "community"
EDITION_UNCLEAR = "unclear"


@dataclasses.dataclass
class AuditOptions:
    estimate_counts: bool = False


def _any_present(*counts):
    return any(c is not None and c.present is True for c in counts)


def _same(storage, count, size, note):
    """A field whose stored and filled counts are the same figure."""
    return (storage, count, count, size, note)


def series_of(version):
    match = re.search(r"(\d+)\.(\d+)", version or "")
    return "%s.%s" % match.groups() if match else ""


def run_audit(
    cursor,
    mapping,
    weights,
    options=None,
    isolate=None,
    *,
    license_exceptions,
    ce_modules,
    upgrade_data=None,
    target=None,
):
    """Audit the database behind ``cursor`` and return an :class:`AuditResult`.

    ``mapping`` comes from :func:`parse_mapping`, ``weights`` from
    :func:`parse_weights`. See :class:`~.db.Database` for ``isolate``.

    ``license_exceptions`` comes from :func:`parse_license_exceptions`. It is
    required so that a host cannot leave it out by accident and report Community
    modules as Enterprise; pass ``{}`` to apply no exception. ``ce_modules`` comes from
    :func:`parse_ce_modules`, for the same reason: without it, official Community modules
    whose author is not Odoo S.A. are not recognised. Pass ``{}`` to recognise by author only.

    ``upgrade_data`` (an :class:`~.upgrade_data.UpgradeData`) switches on the upgrade
    readiness part: without it the result says that the part was not run. ``target`` is the
    version to prepare for, such as ``"18.0"``; by default the next major version. A target
    that the data cannot serve is an :class:`AuditError`, raised before the database is read
    further.
    """
    audit = _Audit(
        cursor,
        mapping,
        weights,
        license_exceptions,
        ce_modules,
        options or AuditOptions(),
        isolate,
        upgrade_data,
        target,
    )
    return audit.run()


class _Audit:
    def __init__(
        self,
        cursor,
        mapping,
        weights,
        license_exceptions,
        ce_modules,
        options,
        isolate,
        upgrade_data,
        target,
    ):
        self.upgrade_data = upgrade_data
        self.requested_target = target
        self.mapping = mapping
        self.license_exceptions = license_exceptions
        self.ce_modules = ce_modules
        self.weights = effort.parse_weights(weights)
        self.options = options
        self.db = Database(cursor, isolate)
        self.schema = Schema(self.db)
        self.schema.check_required()
        self.notices = Notices()
        self.counter = Counter(self.db, self.schema, self.notices, options.estimate_counts)

    # -- modules ---------------------------------------------------------------

    def _load_modules(self):
        self.modules = load_modules(self.db, self.schema)
        if "base" not in self.modules:
            raise AuditError("Module base is not installed: this is not an Odoo database.")
        self.series = series_of(self.modules["base"]["version"])
        # Before anything else: it decides what counts as Enterprise from here on.
        self.reclassified = apply_license_exceptions(
            self.modules, self.series, self.license_exceptions
        )
        self.ce_entry = self.ce_modules.get(self.series)
        self.recognised_by_name = (
            apply_ce_modules(self.modules, self.ce_entry["modules"]) if self.ce_entry else []
        )
        self.graph = load_dependencies(self.db, self.modules)
        self.real_modules = set(self.modules) - {STUDIO_MODULE}
        self.enterprise = {
            n for n in self.real_modules if self.modules[n]["category"] == ENTERPRISE
        }
        self.dependents = dependents_of(self.enterprise, self.modules, self.graph)
        self.removal_set = self.enterprise | set(self.dependents)
        self.applications = sorted(n for n in self.enterprise if self.modules[n]["application"])
        self.related = {
            n: related_applications(n, set(self.applications), self.graph)
            for n in sorted(self.enterprise - set(self.applications))
        }

    def _application_of(self, module):
        if module in self.applications:
            return module
        related = self.related.get(module)
        return related[0] if related else None

    def _ce_module_list(self):
        entry = self.ce_entry
        if entry is None:
            return {
                "available": False,
                "series": self.series,
                "source": "",
                "branch": "",
                "commit": "",
                "fetched": "",
                "listed_modules": 0,
                "recognised_by_name": [],
            }
        return {
            "available": True,
            "series": self.series,
            "source": entry["source"],
            "branch": entry["branch"],
            "commit": entry["commit"],
            "fetched": entry["fetched"],
            "listed_modules": len(entry["modules"]),
            "recognised_by_name": self.recognised_by_name,
        }

    def _reclassified_modules(self):
        return [
            ReclassifiedModule(
                module=name,
                title=self.modules[name]["title"],
                declared_license=self.modules[name]["license"],
                treated_as=ODOO_COMMUNITY,
                reason=entry["reason"],
                evidence=entry["evidence"],
                checked=entry["checked"],
            )
            for name, entry in sorted(self.reclassified.items())
        ]

    def _overview(self):
        series = self.series
        if series not in TESTED_SERIES:
            self.notices.add(
                "Version %s has not been tested. This release is tested on %s only; "
                "check the results by hand." % (series or "(unknown)", " and ".join(TESTED_SERIES))
            )
        has_license = any(
            self.modules[n]["license"] == ENTERPRISE_LICENSE for n in self.real_modules
        )
        web_enterprise = "web_enterprise" in self.real_modules
        if web_enterprise or self.applications:
            edition = EDITION_ENTERPRISE
        elif self.enterprise:
            edition = EDITION_UNCLEAR
            self.notices.add(
                "Module(s) licensed %s are installed (%s), but web_enterprise is not and none "
                "of them is an application. They do not match the list of Community modules "
                "that declare this licence. Review them before treating this database as "
                "Enterprise." % (ENTERPRISE_LICENSE, ", ".join(sorted(self.enterprise)))
            )
        else:
            edition = EDITION_COMMUNITY
        by_category = {category: 0 for category in CATEGORIES}
        for name in self.real_modules:
            by_category[self.modules[name]["category"]] += 1
        return Overview(
            series=series,
            base_version=self.modules["base"]["version"],
            edition=edition,
            enterprise_license_installed=has_license,
            web_enterprise_installed=web_enterprise,
            installed_modules=len(self.real_modules),
            modules_by_category=by_category,
        )

    # -- grouped counts --------------------------------------------------------

    def _source_readable(self, table, columns):
        """True: usable. False: the table or column does not exist. None: no access."""
        status = self.schema.table_status(table)
        if status == NO_ACCESS or any(
            self.schema.column_status(table, c) == NO_ACCESS for c in columns
        ):
            self.notices.add_unreadable(table)
            return None
        return self.schema.has_columns(table, *columns)

    def _grouped(self, table, columns, sql, models, operation):
        """Rows of a GROUP BY query over ``models``, or None if they cannot be known."""
        if not models:
            return []
        readable = self._source_readable(table, columns)
        if readable is None:
            return None
        if not readable:
            return []
        rows, problem = self.db.guarded(sql, (list(models),))
        if problem == NO_ACCESS:
            self.notices.add_unreadable(table)
        elif problem is not None:
            self.notices.add_timeout(operation)
        return rows

    def _attachments_by_model(self, models):
        size = "NULL"
        if self.schema.has_column("ir_attachment", "file_size"):
            size = "sum(a.file_size)"
        rows = self._grouped(
            "ir_attachment",
            ("res_model",),
            "SELECT a.res_model, count(*), %s FROM ir_attachment a "
            "WHERE a.res_model = ANY(%%s) GROUP BY a.res_model" % size,
            models,
            "attachment counts per model",
        )
        if rows is None:
            return None
        return {model: (count, int(total or 0)) for model, count, total in rows}

    def _attachments_by_field(self, models):
        size = "NULL"
        if self.schema.has_column("ir_attachment", "file_size"):
            size = "sum(a.file_size)"
        rows = self._grouped(
            "ir_attachment",
            ("res_model", "res_field"),
            "SELECT a.res_model, a.res_field, count(*), %s FROM ir_attachment a "
            "WHERE a.res_model = ANY(%%s) AND a.res_field IS NOT NULL "
            "GROUP BY a.res_model, a.res_field" % size,
            models,
            "attachment counts per binary field",
        )
        if rows is None:
            return None
        return {(model, field): (count, int(total or 0)) for model, field, count, total in rows}

    def _messages_by_model(self, models):
        rows = self._grouped(
            "mail_message",
            ("model",),
            "SELECT m.model, count(*) FROM mail_message m WHERE m.model = ANY(%s) GROUP BY m.model",
            models,
            "message counts per model",
        )
        if rows is None:
            return None
        return {model: count for model, count in rows}

    # -- removed models --------------------------------------------------------

    def _table_status(self, table):
        if not is_safe_identifier(table):
            return UNSUPPORTED_NAME
        return self.schema.table_status(table)

    def _removed_models(self):
        removed = catalog.removed_models(self.db, self.schema, self.real_modules, self.removal_set)
        # Every removed model matters for Studio risks, transient ones included.
        self.removed_model_names = set(removed)
        persistent = [removed[m] for m in sorted(removed) if not removed[m]["transient"]]
        names = [info["model"] for info in persistent]
        self.counter.known_models = names
        attachments = self._attachments_by_model(names)
        messages = self._messages_by_model(names)

        with_table, without_table = [], []
        for info in persistent:
            model = info["model"]
            table = catalog.table_name(model)
            status = self._table_status(table)
            if status == TABLE_OK:
                rows, user_rows = self.counter.table_counts(table, model)
            elif status == NO_ACCESS:
                rows = user_rows = self.counter.unreadable(table)
            else:
                rows = user_rows = None
            if attachments is None:
                attachment_count, attachment_bytes = Count(problem=_UNKNOWN), None
            else:
                number, attachment_bytes = attachments.get(model, (0, 0))
                attachment_count = Count.exact(number)
            if messages is None:
                message_count = Count(problem=_UNKNOWN)
            else:
                message_count = Count.exact(messages.get(model, 0))
            has_stored_data = _any_present(rows, attachment_count, message_count)
            has_data = _any_present(user_rows, attachment_count, message_count)
            result = RemovedModel(
                model=model,
                label=info["label"],
                table=table,
                table_status=status,
                defined_by=info["defined_by"],
                declared_by=info["declared_by"],
                enterprise_only=all(m in self.enterprise for m in info["declared_by"]),
                application=self._application_of(info["defined_by"]),
                rows=rows,
                user_rows=user_rows,
                attachments=attachment_count,
                attachment_bytes=attachment_bytes,
                messages=message_count,
                has_data=has_data,
                has_stored_data=has_stored_data,
            )
            if status in (TABLE_MISSING, TABLE_VIEW, UNSUPPORTED_NAME):
                without_table.append(result)
            else:
                with_table.append(result)

        with_table.sort(
            key=lambda r: (-(r.user_rows.value or 0), -(r.rows.value or 0), not r.has_data, r.model)
        )
        return with_table, without_table

    # -- removed fields --------------------------------------------------------

    def _removed_fields(self):
        """Fields removed from models that survive and that store something."""
        transient = catalog.transient_models(self.db, self.schema)
        candidates = []
        for info in catalog.removed_fields(
            self.db, self.schema, self.real_modules, self.removal_set
        ):
            model = info["model"]
            if model in self.removed_model_names or model in transient:
                continue
            if info["type"] == "one2many":
                continue
            if self._table_status(catalog.table_name(model)) not in (TABLE_OK, NO_ACCESS):
                continue
            candidates.append(info)

        # (model, field) -> (storage, stored Count, filled Count, bytes, note)
        values = {}
        columns_by_table = {}
        binaries = []
        for info in candidates:
            key = (info["model"], info["field"])
            table = catalog.table_name(info["model"])
            if info["type"] == "many2many":
                values[key] = self._relation_values(info["relation_table"])
            elif not is_safe_identifier(info["field"]):
                values[key] = _same(
                    "none",
                    Count(problem="unsupported_name"),
                    None,
                    "Unsupported column name; not counted",
                )
            elif (
                self.schema.table_status(table) == NO_ACCESS
                or self.schema.column_status(table, info["field"]) == NO_ACCESS
            ):
                values[key] = _same(
                    "column", self.counter.unreadable(table), None, "No read access"
                )
            elif self.schema.column_status(table, info["field"]) == COLUMN_OK:
                columns_by_table.setdefault(table, []).append(info)
            elif info["type"] == "binary":
                binaries.append(info)
            else:
                values[key] = _same("none", Count(problem="no_column"), None, "No database column")

        for table in sorted(columns_by_table):
            infos = columns_by_table[table]
            counts = self.counter.column_values(table, [(i["field"], i["type"]) for i in infos])
            for info in infos:
                stored, filled = counts[info["field"]]
                values[(info["model"], info["field"])] = ("column", stored, filled, None, "")

        stored = self._attachments_by_field(sorted({i["model"] for i in binaries}))
        for info in binaries:
            key = (info["model"], info["field"])
            if stored is None:
                values[key] = _same("attachment", Count(problem=_UNKNOWN), None, "Not counted")
            else:
                number, size = stored.get(key, (0, 0))
                values[key] = _same("attachment", Count.exact(number), size, "")

        result = []
        for info in candidates:
            storage, count, filled, size, note = values[(info["model"], info["field"])]
            result.append(
                RemovedField(
                    model=info["model"],
                    field=info["field"],
                    type=info["type"],
                    defined_by=info["defined_by"],
                    declared_by=info["declared_by"],
                    application=self._application_of(info["defined_by"]),
                    storage=storage,
                    relation_table=info["relation_table"] if info["type"] == "many2many" else "",
                    values=count,
                    filled_values=filled,
                    attachment_bytes=size,
                    note=note,
                    has_data=filled.present is True,
                    has_stored_data=count.present is True,
                )
            )
        result.sort(key=lambda f: (not f.has_data, -(f.values.value or 0), f.model, f.field))
        return result

    def _relation_values(self, relation_table):
        if not relation_table:
            return _same(
                "relation_table",
                Count(problem="no_relation_table"),
                None,
                "Relation table not recorded; skipped",
            )
        status = self._table_status(relation_table)
        if status == TABLE_OK:
            return _same("relation_table", self.counter.table_rows(relation_table), None, "")
        if status == NO_ACCESS:
            return _same(
                "relation_table", self.counter.unreadable(relation_table), None, "No read access"
            )
        return _same(
            "relation_table",
            Count(problem="no_relation_table"),
            None,
            "Relation table not found; skipped",
        )

    # -- applications ------------------------------------------------------------

    def _footprint(self, models, fields):
        footprint = DataFootprint()
        for model in models:
            footprint.models_with_data += int(model.has_data)
            footprint.models_with_stored_data += int(model.has_stored_data)
            if model.rows is not None:
                footprint.records += model.rows.value or 0
                footprint.records_estimated |= model.rows.estimate
                footprint.records_unknown |= model.rows.value is None
            if model.user_rows is not None:
                footprint.user_records += model.user_rows.value or 0
                footprint.user_records_estimated |= model.user_rows.estimate
                footprint.user_records_unknown |= model.user_rows.value is None
            footprint.attachments += model.attachments.value or 0
            footprint.messages += model.messages.value or 0
        footprint.removed_fields_with_data = sum(1 for f in fields if f.has_data)
        footprint.removed_fields_with_stored_data = sum(1 for f in fields if f.has_stored_data)
        counts = [f.values for f in fields] + [f.filled_values for f in fields]
        for model in models:
            counts += [
                c for c in (model.rows, model.user_rows, model.attachments, model.messages) if c
            ]
        footprint.unverified = any(
            c.present is None and c.problem in _UNVERIFIED_PROBLEMS for c in counts
        )
        return footprint

    def _mapping_for(self, module, series):
        return lookup(self.mapping, module, series)

    def _enterprise_modules(self, series, models, fields):
        applications = []
        for name in self.applications:
            footprint = self._footprint(
                [m for m in models if m.application == name],
                [f for f in fields if f.application == name],
            )
            entry = self._mapping_for(name, series)
            applications.append(
                Application(
                    module=name,
                    title=self.modules[name]["title"],
                    version=self.modules[name]["version"],
                    has_data=footprint.has_data,
                    has_stored_data=footprint.has_stored_data,
                    data=footprint,
                    mapping=entry,
                    mapping_note="" if entry else NO_MAPPING_TEXT,
                    technical_modules=sorted(
                        t for t in self.related if self._application_of(t) == name
                    ),
                )
            )

        technical = []
        for name in sorted(self.related):
            footprint = self._footprint(
                [m for m in models if m.defined_by == name],
                [f for f in fields if f.defined_by == name],
            )
            technical.append(
                TechnicalModule(
                    module=name,
                    title=self.modules[name]["title"],
                    primary_application=self._application_of(name),
                    related_applications=self.related[name],
                    has_data=footprint.has_data,
                    has_stored_data=footprint.has_stored_data,
                    data=footprint,
                    mapping=self._mapping_for(name, series),
                )
            )
        unchecked = [a.module for a in applications if not a.has_data and a.data.unverified]
        if unchecked:
            self.notices.add(
                "Data could not be checked for Enterprise application(s): %s. They are not "
                "counted as applications with data and add no effort, so both the count and "
                "the estimate are a lower bound." % ", ".join(unchecked)
            )
        unlinked = [t.module for t in technical if t.has_data and not t.primary_application]
        if unlinked:
            self.notices.add(
                "Enterprise technical module(s) that depend on no Enterprise application hold "
                "data: %s. This data is not counted under any application and adds no "
                "application effort. Review it by hand." % ", ".join(unlinked)
            )
        return applications, technical

    # -- everything ------------------------------------------------------------

    def _upgrade(self, target, early):
        if early is not None:
            return early
        return upgrade.analyse(
            self.modules,
            self.real_modules,
            self.series,
            target,
            self.requested_target,
            self.ce_modules,
            self.upgrade_data,
            self.weights,
        )

    def run(self):
        self._load_modules()
        # A target that cannot be served fails here, before the long part of the audit.
        target, early = upgrade.plan(
            self.series, self.requested_target, self.ce_modules, self.upgrade_data
        )
        overview = self._overview()
        with_table, without_table = self._removed_models()
        fields = self._removed_fields()
        applications, technical = self._enterprise_modules(
            overview.series, with_table + without_table, fields
        )
        dependents = [
            DependentModule(
                module=name,
                title=self.modules[name]["title"],
                category=self.modules[name]["category"],
                direct=len(chain) == 2,
                chain=chain,
            )
            for name, chain in sorted(self.dependents.items())
        ]
        inventory = studio.inventory(
            self.db, self.schema, self.modules, self.removal_set, self.removed_model_names
        )
        fields_with_data = sum(1 for f in fields if f.has_data)
        estimate = effort.estimate(
            self.weights,
            [
                {
                    "module": a.module,
                    "mapping": a.mapping,
                    "records": a.data.user_records,
                    "records_unknown": a.data.user_records_unknown,
                }
                for a in applications
                if a.has_data
            ],
            inventory["counts"],
            [d.module for d in dependents],
            fields_with_data,
            has_ee=bool(self.enterprise),
        )
        summary = Summary(
            enterprise_applications=len(applications),
            enterprise_applications_with_data=sum(1 for a in applications if a.has_data),
            enterprise_applications_with_stored_data=sum(
                1 for a in applications if a.has_stored_data
            ),
            enterprise_applications_unverified=sum(
                1 for a in applications if not a.has_data and a.data.unverified
            ),
            enterprise_modules=len(self.enterprise),
            enterprise_technical_modules=len(technical),
            dependent_modules=len(dependents),
            removed_models=len(with_table),
            records_in_removed_models=sum(m.rows.value or 0 for m in with_table),
            records_include_estimates=any(m.rows.estimate for m in with_table),
            records_incomplete=any(m.rows.value is None for m in with_table),
            user_records_in_removed_models=sum(m.user_rows.value or 0 for m in with_table),
            user_records_include_estimates=any(m.user_rows.estimate for m in with_table),
            user_records_incomplete=any(m.user_rows.value is None for m in with_table),
            removed_fields=len(fields),
            removed_fields_with_data=fields_with_data,
            removed_fields_with_stored_data=sum(1 for f in fields if f.has_stored_data),
            studio_items=inventory["total_items"],
            studio_high_risk_items=inventory["high_risk_items"],
            effort_low_h=estimate["total_low_h"],
            effort_high_h=estimate["total_high_h"],
            incomplete=self.notices.incomplete,
        )
        return AuditResult(
            overview=overview,
            summary=summary,
            modules=[
                ModuleInfo(
                    module=name,
                    title=info["title"],
                    category=info["category"],
                    license=info["license"],
                    application=info["application"],
                    version=info["version"],
                )
                for name, info in sorted(self.modules.items())
                if name in self.real_modules
            ],
            reclassified_modules=self._reclassified_modules(),
            ce_module_list=self._ce_module_list(),
            enterprise_applications=applications,
            enterprise_technical_modules=technical,
            dependent_modules=dependents,
            removed_models=with_table,
            models_without_table=without_table,
            removed_fields=fields,
            studio=inventory,
            effort=estimate,
            warnings=self.notices.messages(),
            options=dataclasses.asdict(self.options),
            upgrade=self._upgrade(target, early),
        )
