from pydantic import BaseModel, Field, field_validator, model_validator
from typing import List, Optional, Literal, Any, Dict, Iterator, Tuple
from datetime import date, datetime
import re

ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

ORCID_PATTERN = r"^[0-9]{4}-[0-9]{4}-[0-9]{4}-[0-9]{3}[0-9X]$"
KEBAB_CASE_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"
CITATION_PATTERN = r"^(10\.[0-9]{4,9}/[^\s]+|PMID:[0-9]+)$"
TEMPLATE_PLACEHOLDER_CITATION = "10.0000/replace-with-a-real-doi"
SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"

class Author(BaseModel):
    name: str
    orcid: Optional[str] = None

    @field_validator('orcid')
    def validate_orcid(cls, v):
        if v is not None and not re.match(ORCID_PATTERN, v):
            raise ValueError(f"Malformed ORCID: '{v}'")
        return v

class Review(BaseModel):
    name: str
    date: date
    protocol_version: str
    status: Literal['approved', 'verified-with-benchmark', 'changes-requested', 'deprecated']
    orcid: Optional[str] = None

    @field_validator('date', mode='before')
    def validate_date_format(cls, v):
        if isinstance(v, str):
            # date.fromisoformat alone also accepts 20260115 and 2026-W03-1 on Python 3.11+.
            if not ISO_DATE.fullmatch(v):
                raise ValueError("Must be YYYY-MM-DD date")
            try:
                return date.fromisoformat(v)
            except ValueError as exc:
                raise ValueError("Must be YYYY-MM-DD date") from exc
        if isinstance(v, datetime):
            raise ValueError("Must be a YYYY-MM-DD date")
        if not isinstance(v, date):
            raise ValueError("Must be a YYYY-MM-DD date")
        return v

    @field_validator('orcid')
    def validate_orcid(cls, v):
        if v is not None and not re.match(ORCID_PATTERN, v):
            raise ValueError(f"Malformed ORCID: '{v}'")
        return v

class ProtocolUsed(BaseModel):
    name: str
    repository: str
    version: str

class ProtocolFrontmatter(BaseModel):
    name: str
    description: str
    version: str
    authors: List[Author]
    date: date
    status: Literal['draft', 'stable', 'deprecated', 'superseded']
    protocol_citation: str
    
    type: Optional[Literal['atomic', 'composite']] = None
    license: Optional[str] = None
    method_origin_citation: Optional[str] = None
    artifact_doi: Optional[str] = None
    collection_doi: Optional[str] = None
    upstream_repositories: Optional[List[str]] = None
    database_urls: Optional[List[str]] = None
    protocols_used: Optional[List[ProtocolUsed]] = None
    key_packages: Optional[List[str]] = None
    category: Optional[str] = None
    tags: Optional[List[str]] = None
    reviews: Optional[List[Review]] = None

    # We must allow extra fields only for pydantic internals or things not specified? No, Extra.forbid is usually better, but spec doesn't say forbid. Let's not forbid.
    model_config = {'extra': 'allow'}

    @field_validator('date', mode='before')
    def validate_date_format(cls, v):
        if isinstance(v, str):
            # date.fromisoformat alone also accepts 20260115 and 2026-W03-1 on Python 3.11+.
            if not ISO_DATE.fullmatch(v):
                raise ValueError("Must be YYYY-MM-DD date")
            try:
                return date.fromisoformat(v)
            except ValueError as exc:
                raise ValueError("Must be YYYY-MM-DD date") from exc
        if isinstance(v, datetime):
            raise ValueError("Must be a YYYY-MM-DD date")
        if not isinstance(v, date):
            raise ValueError("Must be a YYYY-MM-DD date")
        return v

    @field_validator('type', mode='before')
    def reject_null_type(cls, v):
        if v is None:
            raise ValueError("must be either 'atomic' or 'composite'")
        return v

    @field_validator('method_origin_citation', mode='before')
    def reject_null_method_origin_citation(cls, v):
        if v is None:
            raise ValueError("must be omitted when unknown; do not set it to null")
        return v

    @field_validator('name')
    def validate_name(cls, v):
        if not re.match(KEBAB_CASE_PATTERN, v):
            raise ValueError(f"'name' must be kebab-case, found '{v}'")
        return v

    @field_validator('authors')
    def validate_authors(cls, v):
        if not v:
            raise ValueError("must be a non-empty list of objects")
        return v

    @field_validator('description', 'version')
    def validate_non_blank_string(cls, v):
        if not v.strip():
            raise ValueError("must not be blank")
        return v
        
    @field_validator('protocol_citation', 'method_origin_citation')
    def validate_citation(cls, v, info):
        if v is not None:
            if v == TEMPLATE_PLACEHOLDER_CITATION:
                raise ValueError(f"is still the template placeholder '{TEMPLATE_PLACEHOLDER_CITATION}'; replace it with the real citation")
            if not re.match(CITATION_PATTERN, v):
                raise ValueError(f"must be a DOI ('10.1000/xyz') or a PubMed ID ('PMID:12345678'), found: '{v}'")
        return v

    @model_validator(mode='before')
    @classmethod
    def reject_explicit_nulls(cls, data: dict):
        for field in ['type', 'method_origin_citation']:
            if field in data and data[field] is None:
                raise ValueError(f"Explicit null for '{field}' is not allowed; omit the field entirely instead")
        return data

    @model_validator(mode='after')
    def validate_type_and_deps(self):
        n_deps = len(self.protocols_used) if self.protocols_used else 0
        effective_type = self.type if self.type else ('composite' if n_deps > 0 else 'atomic')
        
        if effective_type == 'atomic' and n_deps > 0:
            raise ValueError(f"'type: atomic' cannot declare 'protocols_used' ({n_deps} listed); an atomic protocol composes no others")
        if effective_type == 'composite' and n_deps == 0:
            raise ValueError("'type: composite' requires a non-empty 'protocols_used'; a composite composes other protocols")
            
        return self

# ---------------------------------------------------------------------------
# Protocol tests: protocols/<name>/tests/<test-name>/test.yaml (PROTOCOL_STANDARD.md, "Tests")
# ---------------------------------------------------------------------------

TEST_NAME_PATTERN = r"^[a-z0-9]+([-_][a-z0-9]+)*$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"
# Keys the executor's own report uses; a test may not expect them. `outcome` and `observation`
# belong to diagnostic mode, `warnings` to either mode.
RESERVED_RESULT_KEYS = ("outcome", "observation", "warnings")
# The kinds an executor may report in result.yaml's `outcome` (ADR 0021).
OUTCOME_KINDS = ("completed", "refused")
# Keys the checker writes into run.yaml itself; executor.yaml may not supply them.
RESERVED_RUN_RECORD_KEYS = (
    "run_record", "protocol", "version", "repository", "protocol_commit",
    "uncommitted", "source_digest", "results_digest", "unreadable_results", "shaped", "checked",
    "checker", "tests",
)


class FileRef(BaseModel):
    """A file slot: exactly one of {path} or {url, sha256}. A table's header rule is in outputs.yaml."""
    model_config = {'extra': 'forbid'}
    path: Optional[str] = None
    url: Optional[str] = None
    sha256: Optional[str] = None

    @model_validator(mode='after')
    def one_shape(self):
        if self.path is not None and (self.url is not None or self.sha256 is not None):
            raise ValueError("a file is either {path} or {url, sha256}, not both")
        if self.path is None and self.url is None:
            raise ValueError("a file needs 'path' or 'url'")
        if self.path is not None:
            p = self.path
            if p.startswith('/') or p.startswith('\\') or re.match(r'^[A-Za-z]:', p):
                raise ValueError(f"'path' must be relative to the test directory, found '{p}'")
            if '..' in p.replace('\\', '/').split('/'):
                raise ValueError(f"'path' may not leave the test directory, found '{p}'")
        if self.url is not None:
            from urllib.parse import urlsplit
            try:
                parts = urlsplit(self.url)
                port = parts.port  # raises ValueError on a malformed port
            except ValueError:
                raise ValueError(f"'url' is malformed: '{self.url}'")
            if parts.scheme != 'https' or not parts.hostname:
                raise ValueError(f"'url' must be an https URL with a host, found '{self.url}'")
            del port
            if self.sha256 is None:
                raise ValueError("a remote file needs 'sha256'")
            if not re.match(SHA256_PATTERN, self.sha256):
                raise ValueError("'sha256' must be 64 lowercase hex characters")
        return self

    @property
    def name(self) -> str:
        if self.path is not None:
            return self.path
        from urllib.parse import urlsplit
        return urlsplit(self.url).path.rsplit('/', 1)[-1]

    @property
    def is_table(self) -> bool:
        return self.name.lower().endswith('.csv')


def is_file_mapping(value: Any) -> bool:
    """A mapping is a file slot when it carries 'path' or 'url'; any other mapping is data."""
    return isinstance(value, dict) and ('path' in value or 'url' in value)


def walk_file_refs(obj: Any, prefix: str = "") -> Iterator[Tuple[str, Dict]]:
    """Yield (dotted key path, raw mapping) for every file slot inside obj."""
    if is_file_mapping(obj):
        yield prefix or "<root>", obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk_file_refs(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_file_refs(v, f"{prefix}[{i}]")


def walk_section_file_refs(section: Dict) -> Iterator[Tuple[str, Dict]]:
    """File slots of a section (inputs, expected_outputs): the direct values whose mapping
    carries 'path' or 'url'. The section's own keys are parameter names, so a parameter called
    `path` or `url` is not mistaken for a file."""
    for k, v in (section or {}).items():
        if is_file_mapping(v):
            yield str(k), v


def _check_file_refs(obj: Any, where: str, expected: bool):
    for k, v in (obj or {}).items():
        if not is_file_mapping(v):
            nested = [p for p, _ in walk_file_refs(v, str(k))]
            if nested:
                raise ValueError(
                    f"{where}.{nested[0]}: a file slot must be a direct value of {where}, not nested "
                    f"inside a mapping or list"
                )
    for key, raw in walk_section_file_refs(obj):
        if 'header' in raw:
            raise ValueError(f"{where}.{key}: a table's header rule is declared once, in tests/outputs.yaml (ADR 0021)")
        try:
            ref = FileRef(**raw)
        except Exception as exc:
            raise ValueError(f"{where}.{key}: {_first_error(exc)}")
        if expected and not ref.is_table:
            raise ValueError(
                f"{where}.{key}: an expected file must be a CSV table (name ending in .csv); "
                f"no other file format is defined"
            )


def _first_error(exc: Exception) -> str:
    errors = getattr(exc, 'errors', None)
    if callable(errors):
        try:
            errs = errors()
            if errs:
                loc = ".".join(str(l) for l in errs[0].get('loc', ()))
                msg = errs[0]['msg'].replace('Value error, ', '')
                return f"{loc}: {msg}" if loc else msg
        except Exception:
            pass
    return str(exc)


_SUPPORTED_SCALARS = (str, int, float, bool, type(None))


def _check_supported_values(obj: Any, where: str, section: bool = False):
    """Expectations are strings, numbers, booleans, nulls, lists, mappings, and file slots.
    YAML also produces dates and timestamps, which the checker cannot compare; quote them.
    A section's own keys are names, so a key called `path` never makes the section a file."""
    if not section and is_file_mapping(obj):
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            _check_supported_values(v, f"{where}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _check_supported_values(v, f"{where}[{i}]")
    elif not isinstance(obj, _SUPPORTED_SCALARS):
        raise ValueError(
            f"{where}: unsupported value of type {type(obj).__name__}; expectations are strings, "
            f"numbers, booleans, nulls, lists, mappings, or file slots (quote a date to compare it as a string)"
        )


def _has_number(v: Any) -> bool:
    """Whether a value, or anything inside a list or mapping, is a number."""
    if isinstance(v, dict):
        return any(_has_number(x) for x in v.values())
    if isinstance(v, list):
        return any(_has_number(x) for x in v)
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_no_reserved(mapping: Dict, where: str):
    for k in RESERVED_RESULT_KEYS:
        if k in mapping:
            raise ValueError(f"{where} may not use the reserved key '{k}'")


class AcceptedOutcome(BaseModel):
    """One accepted outcome of a diagnostic test. `outcome` is the kind the executor writes;
    `label` is the protocol's name for it, which only the checker reads (ADR 0021)."""
    model_config = {'extra': 'forbid'}
    label: str
    outcome: str
    expected_outputs: Optional[Dict[str, Any]] = None
    expected_absent: Optional[List[str]] = None
    expected_warning: Optional[str] = None
    expected_reason: Optional[str] = None

    @model_validator(mode='before')
    @classmethod
    def label_is_required(cls, data):
        # Before ADR 0021 `outcome` held the label. Say how to convert rather than report a bad kind.
        if isinstance(data, dict) and 'label' not in data and data.get('outcome') not in OUTCOME_KINDS:
            raise ValueError(
                f"accepted outcome {data.get('outcome')!r} has no 'label'; since ADR 0021 the protocol's name "
                f"for an outcome goes in 'label', and 'outcome' is its kind, one of {list(OUTCOME_KINDS)}"
            )
        return data

    @model_validator(mode='after')
    def has_evidence(self):
        if not re.match(TEST_NAME_PATTERN, self.label):
            raise ValueError(f"outcome label must be lower-case words joined by - or _, found '{self.label}'")
        if self.outcome not in OUTCOME_KINDS:
            raise ValueError(f"outcome '{self.label}': 'outcome' must be one of {list(OUTCOME_KINDS)}, found '{self.outcome}'")
        has_outputs = bool(self.expected_outputs)
        has_absent = bool(self.expected_absent)
        # A warning or a reason is the executor's word, like the kind; it is checked alongside evidence,
        # not instead of it.
        if not has_outputs and not has_absent:
            raise ValueError(
                f"outcome '{self.label}' needs evidence: a non-empty 'expected_outputs' or 'expected_absent'"
            )
        if self.outcome == 'refused' and has_outputs:
            raise ValueError(f"outcome '{self.label}' is a refusal, which produces none of the protocol's outputs; "
                             "use 'expected_absent'")
        for field in ('expected_warning', 'expected_reason'):
            value = getattr(self, field)
            if value is not None:
                value = value.strip()
                if not value:
                    raise ValueError(f"outcome '{self.label}' '{field}' must not be blank")
                setattr(self, field, value)
        if has_outputs:
            _check_no_reserved(self.expected_outputs, f"outcome '{self.label}' expected_outputs")
            _check_file_refs(self.expected_outputs, f"outcome '{self.label}' expected_outputs", expected=True)
            _check_supported_values(self.expected_outputs, f"outcome '{self.label}' expected_outputs", section=True)
        if has_absent:
            for k in self.expected_absent:
                if k in RESERVED_RESULT_KEYS:
                    raise ValueError(f"outcome '{self.label}' expected_absent may not name the reserved key '{k}'")
            overlap = sorted(set(self.expected_absent) & set(self.expected_outputs or {}))
            if overlap:
                raise ValueError(
                    f"outcome '{self.label}' both expects and forbids {overlap}; no result could satisfy it"
                )
        return self


TOLERANCE_METRICS = ("absolute_tolerance", "relative_tolerance")
COLUMN_METRICS = ("spearman", "adjusted_rand_index")
METRICS = TOLERANCE_METRICS + ("jaccard",) + COLUMN_METRICS


class Comparator(BaseModel):
    """How one output key is scored, in place of the default rules (ADR 0022). Read by the checker
    only. The validator scores `known_wrong` against the expected value and rejects the test if it
    passes."""
    model_config = {'extra': 'forbid'}
    metric: Literal[METRICS]
    column: Optional[str] = None
    tolerance: Optional[float] = None
    min: Optional[float] = None
    min_matched: Optional[float] = None
    scope: Literal['seed', 'implementation']
    basis: str
    known_wrong: Any

    @model_validator(mode='before')
    @classmethod
    def known_wrong_is_required(cls, data):
        # Any is satisfied by null, so a missing known_wrong would otherwise pass as None.
        if isinstance(data, dict) and 'known_wrong' not in data:
            raise ValueError("'known_wrong' is required: the nearest wrong result the bound must reject (ADR 0022)")
        return data

    @model_validator(mode='after')
    def bound_fits_metric(self):
        import math
        if not self.basis.strip():
            raise ValueError("'basis' must say how the bound was set")
        for f in ('tolerance', 'min', 'min_matched'):
            v = getattr(self, f)
            if v is not None and not math.isfinite(v):
                raise ValueError(f"'{f}' must be a finite number")
        if self.metric in TOLERANCE_METRICS:
            if self.tolerance is None or self.tolerance < 0:
                raise ValueError(f"{self.metric} needs 'tolerance', a number >= 0")
            if self.min is not None:
                raise ValueError(f"{self.metric} is bounded by 'tolerance', not 'min'")
        else:
            if self.min is None:
                raise ValueError(f"{self.metric} needs 'min', the lowest passing value")
            if self.tolerance is not None:
                raise ValueError(f"{self.metric} is bounded by 'min', not 'tolerance'")
            low = 0 if self.metric == 'jaccard' else -1
            if not low <= self.min <= 1:
                raise ValueError(f"{self.metric} 'min' must be between {low} and 1")
        if self.metric in COLUMN_METRICS and self.column is None:
            raise ValueError(f"{self.metric} scores one column of a table; name it with 'column'")
        if self.metric == 'jaccard' and self.column is not None:
            raise ValueError("jaccard scores a list value and takes no 'column'")
        if self.column is not None:
            if not self.column.strip():
                raise ValueError("'column' must name a column")
            if self.min_matched is None or not 0 < self.min_matched <= 1:
                raise ValueError("a comparator on a column needs 'min_matched', the share of scored expected ids "
                                 "that must match, above 0 and at most 1")
        elif self.min_matched is not None:
            raise ValueError("'min_matched' applies only to a comparator on a column")
        return self


class Evaluation(BaseModel):
    model_config = {'extra': 'forbid'}
    # Optional since ADR 0023: derived from the block the test has, and checked against it if given.
    mode: Optional[Literal['exact', 'diagnostic']] = None
    numeric_tolerance: float = 0.0
    accepted_outcomes: Optional[List[AcceptedOutcome]] = None
    compare: Optional[Dict[str, Comparator]] = None

    @field_validator('numeric_tolerance')
    def finite_non_negative(cls, v):
        import math
        if not math.isfinite(v) or v < 0:
            raise ValueError("'numeric_tolerance' must be a finite number >= 0")
        return v


class ProtocolTest(BaseModel):
    """The schema of one test.yaml."""
    model_config = {'extra': 'forbid'}
    name: str
    description: str
    inputs: Dict[str, Any]
    expected_outputs: Optional[Dict[str, Any]] = None
    evaluation: Evaluation = Field(default_factory=Evaluation)

    @field_validator('name')
    def validate_name(cls, v):
        if not re.match(TEST_NAME_PATTERN, v):
            raise ValueError(f"'name' must be lower-case words joined by - or _, found '{v}'")
        return v

    @field_validator('description')
    def validate_description(cls, v):
        if not v.strip():
            raise ValueError("'description' must not be blank")
        return v

    @model_validator(mode='after')
    def mode_consistency(self):
        _check_file_refs(self.inputs, "inputs", expected=False)
        # ADR 0023: the mode is the block the test has. Where it is given, it must agree.
        has_top = self.expected_outputs is not None
        outcomes = self.evaluation.accepted_outcomes
        # An empty list beside expected_outputs names no outcome, so it does not make the test diagnostic.
        has_outcomes = outcomes is not None and (bool(outcomes) or not has_top)
        if has_top and has_outcomes:
            raise ValueError("a test has top-level 'expected_outputs' (an exact test) or "
                             "'evaluation.accepted_outcomes' (a diagnostic test), not both")
        if not has_top and not has_outcomes:
            raise ValueError("a test needs top-level 'expected_outputs' (an exact test) or "
                             "'evaluation.accepted_outcomes' (a diagnostic test)")
        derived = 'exact' if has_top else 'diagnostic'
        if self.evaluation.mode is not None and self.evaluation.mode != derived:
            block = "top-level 'expected_outputs'" if has_top else "'evaluation.accepted_outcomes'"
            raise ValueError(f"'mode: {self.evaluation.mode}' disagrees with the test, which has {block}; "
                             f"since ADR 0023 the mode may be left out")
        self.evaluation.mode = derived
        if self.evaluation.mode == 'exact':
            if not self.expected_outputs:
                raise ValueError("mode 'exact' requires a non-empty 'expected_outputs'; a test that checks nothing is invalid")
            _check_no_reserved(self.expected_outputs, "expected_outputs")
            _check_file_refs(self.expected_outputs, "expected_outputs", expected=True)
            _check_supported_values(self.expected_outputs, "expected_outputs", section=True)
        else:
            if not self.evaluation.accepted_outcomes:
                raise ValueError("mode 'diagnostic' requires a non-empty 'accepted_outcomes'")
            labels = [o.label for o in self.evaluation.accepted_outcomes]
            if len(set(labels)) != len(labels):
                raise ValueError("accepted outcome labels must be unique")
        self._check_compare()
        return self

    def _check_compare(self):
        """Each comparator names a key some expectation of this test holds, fits that value, and
        carries a known-wrong result of the same form. Files and headers are the validator's."""
        for key, comp in (self.evaluation.compare or {}).items():
            where = f"evaluation.compare.{key}"
            if key in RESERVED_RESULT_KEYS:
                raise ValueError(f"{where}: '{key}' is reserved for the executor's report and is not compared")
            values = [expected[key] for _, expected, _ in self.expectation_sections() if key in expected]
            if not values:
                raise ValueError(f"{where}: no expected_outputs of this test holds '{key}', so the comparator "
                                 "would score nothing")
            for v in values:
                if is_file_mapping(v):
                    if comp.column is None:
                        raise ValueError(f"{where}: '{key}' is a table; a comparator on a table names the "
                                         "'column' it scores")
                elif comp.column is not None:
                    raise ValueError(f"{where}: '{key}' is not a table, so 'column' does not apply")
                elif comp.metric in TOLERANCE_METRICS and not _has_number(v):
                    raise ValueError(f"{where}: {comp.metric} compares numbers, and the expected '{key}' "
                                     "holds none")
                elif comp.metric == 'jaccard' and not isinstance(v, list):
                    raise ValueError(f"{where}: jaccard scores a list, but '{key}' is expected as {value_type(v)}")
                elif comp.metric == 'jaccard' and not v:
                    raise ValueError(f"{where}: jaccard is undefined on an empty expected list")
                elif comp.metric == 'jaccard' and any(isinstance(e, (list, dict)) for e in v):
                    raise ValueError(f"{where}: jaccard compares strings, numbers, booleans and nulls; "
                                     f"'{key}' holds a list or mapping")
            wrong = comp.known_wrong
            if comp.column is not None:
                if not is_file_mapping(wrong):
                    raise ValueError(f"{where}.known_wrong: for a table, a file {{path: <file in the test directory>}}")
                try:
                    ref = FileRef(**wrong)
                except Exception as exc:
                    raise ValueError(f"{where}.known_wrong: {_first_error(exc)}")
                if ref.path is None or not ref.is_table:
                    raise ValueError(f"{where}.known_wrong: a local CSV file, {{path: <name>.csv}}")
            else:
                if is_file_mapping(wrong):
                    raise ValueError(f"{where}.known_wrong: '{key}' is not a table, so its known-wrong result "
                                     "is a value, not a file")
                _check_supported_values(wrong, f"{where}.known_wrong")
                if comp.metric == 'jaccard' and not isinstance(wrong, list):
                    raise ValueError(f"{where}.known_wrong: jaccard scores a list")

    def outcomes_of_kind(self, kind: str) -> List[AcceptedOutcome]:
        return [o for o in self.evaluation.accepted_outcomes or [] if o.outcome == kind]

    def expectation_sections(self) -> Iterator[Tuple[str, Dict[str, Any], List[str]]]:
        """(where, expected_outputs, expected_absent) for the test and each accepted outcome."""
        if self.expected_outputs:
            yield "expected_outputs", self.expected_outputs, []
        for o in self.evaluation.accepted_outcomes or []:
            yield f"outcome '{o.label}'", o.expected_outputs or {}, list(o.expected_absent or [])


# ---------------------------------------------------------------------------
# tests/outputs.yaml: the protocol's output schema (ADR 0021)
# ---------------------------------------------------------------------------

VALUE_TYPES = ("number", "string", "boolean", "null", "list", "mapping")


class TableSpec(BaseModel):
    """An output that is a file, compared as a CSV table. `header` is a fixed list of column
    names, {input: <key>} for the header of that input table, or 'withheld' when the protocol
    prescribes the columns and naming them would give an answer away."""
    model_config = {'extra': 'forbid'}
    file: Literal['csv']
    header: Any

    @field_validator('header')
    def header_rule(cls, v):
        if v == 'withheld':
            return v
        if isinstance(v, list) and v and all(isinstance(c, str) for c in v):
            return v
        if isinstance(v, dict) and set(v) == {'input'} and isinstance(v['input'], str) and v['input'].strip():
            return v
        raise ValueError("'header' must be a non-empty list of column names, {input: <input key>}, or 'withheld'")

    def header_input(self) -> Optional[str]:
        return self.header['input'] if isinstance(self.header, dict) else None


def parse_output_spec(key: str, raw: Any):
    """A list of allowed value types, or a TableSpec. Raises ValueError with the key in the message."""
    if isinstance(raw, dict):
        try:
            return TableSpec(**raw)
        except Exception as exc:
            raise ValueError(f"outputs.yaml: '{key}': {_first_error(exc)}")
    types = [raw] if isinstance(raw, str) else raw
    if raw is None:
        types = None  # an unquoted null in YAML: say to quote it
    if not isinstance(types, list) or not types or not all(isinstance(t, str) for t in types):
        raise ValueError(f"outputs.yaml: '{key}' must be a type, a list of types, or a table "
                         f"{{file: csv, header: ...}}; types are {list(VALUE_TYPES)} (quote \"null\")")
    bad = [t for t in types if t not in VALUE_TYPES]
    if bad:
        raise ValueError(f"outputs.yaml: '{key}' has unknown type {bad[0]!r}; types are {list(VALUE_TYPES)} "
                         "(a table is {file: csv, header: ...})")
    if len(set(types)) != len(types):
        raise ValueError(f"outputs.yaml: '{key}' lists a type twice")
    return types


def parse_outputs(raw: Any) -> Dict[str, Any]:
    """Validate the contents of tests/outputs.yaml. Returns {key: [types] | TableSpec}."""
    if not isinstance(raw, dict) or not raw:
        raise ValueError("outputs.yaml must be a non-empty mapping of output key to type")
    specs = {}
    for key, spec in raw.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"outputs.yaml: output keys are strings, found {key!r}")
        if key in RESERVED_RESULT_KEYS:
            raise ValueError(f"outputs.yaml may not declare the reserved key '{key}'; every result has it")
        specs[key] = parse_output_spec(key, spec)
    return specs


def value_type(v: Any) -> str:
    if isinstance(v, bool):
        return "boolean"
    if v is None:
        return "null"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "mapping"
    return "any"


def check_against_outputs(case: 'ProtocolTest', specs: Dict[str, Any]) -> List[str]:
    """What the test expects, against the declared schema: every key declared, every expected value
    of a declared type, a file exactly where a table is declared, and a table's header from an
    input that this test supplies as a file. Headers themselves are compared by the caller, which
    can read the files."""
    errors = []
    for where, expected, absent in case.expectation_sections():
        for k in [*expected, *absent]:
            if k not in specs:
                errors.append(f"{where}: '{k}' is not declared in tests/outputs.yaml")
        for k, v in expected.items():
            spec = specs.get(k)
            if spec is None:
                continue
            if isinstance(spec, TableSpec):
                if not is_file_mapping(v):
                    errors.append(f"{where}: '{k}' is declared a table, but the test expects {value_type(v)}")
                    continue
                source = spec.header_input()
                if source is not None:
                    ref = case.inputs.get(source)
                    if not is_file_mapping(ref) or not FileRef(**ref).is_table:
                        errors.append(f"{where}: '{k}' takes its header from input '{source}', "
                                      "which this test does not supply as a CSV file")
            elif is_file_mapping(v):
                errors.append(f"{where}: '{k}' is a file, but tests/outputs.yaml declares it {spec}")
            elif value_type(v) not in spec:
                errors.append(f"{where}: '{k}' is {value_type(v)}, but tests/outputs.yaml declares {spec}")
    return errors


def check_renamed_fields(data: dict):
    # This must run before Pydantic parsing if we want to catch renamed fields
    renamed_fields = {
        'citation': 'method_origin_citation',
        'method_citation': 'method_origin_citation',
        'publication_doi': 'protocol_citation',
        'protocol_doi': 'artifact_doi',
        'repository_doi': 'collection_doi'
    }
    errors = []
    if 'citations' in data:
        errors.append("Deprecated 'citations' field found. Use 'method_origin_citation' (singular string)")
        
    for old_name, new_name in renamed_fields.items():
        if old_name in data:
            errors.append(f"Field '{old_name}' was renamed to '{new_name}' (see PROTOCOL_STANDARD.md)")
            
    return errors
