"""Upgrade readiness: where each installed module stands on a later Odoo version.

For every installed module, other than Enterprise ones, the answer is one of these groups,
looked up by module name in three bundled lists (see :mod:`.upgrade_data`):

* ``core``: a module of the official Community source on the target version, same name;
* ``renamed`` or ``merged``: OpenUpgrade records a new name, or a module it was merged
  into, for one of the versions in between;
* ``removed``: official on the version of the database, not on the target, and not renamed
  or merged: it was dropped from the core;
* ``oca_available``: a module of an OCA repository, on the target branch;
* ``oca_missing``: an OCA module that is not on the target branch (yet);
* ``port``: anything else, found nowhere: custom or third-party, it has to be ported.

Enterprise modules are left to the edition part of the report. Only names are compared:
nothing says that two modules of one name do the same, or that a module whose name is
listed works on the target version. The result is a first sorting, to be reviewed.
"""

import collections

from . import effort
from .errors import AuditError
from .modules import ENTERPRISE, OCA
from .results import UpgradeModule, UpgradeResult, UpgradeStep
from .upgrade_data import major_of, series_after, steps_between

GROUP_CORE = "core"
GROUP_RENAMED = "renamed"
GROUP_MERGED = "merged"
GROUP_REMOVED = "removed"
GROUP_OCA = "oca_available"
GROUP_OCA_MISSING = "oca_missing"
GROUP_PORT = "port"
GROUP_ENTERPRISE = "enterprise"
GROUPS = (
    GROUP_CORE,
    GROUP_RENAMED,
    GROUP_MERGED,
    GROUP_REMOVED,
    GROUP_OCA,
    GROUP_OCA_MISSING,
    GROUP_PORT,
    GROUP_ENTERPRISE,
)

# The lines of the effort estimate (see the weights: upgrade_module_hours).
EFFORT_CORE = "core"
EFFORT_RENAMED = "renamed_or_merged"
EFFORT_OCA = "oca_available"
EFFORT_OCA_MISSING = "oca_missing"
EFFORT_REMOVED = "removed"
EFFORT_PORT = "port"
# These ask for code to be written or ported, so more versions in between cost more.
CODE_WORK = effort.CODE_WORK_KEYS

STATUS_READY = "ready"
STATUS_NOT_RUN = "not_run"
STATUS_UNSUPPORTED_SOURCE = "unsupported_source"
STATUS_NO_DATA = "no_data"

_OCA_SHORTFALL = 0.5


def _empty(status, source, target, requested, notes, sources=None):
    return UpgradeResult(
        status=status,
        source=source,
        target=target,
        requested_target=requested or "",
        steps=steps_between(source, target) if target else [],
        notes=notes,
        sources=sources or {},
        summary={},
        modules=[],
        effort={},
    )


def not_run(source, why):
    """The result when the part was not asked for, or no data was given."""
    return _empty(STATUS_NOT_RUN, source, "", "", [why])


def plan(source, requested, ce_modules, data):
    """Choose the target. ``(target, early result)``: exactly one of them is empty.

    ``requested`` is the target asked for, or None for the next major version. A target
    that was asked for and cannot be used is an :class:`AuditError`: it is better to tell
    before the audit than to leave it out of a report that was asked to contain it.
    """
    if data is None:
        return "", not_run(source, "The upgrade part was not run: no upgrade data was given.")
    if major_of(source) is None:
        return "", _empty(
            STATUS_UNSUPPORTED_SOURCE,
            source,
            "",
            requested,
            [
                "The upgrade part needs a database on a major version such as 16.0 or 17.0; "
                "this one is on %s." % (source or "an unknown version")
            ],
        )
    if requested:
        if major_of(requested) is None:
            raise AuditError("The target version %r must look like 18.0." % requested)
        if major_of(requested) <= major_of(source):
            raise AuditError(
                "The target version %s must be later than the version of the database, %s."
                % (requested, source)
            )
        missing = data.missing(source, requested, ce_modules)
        if missing:
            covered = data.targets(source, ce_modules)
            raise AuditError(
                "The data does not cover an upgrade from %s to %s: it lacks %s. %s"
                % (
                    source,
                    requested,
                    "; ".join(missing),
                    "Versions it covers: %s." % ", ".join(covered)
                    if covered
                    else "It covers no version after %s." % source,
                )
            )
        return requested, None
    default = series_after(source)
    missing = data.missing(source, default, ce_modules)
    if missing:
        return "", _empty(
            STATUS_NO_DATA,
            source,
            "",
            requested,
            [
                "The data does not cover an upgrade from %s to %s: it lacks %s."
                % (source, default, "; ".join(missing))
            ],
        )
    return default, None


class _Context:
    def __init__(self, source, target, ce_modules, data):
        self.source = source
        self.target = target
        self.steps = steps_between(source, target)
        self.core_source = ce_modules[source]["modules"]
        self.core_target = ce_modules[target]["modules"]
        self.oca_source = data.oca.get(source, {}).get("modules", {})
        self.oca_target = data.oca[target]["modules"]
        self.renames = data.renames


def _follow(name, context):
    """The name on the target version, and the changes OpenUpgrade records on the way."""
    changes = []
    for version in context.steps:
        entry = context.renames[version]
        for change, table in (("renamed", entry["renamed"]), ("merged", entry["merged"])):
            if name in table:
                changes.append(UpgradeStep(version=version, change=change, to=table[name]))
                name = table[name]
                break
    return name, changes


def _repositories(repositories):
    return ", ".join("OCA/%s" % repository for repository in repositories)


def _result(name, info, group, final, changes, context, effort_group, note, *, oca=(), source=()):
    return UpgradeModule(
        module=name,
        title=info["title"],
        origin=info["category"],
        group=group,
        target_module=final,
        steps=changes,
        oca_repositories=list(oca),
        source_oca_repositories=list(source),
        effort_group=effort_group,
        note=note,
    )


def classify(name, info, context):
    """The :class:`UpgradeModule` for one installed module."""
    source, target = context.source, context.target
    if info["category"] == ENTERPRISE:
        return _result(
            name,
            info,
            GROUP_ENTERPRISE,
            "",
            [],
            context,
            "",
            "Enterprise module: see the Enterprise sections of this report.",
        )
    final, changes = _follow(name, context)
    oca_target = context.oca_target.get(final, ())
    oca_source = context.oca_source.get(name, ())
    kwargs = {"oca": oca_target, "source": oca_source}

    if changes:
        group = GROUP_MERGED if any(c.change == "merged" for c in changes) else GROUP_RENAMED
        verb = "Merged into" if group == GROUP_MERGED else "Renamed to"
        note = "%s %s by %s" % (
            verb,
            final,
            ", ".join(c.version + " (OpenUpgrade)" for c in changes),
        )
        if final in context.core_target:
            effort_group = EFFORT_RENAMED
            note += "; a core module of %s." % target
        elif oca_target:
            effort_group = EFFORT_RENAMED
            note += "; on %s for %s." % (_repositories(oca_target), target)
        else:
            effort_group = EFFORT_OCA_MISSING if info["category"] == OCA else EFFORT_PORT
            note += ", which was not found in core or on OCA for %s." % target
        return _result(name, info, group, final, changes, context, effort_group, note, **kwargs)

    if final in context.core_target:
        note = ""
        if name not in context.core_source:
            note = (
                "Not an official module of %s, but a module of %s has this name. Check that "
                "it is the same one, and not a clone or a look-alike." % (source, target)
            )
        return _result(name, info, GROUP_CORE, final, [], context, EFFORT_CORE, note, **kwargs)

    if name in context.core_source:
        if oca_target:
            note = "Official on %s, not on %s. An OCA module of this name is on %s: %s." % (
                source,
                target,
                target,
                _repositories(oca_target),
            )
            effort_group = EFFORT_OCA
        else:
            note = (
                "Official on %s, no longer on %s, and no OCA module of this name was found "
                "for %s." % (source, target, target)
            )
            effort_group = EFFORT_REMOVED
        return _result(name, info, GROUP_REMOVED, final, [], context, effort_group, note, **kwargs)

    if oca_target:
        note = "On %s for %s." % (_repositories(oca_target), target)
        if info["category"] != OCA:
            note += " Same name as an OCA module; check that it is the same one."
        return _result(name, info, GROUP_OCA, final, [], context, EFFORT_OCA, note, **kwargs)

    if info["category"] == OCA:
        if oca_source:
            note = "On %s for %s, not found on OCA for %s." % (
                _repositories(oca_source),
                source,
                target,
            )
        else:
            note = "Declared by OCA, but not found on OCA for %s or for %s." % (source, target)
        return _result(
            name, info, GROUP_OCA_MISSING, final, [], context, EFFORT_OCA_MISSING, note, **kwargs
        )

    if info["category"] == "third_party_proprietary":
        note = (
            "Found in neither core nor OCA. A proprietary third-party module: ask its "
            "publisher whether a version for %s exists." % target
        )
    else:
        note = "Found in neither core nor OCA for %s: it has to be ported." % target
    return _result(name, info, GROUP_PORT, final, [], context, EFFORT_PORT, note, **kwargs)


def _sources(context, ce_modules, data):
    def community(series):
        entry = ce_modules[series]
        return {
            "version": series,
            "branch": entry["branch"],
            "commit": entry["commit"],
            "fetched": entry["fetched"],
            "modules": len(entry["modules"]),
        }

    def oca(series):
        entry = data.oca.get(series)
        if entry is None:
            return None
        return {
            "version": series,
            "branch": entry["branch"],
            "fetched": entry["fetched"],
            "repositories": len(entry["commits"]),
            "modules": len(entry["modules"]),
        }

    first = context.renames[context.steps[0]]
    return {
        "community": {
            "source": ce_modules[context.source]["source"],
            "versions": [community(context.source), community(context.target)],
        },
        "oca": {
            "source": data.oca[context.target]["source"],
            "versions": [v for v in (oca(context.source), oca(context.target)) if v],
        },
        "openupgrade": {
            "source": first["source"],
            "versions": [
                {
                    "version": series,
                    "branch": context.renames[series]["branch"],
                    "commit": context.renames[series]["commit"],
                    "commit_date": context.renames[series]["commit_date"],
                    "fetched": context.renames[series]["fetched"],
                    "renamed": len(context.renames[series]["renamed"]),
                    "merged": len(context.renames[series]["merged"]),
                }
                for series in context.steps
            ],
        },
    }


def _notes(context, sources):
    notes = []
    versions = {v["version"]: v for v in sources["oca"]["versions"]}
    source, target = versions.get(context.source), versions.get(context.target)
    if source and target and target["modules"] < _OCA_SHORTFALL * source["modules"]:
        notes.append(
            "The OCA branch for %s holds %d modules, against %d on the branch for %s: many OCA "
            "modules may not have been ported yet."
            % (context.target, target["modules"], source["modules"], context.source)
        )
    return notes


def analyse(modules, names, source, target, requested, ce_modules, data, weights):
    """The :class:`UpgradeResult` for ``names``, the real modules of the database.

    ``modules`` is the dictionary of :func:`.modules.load_modules`, already classified.
    ``weights`` are the validated effort weights.
    """
    context = _Context(source, target, ce_modules, data)
    classified = [classify(name, modules[name], context) for name in sorted(names)]
    order = {group: position for position, group in enumerate(GROUPS)}
    classified.sort(key=lambda item: (order[item.group], item.module))

    by_group = {group: 0 for group in GROUPS}
    efforts = collections.Counter()
    for item in classified:
        by_group[item.group] += 1
        if item.effort_group:
            efforts[item.effort_group] += 1
    enterprise = by_group[GROUP_ENTERPRISE]
    summary = {
        "installed_modules": len(classified),
        "enterprise_modules": enterprise,
        "classified_modules": len(classified) - enterprise,
        "by_group": by_group,
        "needing_attention": len(classified) - enterprise - by_group[GROUP_CORE],
        "needing_port": sum(efforts[key] for key in CODE_WORK),
        "effort_low_h": None,
        "effort_high_h": None,
    }
    estimate = effort.estimate_upgrade(weights, efforts, len(context.steps), enterprise)
    summary["effort_low_h"] = estimate["total_low_h"]
    summary["effort_high_h"] = estimate["total_high_h"]
    sources = _sources(context, ce_modules, data)
    return UpgradeResult(
        status=STATUS_READY,
        source=source,
        target=target,
        requested_target=requested or "",
        steps=context.steps,
        notes=_notes(context, sources),
        sources=sources,
        summary=summary,
        modules=classified,
        effort=estimate,
    )
