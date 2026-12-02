"""Installed modules: classification and dependency graph."""

from collections import deque

from .db import translated_text

INSTALLED_STATES = ("installed", "to upgrade", "to remove")
ENTERPRISE_LICENSE = "OEEL-1"
PROPRIETARY_LICENSE = "OPL-1"
ODOO_AUTHOR = "Odoo S.A."

# Records Studio's own bookkeeping. It is not a code module: it is reported in the
# Studio section and never counts as a module that declares a model or a field.
STUDIO_MODULE = "studio_customization"

ENTERPRISE = "enterprise"
ODOO_COMMUNITY = "odoo_community"
OCA = "oca"
THIRD_PARTY_PROPRIETARY = "third_party_proprietary"
CUSTOM_OR_OTHER = "custom_or_other"
CATEGORIES = (ENTERPRISE, ODOO_COMMUNITY, OCA, THIRD_PARTY_PROPRIETARY, CUSTOM_OR_OTHER)


def classify(license_name, author):
    """Class of a module by its licence and author.

    The order of these tests matters: Enterprise modules are authored by Odoo S.A. too.
    Two refinements follow, in this order: :func:`apply_license_exceptions` for Community
    modules that declare the Enterprise licence, and :func:`apply_ce_modules` for modules
    of the official source whose author is not Odoo S.A.
    """
    author = author or ""
    if license_name == ENTERPRISE_LICENSE:
        return ENTERPRISE
    if ODOO_AUTHOR in author:
        return ODOO_COMMUNITY
    if "Odoo Community Association (OCA)" in author:
        return OCA
    if license_name == PROPRIETARY_LICENSE:
        return THIRD_PARTY_PROPRIETARY
    return CUSTOM_OR_OTHER


def load_modules(db, schema):
    """``{name: info}`` for every installed module, Studio bookkeeping included."""
    table = "ir_module_module"
    sql = "SELECT m.id, m.name, %s, %s, %s, %s, %s FROM ir_module_module m " % (
        schema.select_expr(table, "m", "shortdesc"),
        schema.select_expr(table, "m", "author"),
        schema.select_expr(table, "m", "license"),
        schema.select_expr(table, "m", "application", "false"),
        schema.select_expr(table, "m", "latest_version"),
    )
    sql += "WHERE m.state IN (%s, %s, %s) ORDER BY m.name"
    title_type = schema.column_type(table, "shortdesc")
    modules = {}
    for row in db.rows(sql, INSTALLED_STATES):
        module_id, name, title, author, license_name, application, version = row
        modules[name] = {
            "id": module_id,
            "name": name,
            "title": translated_text(title, title_type),
            "license": license_name or "",
            "application": bool(application),
            "version": version or "",
            "category": classify(license_name, author),
            # Author strings themselves are not kept: they are never reported.
            "by_odoo": ODOO_AUTHOR in (author or ""),
        }
    return modules


def apply_license_exceptions(modules, series, exceptions):
    """Treat listed Community modules that declare the Enterprise licence as Community.

    All of these must hold: the module is listed for this version, Odoo S.A. is an
    author, and its licence is OEEL-1. Reclassifies in place and returns
    ``{name: entry}`` for the modules concerned.
    """
    reclassified = {}
    for name, info in modules.items():
        entry = exceptions.get((name, series))
        if entry and info["by_odoo"] and info["license"] == ENTERPRISE_LICENSE:
            info["category"] = ODOO_COMMUNITY
            reclassified[name] = entry
    return reclassified


def apply_ce_modules(modules, names):
    """Odoo Community by name: a module of the official source, whatever its author.

    Modules licensed OEEL-1 are left alone (the exceptions are applied before this).
    Reclassifies in place and returns the names of the modules concerned.
    """
    recognised = []
    for name in sorted(modules):
        info = modules[name]
        if name in names and info["category"] not in (ENTERPRISE, ODOO_COMMUNITY):
            info["category"] = ODOO_COMMUNITY
            recognised.append(name)
    return recognised


def load_dependencies(db, modules):
    """``{module: [installed modules it depends on]}``."""
    names_by_id = {info["id"]: name for name, info in modules.items()}
    graph = {name: set() for name in modules}
    for module_id, depends_on in db.rows(
        "SELECT d.module_id, d.name FROM ir_module_module_dependency d"
    ):
        name = names_by_id.get(module_id)
        if name is not None and depends_on in modules:
            graph[name].add(depends_on)
    return {name: sorted(depends) for name, depends in graph.items()}


def reachable(start, graph):
    """Breadth-first walk of the dependencies of ``start``.

    Returns ``{module: (distance, parent)}`` in non-decreasing distance order,
    without ``start`` itself.
    """
    found = {}
    queue = deque([(start, 0)])
    while queue:
        current, distance = queue.popleft()
        for depends_on in graph.get(current, ()):
            if depends_on != start and depends_on not in found:
                found[depends_on] = (distance + 1, current)
                queue.append((depends_on, distance + 1))
    return found


def chain_to(start, targets, graph):
    """Shortest dependency chain from ``start`` to any module in ``targets``, or None."""
    found = reachable(start, graph)
    for module in found:
        if module in targets:
            chain = [module]
            while chain[-1] != start:
                chain.append(found[chain[-1]][1])
            return chain[::-1]
    return None


def dependents_of(enterprise, modules, graph):
    """Non-Enterprise modules depending on Enterprise, with one example chain each."""
    result = {}
    for name in sorted(modules):
        if name in enterprise or name == STUDIO_MODULE:
            continue
        chain = chain_to(name, enterprise, graph)
        if chain is not None:
            result[name] = chain
    return result


def related_applications(module, applications, graph):
    """Enterprise applications that ``module`` depends on, the primary one first.

    The primary application is the nearest one. Between equally near ones, the
    one whose technical name prefixes the module name wins (bridge modules are
    usually named ``<application>_<other>``), then alphabetical order.
    """
    ranked = []
    for name, (distance, _parent) in reachable(module, graph).items():
        if name in applications:
            prefix = len(name) if module.startswith(name + "_") else 0
            ranked.append((distance, -prefix, name))
    return [name for _distance, _prefix, name in sorted(ranked)]
