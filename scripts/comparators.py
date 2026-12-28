"""How results are compared with expectations: the default rules and the comparators of ADR 0022.

Shared by the checker, which scores results, and the validator, which scores each comparator's
known-wrong result without running the protocol. The rules are in PROTOCOL_STANDARD.md, "Tests".
"""
import csv
import math
from collections import Counter
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path

TOLERANCE_METRICS = ("absolute_tolerance", "relative_tolerance")
COLUMN_METRICS = ("spearman", "adjusted_rand_index")  # score one column of a table only
LIST_METRICS = ("jaccard",)                           # score a list value only
METRICS = TOLERANCE_METRICS + LIST_METRICS + COLUMN_METRICS


class ContractError(Exception):
    """The inputs do not meet the contract; nothing was compared."""


class TableError(Exception):
    """A CSV file is not a well-formed table."""


# ---------------------------------------------------------------------------
# Tables and numbers
# ---------------------------------------------------------------------------

def read_csv(path: Path):
    """Header and rows of a CSV table. Raises TableError when it is not a table."""
    try:
        with Path(path).open(newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f, strict=True))  # strict: an unterminated quote is an error
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise TableError(f"{path}: {e}")
    if not rows:
        raise TableError(f"{path} is empty; a table needs a header row")
    width = len(rows[0])
    for i, r in enumerate(rows[1:], start=1):
        if len(r) != width:
            raise TableError(f"{path} row {i} has {len(r)} cells but the header has {width}")
    return rows[0], rows[1:]


def as_number(s: str):
    """A CSV cell as a Decimal, exact to the digits written, or None if it is not a number.
    NaN parses as a number so that it can fail the comparison rather than match as a string."""
    s = s.strip()
    if s == "":
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def within(actual: Decimal, expected: Decimal, tol: Decimal, relative: bool = False) -> bool:
    if actual.is_nan() or expected.is_nan():
        return False
    if actual.is_infinite() or expected.is_infinite():
        return actual == expected
    # Exact rational arithmetic: the Decimal context would round a boundary difference.
    diff = abs(Fraction(actual) - Fraction(expected))
    return diff <= Fraction(tol) * (abs(Fraction(expected)) if relative else 1)


def tolerance_fact(actual: Decimal, expected: Decimal, relative: bool) -> str:
    """What a number outside its tolerance says about that tolerance: "over" when a wider one would
    accept it, "never" when none would, since a side is NaN or infinite, or the tolerance is relative
    to an expected 0."""
    if not (actual.is_finite() and expected.is_finite()) or (relative and expected == 0):
        return "never"
    return "over"


def deviation(actual: Decimal, expected: Decimal, relative: bool) -> float:
    """How far actual is from expected: the absolute difference, or that difference relative to
    expected. A relative deviation from an expected 0 is 0 for an actual 0 and infinite otherwise."""
    if actual.is_nan() or expected.is_nan():
        return math.inf  # before any ==, which raises on a signalling NaN
    if actual.is_infinite() or expected.is_infinite():
        return 0.0 if actual == expected else math.inf
    diff = abs(Fraction(actual) - Fraction(expected))
    if not relative:
        return _as_float(diff)
    if expected == 0:
        return 0.0 if diff == 0 else math.inf
    return _as_float(diff / abs(Fraction(expected)))


def _as_float(q: Fraction) -> float:
    """q as a float for the run record; a deviation too large for a float is recorded as infinite."""
    try:
        return float(q)
    except OverflowError:
        return math.inf


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_file_mapping(value) -> bool:
    """As models.is_file_mapping: a mapping is a file slot when it carries 'path' or 'url'."""
    return isinstance(value, dict) and ("path" in value or "url" in value)


def _type_name(v) -> str:
    if v is None:
        return "null"
    return {bool: "boolean", int: "number", float: "number", str: "string", list: "list", dict: "mapping"}.get(
        type(v), type(v).__name__)


def compare_values(expected, actual, tol, where: str, file_cmp=None, relative: bool = False, devs: list = None,
                   facts: set = None):
    """Failures of actual against expected under the default rules; empty means match. Numbers match
    within tol, absolute or relative; every numeric deviation is appended to devs when given.
    facts, when given, gains the tolerance_fact of every number outside tol. A file slot is compared by
    file_cmp(expected, actual, where)."""
    if _is_file_mapping(expected):
        if file_cmp is None:
            return [f"{where}: a file cannot be compared here"]
        return file_cmp(expected, actual, where)
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return [f"{where}: expected a mapping, found {_type_name(actual)}"]
        failures = []
        missing = [k for k in expected if k not in actual]
        extra = [k for k in actual if k not in expected]
        if missing:
            failures.append(f"{where}: missing keys {missing}")
        if extra:
            failures.append(f"{where}: unexpected keys {extra}")
        for k in expected:
            if k in actual:
                failures += compare_values(expected[k], actual[k], tol, f"{where}.{k}", file_cmp, relative, devs, facts)
        return failures
    if isinstance(expected, list):
        if not isinstance(actual, list):
            return [f"{where}: expected a list, found {_type_name(actual)}"]
        if len(expected) != len(actual):
            return [f"{where}: {len(actual)} elements, expected {len(expected)}: {actual!r} vs {expected!r}"]
        failures = []
        for i, (e, a) in enumerate(zip(expected, actual)):
            failures += compare_values(e, a, tol, f"{where}[{i}]", file_cmp, relative, devs, facts)
        return failures
    if isinstance(expected, bool) or expected is None or isinstance(expected, str):
        if type(actual) is not type(expected) or actual != expected:
            return [f"{where}: {actual!r}, expected {expected!r}"]
        return []
    if _is_number(expected):
        if not _is_number(actual):
            return [f"{where}: {actual!r}, expected the number {expected!r}"]
        # Decimals from the written representation, so an int and a float that differ beyond
        # float precision do not round to equality, and NaN never matches.
        a, e, t = Decimal(repr(actual)), Decimal(repr(expected)), Decimal(repr(tol))
        if devs is not None:
            devs.append(deviation(a, e, relative))
        if not within(a, e, t, relative):
            if facts is not None:
                facts.add(tolerance_fact(a, e, relative))
            kind = "relative " if relative else ""
            return [f"{where}: {actual!r}, expected {expected!r} within {kind}{tol}"]
        return []
    return [f"{where}: unsupported expected value {expected!r}"]


def compare_table(expected_path: Path, actual_path: Path, tol: float, where: str):
    """A result table against an expected one, row by row. The default rule for a file."""
    failures = []
    try:
        exp_header, exp_rows = read_csv(expected_path)
    except TableError as e:
        raise ContractError(f"expected table is malformed: {e}")  # the test is broken, not the result
    try:
        act_header, act_rows = read_csv(actual_path)
    except TableError as e:
        return [f"{where}: result table is malformed: {e}"]
    dtol = Decimal(repr(tol))
    if exp_header != act_header:
        failures.append(f"{where}: header is {act_header}, expected {exp_header}")
        return failures
    if len(exp_rows) != len(act_rows):
        failures.append(f"{where}: {len(act_rows)} data rows, expected {len(exp_rows)}")
        return failures
    for i, (e, a) in enumerate(zip(exp_rows, act_rows), start=1):
        if len(e) != len(a):
            failures.append(f"{where} row {i}: {len(a)} cells, expected {len(e)}")
            continue
        for j, (ec, ac) in enumerate(zip(e, a)):
            cell = f"{where} row {i} column '{exp_header[j]}'"
            if j == 0 or as_number(ec) is None:
                if ec != ac:
                    failures.append(f"{cell}: '{ac}', expected '{ec}'")
            else:
                an = as_number(ac)
                if an is None or not within(an, as_number(ec), dtol):
                    failures.append(f"{cell}: '{ac}', expected {ec} within {tol}")
    return failures


# ---------------------------------------------------------------------------
# Metrics. Each returns None where the metric is undefined.
# ---------------------------------------------------------------------------

def mean_ranks(values):
    """Ranks from 1, with tied values given the mean of the ranks they span."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [Fraction(0)] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        rank = Fraction(i + j + 2, 2)  # mean of the 1-based ranks i+1 .. j+1
        for k in range(i, j + 1):
            ranks[order[k]] = rank
        i = j + 1
    return ranks


def spearman(xs, ys):
    """The Pearson correlation of mean ranks. Undefined for fewer than two pairs or a constant side."""
    if len(xs) < 2:
        return None
    rx, ry = mean_ranks(xs), mean_ranks(ys)
    n = len(rx)
    mx, my = sum(rx) / n, sum(ry) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0 or syy == 0:
        return None
    return float(sxy) / math.sqrt(float(sxx) * float(syy))


def adjusted_rand_index(a, b):
    """Hubert and Arabie's adjusted Rand index of two labelings of the same items. Labels are
    compared as strings. Undefined for fewer than two items, or where both labelings put every item
    in one cluster, or each item in its own."""
    if len(a) < 2:
        return None
    pairs = lambda k: k * (k - 1) // 2  # noqa: E731
    index = sum(pairs(c) for c in Counter(zip(a, b)).values())
    sum_a = sum(pairs(c) for c in Counter(a).values())
    sum_b = sum(pairs(c) for c in Counter(b).values())
    expected = Fraction(sum_a * sum_b, pairs(len(a)))
    maximum = Fraction(sum_a + sum_b, 2)
    if maximum == expected:
        return None
    return float((index - expected) / (maximum - expected))


def _element(v):
    """A list element as a set member: strings, booleans and nulls by value, numbers by exact value."""
    if isinstance(v, bool):
        return ("boolean", v)
    if v is None:
        return ("null",)
    if isinstance(v, str):
        return ("string", v)
    if _is_number(v):
        d = Decimal(repr(v))
        if d.is_nan() or d.is_infinite():
            raise TypeError(f"{v!r} is not a finite number")
        return ("number", Fraction(d))
    raise TypeError(f"{_type_name(v)} is not a string, number, boolean or null")


def jaccard(expected: list, actual: list):
    """Intersection over union of the two lists taken as sets. Undefined when both are empty."""
    e, a = {_element(v) for v in expected}, {_element(v) for v in actual}
    union = e | a
    if not union:
        return None
    return len(e & a) / len(union)


# ---------------------------------------------------------------------------
# Comparators
# ---------------------------------------------------------------------------

def _bound_failure(comp, value, where):
    if value is None:
        return [f"{where}: {comp.metric} is undefined on this result"]
    if comp.metric in TOLERANCE_METRICS:
        if value > comp.tolerance:
            kind = comp.metric.replace("_tolerance", "")
            return [f"{where}: largest {kind} deviation {value:.6g} exceeds the tolerance {comp.tolerance}"]
        return []
    if value < comp.min:
        return [f"{where}: {comp.metric} {value:.6g} is below the bound {comp.min}"]
    return []


def score_value(comp, expected, actual, where: str, facts: set = None):
    """(failures, score) for a comparator on a value that is not a file. facts is as in compare_values."""
    score = {"key": where, "metric": comp.metric, "scope": comp.scope, "value": None}
    if comp.metric == "jaccard":
        if not isinstance(actual, list):
            return [f"{where}: expected a list, found {_type_name(actual)}"], score
        try:
            score["value"] = jaccard(expected, actual)
        except TypeError as e:
            return [f"{where}: an element of the result cannot be compared: {e}"], score
        return _bound_failure(comp, score["value"], where), score
    devs = []
    failures = compare_values(expected, actual, comp.tolerance, where,
                              relative=comp.metric == "relative_tolerance", devs=devs, facts=facts)
    if devs:
        score["value"] = max(devs)
    return failures, score


def expected_column(comp, header, rows, where: str) -> dict:
    """{id: value} of an expected table's scored column. Raises ContractError when the column is
    missing or an id repeats: the test is broken, not the result."""
    if comp.column not in header:
        raise ContractError(f"{where}: column '{comp.column}' is not in the expected header {header}")
    j = header.index(comp.column)
    if j == 0:
        raise ContractError(f"{where}: column '{comp.column}' is the row identifier, which is not scored")
    values = {}
    for r in rows:
        if r[0] in values:
            raise ContractError(f"{where}: id '{r[0]}' appears more than once in the expected table")
        values[r[0]] = r[j]
    return values


def problems_with_expected(comp, values: dict) -> list:
    """Why a comparator cannot score an expected column, so that the test is invalid: too few scored
    values, a value that is not a number where one is needed, or a metric undefined on it."""
    scored = [v for v in values.values() if v != ""]
    if comp.metric in COLUMN_METRICS and len(scored) < 2:
        return [f"{len(scored)} scored value(s); {comp.metric} needs at least 2"]
    if not scored:
        return ["no scored values: every expected value in the column is empty"]
    if comp.metric == "adjusted_rand_index":
        if len(set(scored)) == 1:
            return ["every scored id has the same label, on which the adjusted Rand index is undefined"]
        if len(set(scored)) == len(scored):
            return ["every scored id has its own label, on which the adjusted Rand index is undefined"]
        return []
    numbers = [as_number(v) for v in scored]
    bad = [v for v, n in zip(scored, numbers) if n is None or n.is_nan() or n.is_infinite()]
    if bad:
        return [f"'{bad[0]}' is not a finite number"]
    if comp.metric == "spearman" and len(set(numbers)) == 1:
        return ["every scored value is equal, on which Spearman's correlation is undefined"]
    return []


def score_column(comp, expected_path: Path, actual_path: Path, where: str, facts: set = None):
    """(failures, score) for a comparator on one column of a table. Rows are joined on the first
    column. Expected ids with an empty value are not scored. A scored id is matched when the result
    has a row for it with a value in the column, and dropped otherwise; result ids that are not
    expected are ignored. The share matched must reach min_matched. facts is as in compare_values."""
    try:
        exp_header, exp_rows = read_csv(expected_path)
    except TableError as e:
        raise ContractError(f"expected table is malformed: {e}")
    expected = expected_column(comp, exp_header, exp_rows, where)
    problems = problems_with_expected(comp, expected)
    if problems:
        raise ContractError(f"{where}: the expected column '{comp.column}' cannot be scored: {problems[0]}")
    score = {"key": where, "metric": comp.metric, "scope": comp.scope, "column": comp.column,
             "value": None, "matched": 0, "dropped": 0}
    try:
        act_header, act_rows = read_csv(actual_path)
    except TableError as e:
        return [f"{where}: result table is malformed: {e}"], score
    if act_header != exp_header:
        return [f"{where}: header is {act_header}, expected {exp_header}"], score
    j = exp_header.index(comp.column)
    actual, repeated = {}, []
    for r in act_rows:
        if r[0] in actual and r[0] not in repeated:
            repeated.append(r[0])
        actual[r[0]] = r[j]
    if repeated:
        return [f"{where}: id '{repeated[0]}' appears more than once in the result"], score
    scored = [i for i, v in expected.items() if v != ""]
    pairs = [(expected[i], actual[i]) for i in scored if actual.get(i, "") != ""]
    score["matched"], score["dropped"] = len(pairs), len(scored) - len(pairs)
    failures = []
    if Fraction(len(pairs), len(scored)) < Fraction(Decimal(repr(comp.min_matched))):
        failures.append(f"{where}: {len(pairs)} of {len(scored)} scored ids matched "
                        f"({len(pairs) / len(scored):.4%}), below min_matched {comp.min_matched}")
    if comp.metric == "adjusted_rand_index":
        score["value"] = adjusted_rand_index([e for e, _ in pairs], [a for _, a in pairs])
        return failures + _bound_failure(comp, score["value"], where), score
    numbers = []
    for i in scored:
        a = actual.get(i, "")
        if a == "":
            continue
        n = as_number(a)
        if n is None or (comp.metric == "spearman" and (n.is_nan() or n.is_infinite())):
            return failures + [f"{where}: id '{i}' column '{comp.column}' is '{a}', not a number"], score
        numbers.append((as_number(expected[i]), n))
    if comp.metric == "spearman":
        score["value"] = spearman([Fraction(e) for e, _ in numbers], [Fraction(a) for _, a in numbers])
    elif numbers:
        # Pass or fail is decided exactly, as for compare_values; the float is only what is recorded.
        relative = comp.metric == "relative_tolerance"
        score["value"] = max(deviation(a, e, relative) for e, a in numbers)
        tol = Decimal(repr(comp.tolerance))
        outside = [(e, a) for e, a in numbers if not within(a, e, tol, relative)]
        if not outside:
            return failures, score
        if facts is not None:
            facts.update(tolerance_fact(a, e, relative) for e, a in outside)
        kind = comp.metric.replace("_tolerance", "")
        return failures + [f"{where}: largest {kind} deviation {score['value']:.6g} exceeds the tolerance "
                           f"{comp.tolerance}"], score
    return failures + _bound_failure(comp, score["value"], where), score


def score_known_wrong(comp, expected, known_wrong, where: str):
    """(problem, score) for a comparator's known-wrong result. The problem says why it does not show
    that the bound rejects something, and is None when it does: it must reach the match share and
    fall outside the bound (ADR 0022, decision 5), and for a tolerance, at least one number must fail
    that a wider tolerance would accept. expected and known_wrong are values, or for a table, paths to
    local files."""
    facts = set()
    if comp.column is not None:
        failures, score = score_column(comp, expected, known_wrong, where, facts)
        if score["matched"] + score["dropped"]:
            share = Fraction(score["matched"], score["matched"] + score["dropped"])
            if share < Fraction(Decimal(repr(comp.min_matched))):
                return (f"known_wrong fails on the match share ({score['matched']} of "
                        f"{score['matched'] + score['dropped']}), not on {comp.metric}; it must reach "
                        f"min_matched and fall outside the bound"), score
    else:
        failures, score = score_value(comp, expected, known_wrong, where, facts)
    if not failures:
        value = "no value" if score["value"] is None else f"{comp.metric} {score['value']:.6g}"
        return f"known_wrong passes, with {value}; the bound rejects nothing it was tested against", score
    if comp.metric in TOLERANCE_METRICS:
        # The facts are exact; the recorded deviation is a float, which can round onto the bound.
        if "never" in facts and "over" not in facts:
            return ("known_wrong fails only where it or the expected value is not a finite number, or where a "
                    "relative tolerance is scored against an expected 0; that fails at any tolerance, so it does "
                    "not show that this one rejects something"), score
        on_metric = "over" in facts
    else:
        on_metric = score["value"] is not None and bool(_bound_failure(comp, score["value"], where))
    if not on_metric:
        return f"known_wrong must fail on {comp.metric}, but fails because: {failures[0]}", score
    return None, score


def known_wrong_problem(comp, expected, known_wrong, where: str, test_dir: Path = None) -> str:
    """Why a comparator's known-wrong result does not show that its bound rejects something, or None."""
    return score_known_wrong(comp, expected, known_wrong, where)[0]


def known_wrong_note(comp, score) -> str:
    """How far a known-wrong result that the bound rejects is from the bound, for the test's author.
    Nine digits, so a score just outside the bound does not print as equal to it."""
    if comp.metric in TOLERANCE_METRICS:
        kind = comp.metric.replace("_tolerance", "")
        return (f"known_wrong has a largest {kind} deviation of {score['value']:.9g}, "
                f"above the tolerance {comp.tolerance}")
    return f"known_wrong scores {comp.metric} {score['value']:.9g}, below the bound {comp.min}"
