"""What an audit returns. Every class has ``to_dict()`` giving JSON-ready data."""

import dataclasses
from typing import Any, Dict, List, Optional


class _Result:
    def to_dict(self):
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Count(_Result):
    """A number of rows or values.

    ``value`` is None when it could not be established, ``estimate`` marks planner
    estimates, ``present`` says whether there is any data (None if unknown) and
    ``problem`` gives a short reason for a missing value.
    """

    value: Optional[int] = None
    estimate: bool = False
    present: Optional[bool] = None
    problem: Optional[str] = None

    @classmethod
    def exact(cls, value):
        return cls(value=value, present=value > 0)

    @classmethod
    def estimated(cls, value):
        return cls(value=value, estimate=True, present=value > 0)


@dataclasses.dataclass
class Overview(_Result):
    series: str
    base_version: str
    edition: str
    enterprise_license_installed: bool
    web_enterprise_installed: bool
    installed_modules: int
    modules_by_category: Dict[str, int]


@dataclasses.dataclass
class Summary(_Result):
    enterprise_applications: int
    # With data: records no module installed, or values that are set.
    enterprise_applications_with_data: int
    # With any stored data: every record and every value that is not NULL.
    enterprise_applications_with_stored_data: int
    enterprise_applications_unverified: int
    enterprise_modules: int
    enterprise_technical_modules: int
    dependent_modules: int
    removed_models: int
    records_in_removed_models: int
    records_include_estimates: bool
    records_incomplete: bool
    user_records_in_removed_models: int
    user_records_include_estimates: bool
    user_records_incomplete: bool
    removed_fields: int
    removed_fields_with_data: int
    removed_fields_with_stored_data: int
    studio_items: int
    studio_high_risk_items: int
    # None when no Enterprise module is installed: there is nothing to estimate.
    effort_low_h: Optional[float]
    effort_high_h: Optional[float]
    incomplete: bool


@dataclasses.dataclass
class ModuleInfo(_Result):
    module: str
    title: str
    category: str
    license: str
    application: bool
    version: str


@dataclasses.dataclass
class ReclassifiedModule(_Result):
    """A module licensed OEEL-1 that the audit treats as Community, and why."""

    module: str
    title: str
    declared_license: str
    treated_as: str
    reason: str
    evidence: str
    checked: str


@dataclasses.dataclass
class DataFootprint(_Result):
    """Data held by what one Enterprise module (or application) defines."""

    # "Data" is the current definition (user records, values that are set); "stored"
    # is the first one (every record, every value that is not NULL).
    models_with_data: int = 0
    models_with_stored_data: int = 0
    records: int = 0
    records_estimated: bool = False
    records_unknown: bool = False
    user_records: int = 0
    user_records_estimated: bool = False
    user_records_unknown: bool = False
    attachments: int = 0
    messages: int = 0
    removed_fields_with_data: int = 0
    removed_fields_with_stored_data: int = 0
    # Something could not be checked (no access, timeout), so "no data" is not proven.
    unverified: bool = False

    @property
    def has_data(self):
        return self.models_with_data > 0 or self.removed_fields_with_data > 0

    @property
    def has_stored_data(self):
        return self.models_with_stored_data > 0 or self.removed_fields_with_stored_data > 0


@dataclasses.dataclass
class Application(_Result):
    module: str
    title: str
    version: str
    has_data: bool
    has_stored_data: bool
    data: DataFootprint
    mapping: Optional[Dict[str, Any]]
    mapping_note: str
    technical_modules: List[str]


@dataclasses.dataclass
class TechnicalModule(_Result):
    module: str
    title: str
    primary_application: Optional[str]
    related_applications: List[str]
    has_data: bool
    has_stored_data: bool
    data: DataFootprint
    mapping: Optional[Dict[str, Any]]


@dataclasses.dataclass
class DependentModule(_Result):
    module: str
    title: str
    category: str
    direct: bool
    chain: List[str]


@dataclasses.dataclass
class RemovedModel(_Result):
    model: str
    label: str
    table: str
    table_status: str
    defined_by: str
    declared_by: List[str]
    enterprise_only: bool
    application: Optional[str]
    rows: Optional[Count]
    # Rows that no module installed. Same as rows when they cannot be told apart.
    user_rows: Optional[Count]
    attachments: Count
    attachment_bytes: Optional[int]
    messages: Count
    has_data: bool
    has_stored_data: bool


@dataclasses.dataclass
class RemovedField(_Result):
    model: str
    field: str
    type: str
    defined_by: str
    declared_by: List[str]
    application: Optional[str]
    storage: str
    relation_table: str
    # Values that are not NULL, and those that are set (TRUE, not zero, not empty).
    values: Count
    filled_values: Count
    attachment_bytes: Optional[int]
    note: str
    has_data: bool
    has_stored_data: bool


@dataclasses.dataclass
class UpgradeStep(_Result):
    """One change of name between two major versions, as OpenUpgrade records it."""

    version: str
    change: str  # "renamed" or "merged"
    to: str


@dataclasses.dataclass
class UpgradeModule(_Result):
    """Where one installed module stands on the target version."""

    module: str
    title: str
    origin: str  # the category of the module in this database (see ModuleInfo)
    group: str
    # The name on the target version: the same unless OpenUpgrade renames or merges it.
    target_module: str
    steps: List[UpgradeStep]
    # OCA repositories that hold the module (its target name) on the target version, and
    # (its present name) on the version of the database.
    oca_repositories: List[str]
    source_oca_repositories: List[str]
    # The line of the effort estimate that the module belongs to; "" when it has none.
    effort_group: str
    note: str


@dataclasses.dataclass
class UpgradeResult(_Result):
    """The upgrade readiness part of an audit."""

    # "ready", or why there is nothing to show: "not_run", "unsupported_source",
    # "no_target", "no_data".
    status: str
    source: str
    target: str
    # The target the caller asked for, "" for the default (the next major version).
    requested_target: str
    steps: List[str]
    notes: List[str]
    sources: Dict[str, Any]
    summary: Dict[str, Any]
    modules: List[UpgradeModule]
    effort: Dict[str, Any]


@dataclasses.dataclass
class AuditResult(_Result):
    overview: Overview
    summary: Summary
    modules: List[ModuleInfo]
    reclassified_modules: List[ReclassifiedModule]
    # The official Community module list used for this version, and what it recognised.
    ce_module_list: Dict[str, Any]
    enterprise_applications: List[Application]
    enterprise_technical_modules: List[TechnicalModule]
    dependent_modules: List[DependentModule]
    removed_models: List[RemovedModel]
    models_without_table: List[RemovedModel]
    removed_fields: List[RemovedField]
    studio: Dict[str, Any]
    effort: Dict[str, Any]
    warnings: List[str]
    options: Dict[str, Any]
    upgrade: UpgradeResult
