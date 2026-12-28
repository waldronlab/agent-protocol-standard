"""Comparators (ADR 0022) and the derived evaluation mode (ADR 0023)."""
import math
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from scripts import comparators as cmp
from scripts import check_test_result as checker
from scripts.models import ProtocolTest, Comparator
from scripts.validate_protocol import validate_tests_dir

FIXTURES = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

def test_spearman_uses_mean_ranks_for_ties():
    assert cmp.mean_ranks([10, 20, 20, 30]) == [1, 2.5, 2.5, 4]
    # The example in scipy.stats.spearmanr's documentation, which also uses mean ranks.
    assert cmp.spearman([1, 2, 3, 4, 5], [5, 6, 7, 8, 7]) == pytest.approx(0.8207826816681233, abs=1e-12)
    assert cmp.spearman([1, 2, 3], [3, 2, 1]) == pytest.approx(-1)


def test_spearman_is_undefined_on_a_constant_side_or_one_pair():
    assert cmp.spearman([1, 2, 3], [4, 4, 4]) is None
    assert cmp.spearman([1], [1]) is None


def test_adjusted_rand_index_is_hubert_arabie():
    # Values from sklearn.metrics.adjusted_rand_score's documentation.
    assert cmp.adjusted_rand_index(list("0011"), list("0011")) == 1
    assert cmp.adjusted_rand_index(list("0011"), list("1100")) == 1          # renaming labels changes nothing
    assert cmp.adjusted_rand_index(list("0011"), list("0012")) == pytest.approx(0.5714285714285714)
    assert cmp.adjusted_rand_index(list("0011"), list("0101")) == pytest.approx(-0.5)


def test_adjusted_rand_index_compares_labels_as_strings():
    assert cmp.adjusted_rand_index(["4", "4", "1", "1"], ["4", "4.0", "1", "1"]) < 1


def test_adjusted_rand_index_is_undefined_on_trivial_labelings():
    assert cmp.adjusted_rand_index(list("aaaa"), list("bbbb")) is None
    assert cmp.adjusted_rand_index(list("abcd"), list("wxyz")) is None
    assert cmp.adjusted_rand_index(list("aaaa"), list("abab")) == 0           # one side trivial: defined, 0
    assert cmp.adjusted_rand_index(["a"], ["a"]) is None


def test_jaccard_treats_lists_as_sets_and_numbers_by_value():
    assert cmp.jaccard(["A", "B", "C", "D"], ["A", "B", "C", "E"]) == 0.6
    assert cmp.jaccard([1, 2], [1.0, 2.0]) == 1
    assert cmp.jaccard([True, "true"], [1]) == 0                               # a boolean is not the number 1
    assert cmp.jaccard([], []) is None
    with pytest.raises(TypeError):
        cmp.jaccard(["A"], [["A"]])


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

def comp(**over):
    d = {"metric": "adjusted_rand_index", "column": "cluster", "min": 0.9, "min_matched": 0.95,
         "scope": "implementation", "basis": "Lowest of 40 runs.", "known_wrong": {"path": "wrong.csv"}}
    d.update(over)
    return {k: v for k, v in d.items() if v is not None}


@pytest.mark.parametrize("over, message", [
    ({"known_wrong": None}, "'known_wrong' is required"),
    ({"basis": "  "}, "'basis' must say how the bound was set"),
    ({"scope": "dataset"}, "scope"),
    ({"metric": "kendall"}, "metric"),
    ({"min": None}, "needs 'min'"),
    ({"min": 1.5}, "between -1 and 1"),
    ({"tolerance": 0.1}, "bounded by 'min', not 'tolerance'"),
    ({"column": None, "min_matched": None}, "name it with 'column'"),
    ({"min_matched": None}, "needs 'min_matched'"),
    ({"min_matched": 0}, "needs 'min_matched'"),
    ({"metric": "jaccard", "column": None, "min_matched": 0.5, "known_wrong": ["x"]}, "only to a comparator on a column"),
    ({"metric": "jaccard"}, "takes no 'column'"),
    ({"metric": "absolute_tolerance", "min": None}, "needs 'tolerance'"),
    ({"metric": "absolute_tolerance", "tolerance": 0.1}, "bounded by 'tolerance', not 'min'"),
    ({"extra": 1}, "extra"),
])
def test_comparator_schema(over, message):
    with pytest.raises(ValidationError, match=message):
        Comparator(**comp(**over))


def test_a_bound_with_no_width_is_valid():
    assert Comparator(**comp(min=1)).min == 1
    assert Comparator(**comp(metric="absolute_tolerance", min=None, tolerance=0)).tolerance == 0


def exact(**over):
    d = {"name": "t", "description": "A test.", "inputs": {},
         "expected_outputs": {"cells": {"path": "cells.csv"}, "n": 3, "top": ["A", "B"]}}
    d.update(over)
    return d


def test_mode_is_derived_and_evaluation_may_be_left_out():
    assert ProtocolTest(**exact()).evaluation.mode == "exact"
    diagnostic = {"name": "t", "description": "x", "inputs": {}, "evaluation": {"accepted_outcomes": [
        {"label": "refused_for_x", "outcome": "refused", "expected_absent": ["n"]}]}}
    assert ProtocolTest(**diagnostic).evaluation.mode == "diagnostic"
    with pytest.raises(ValidationError, match="'mode: diagnostic' disagrees with the test"):
        ProtocolTest(**exact(evaluation={"mode": "diagnostic"}))
    with pytest.raises(ValidationError, match="needs top-level 'expected_outputs'"):
        ProtocolTest(**exact(expected_outputs=None))
    assert ProtocolTest(**exact(evaluation={"mode": "exact"})).evaluation.mode == "exact"   # given and agreeing


@pytest.mark.parametrize("compare, message", [
    ({"absent": comp()}, "no expected_outputs of this test holds 'absent'"),
    ({"cells": comp(column=None, metric="absolute_tolerance", min=None, tolerance=0.1, min_matched=None)},
     "names the 'column' it scores"),
    ({"n": comp(metric="absolute_tolerance", min=None, tolerance=0.1)}, "'n' is not a table, so 'column' does not apply"),
    ({"n": comp(metric="jaccard", column=None, min_matched=None, known_wrong=[1])}, "jaccard scores a list"),
    ({"cells": comp(known_wrong=[1])}, "for a table, a file"),
    ({"cells": comp(known_wrong={"url": "https://example.org/w.csv", "sha256": "0" * 64})}, "a local CSV file"),
    ({"top": comp(metric="jaccard", column=None, min_matched=None, known_wrong={"path": "w.csv"})},
     "is a value, not a file"),
    ({"top": comp(metric="jaccard", column=None, min_matched=None, known_wrong="A")}, "jaccard scores a list"),
    ({"outcome": comp()}, "reserved"),
    ({"n": comp(metric="absolute_tolerance", column=None, min=None, min_matched=None, tolerance=0.1,
                known_wrong=1)}, None),
])
def test_compare_fits_the_expected_value(compare, message):
    if message is None:
        ProtocolTest(**exact(evaluation={"compare": compare}))
        return
    with pytest.raises(ValidationError, match=message):
        ProtocolTest(**exact(evaluation={"compare": compare}))


@pytest.mark.parametrize("expected", ["text", True, [], {}, ["a", {"b": None}]])
def test_a_tolerance_needs_a_number_to_compare(expected):
    tol = comp(metric="absolute_tolerance", column=None, min=None, min_matched=None, tolerance=0.1,
               known_wrong=expected)
    with pytest.raises(ValidationError, match="compares numbers, and the expected 'x' holds none"):
        ProtocolTest(**exact(expected_outputs={"x": expected}, evaluation={"compare": {"x": tol}}))


def test_known_wrong_with_no_value_is_reported_not_raised():
    c = Comparator(**comp(metric="absolute_tolerance", column=None, min=None, min_matched=None, tolerance=0.1,
                          known_wrong="text"))
    assert "known_wrong passes, with no value" in cmp.known_wrong_problem(c, "text", "text", "k")


# ---------------------------------------------------------------------------
# Scoring a column: the join
# ---------------------------------------------------------------------------

def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


EXPECTED_CELLS = """cell,qc_pass,size_factor,cluster
p1_A1,,,H838
p1_A2,,,H838
p1_A3,,,A549
p1_A10,,,
p1_P16,,,
p1_A14,,,A549
p1_A15,,,H2228
"""


def test_join_scores_matched_ids_and_counts_the_dropped(tmp_path):
    # The rows from waldronlab/agent-protocol-standard#86: an empty result value on a scored id is
    # dropped, a missing row is dropped, and unscored ids are in neither count.
    exp = write(tmp_path / "e.csv", EXPECTED_CELLS)
    act = write(tmp_path / "a.csv", "cell,qc_pass,size_factor,cluster\n"
                "p1_A1,TRUE,1.05,4\np1_A2,TRUE,1.0,4\np1_A3,TRUE,0.9,2\np1_A10,TRUE,0.73,2\np1_P16,FALSE,,\np1_A14,FALSE,,\n"
                "p1_Z9,TRUE,1.0,7\n")    # an id truth does not cover is ignored
    c = Comparator(**comp(min=0, min_matched=0.5))
    failures, score = cmp.score_column(c, exp, act, "cells")
    assert (score["matched"], score["dropped"]) == (3, 2)
    assert failures == [] and score["value"] == 1
    c = Comparator(**comp(min=0, min_matched=0.75))
    failures, score = cmp.score_column(c, exp, act, "cells")
    assert "3 of 5 scored ids matched" in failures[0] and "below min_matched 0.75" in failures[0]


def test_join_ignores_row_order_and_fails_a_repeated_id(tmp_path):
    exp = write(tmp_path / "e.csv", "id,v\na,1\nb,2\nc,3\n")
    c = Comparator(**comp(metric="spearman", column="v", min=0.99, min_matched=1))
    assert cmp.score_column(c, exp, write(tmp_path / "a.csv", "id,v\nc,30\na,10\nb,20\n"), "k")[0] == []
    failures, _ = cmp.score_column(c, exp, write(tmp_path / "d.csv", "id,v\na,1\nb,2\nc,3\na,1\n"), "k")
    assert "id 'a' appears more than once in the result" in failures[0]


def test_join_checks_the_header_and_numbers(tmp_path):
    exp = write(tmp_path / "e.csv", "id,v\na,1\nb,2\nc,3\n")
    c = Comparator(**comp(metric="spearman", column="v", min=0.5, min_matched=1))
    assert "header is" in cmp.score_column(c, exp, write(tmp_path / "a.csv", "id,w\na,1\n"), "k")[0][0]
    failures, _ = cmp.score_column(c, exp, write(tmp_path / "b.csv", "id,v\na,1\nb,two\nc,3\n"), "k")
    assert "'two', not a number" in failures[0]
    failures, score = cmp.score_column(c, exp, write(tmp_path / "c.csv", "id,v\na,5\nb,5\nc,5\n"), "k")
    assert score["value"] is None and "undefined on this result" in failures[0]


def test_tolerance_on_a_column_records_the_largest_deviation(tmp_path):
    exp = write(tmp_path / "e.csv", "id,v\na,100\nb,0\n")
    act = write(tmp_path / "a.csv", "id,v\na,101\nb,0\n")
    rel = Comparator(**comp(metric="relative_tolerance", column="v", min=None, tolerance=0.01, min_matched=1))
    failures, score = cmp.score_column(rel, exp, act, "k")
    assert failures == [] and score["value"] == pytest.approx(0.01)
    act = write(tmp_path / "b.csv", "id,v\na,100\nb,0.001\n")       # relative to an expected 0
    failures, score = cmp.score_column(rel, exp, act, "k")
    assert score["value"] == float("inf") and "exceeds the tolerance" in failures[0]


def test_tolerance_on_a_column_decides_exactly(tmp_path):
    # The float deviation is what is recorded; whether it passes is decided on the digits written.
    exp = write(tmp_path / "e.csv", "id,v\na,0\nb,1\n")
    c = Comparator(**comp(metric="absolute_tolerance", column="v", min=None, tolerance=0.1, min_matched=1))
    assert cmp.score_column(c, exp, write(tmp_path / "a.csv", "id,v\na,0.1\nb,1\n"), "k")[0] == []
    failures, _ = cmp.score_column(c, exp, write(tmp_path / "b.csv", "id,v\na,0.1000000000000000000001\nb,1\n"), "k")
    assert "exceeds the tolerance" in failures[0]


@pytest.mark.parametrize("actual", ["1" + "0" * 400, "-1.7e308"])
def test_a_deviation_too_large_for_a_float_fails_rather_than_raises(tmp_path, actual):
    expected = "1.7e308" if actual.startswith("-") else "0"
    c = Comparator(**comp(metric="absolute_tolerance", column="v", min=None, tolerance=1, min_matched=1))
    failures, score = cmp.score_column(c, write(tmp_path / "e.csv", f"id,v\na,{expected}\nb,1\n"),
                                       write(tmp_path / "a.csv", f"id,v\na,{actual}\nb,1\n"), "k")
    assert score["value"] == float("inf") and "exceeds the tolerance" in failures[0]
    v = Comparator(**comp(metric="absolute_tolerance", column=None, min=None, min_matched=None, tolerance=1,
                          known_wrong=5))
    failures, score = cmp.score_value(v, float(expected), int(actual) if "e" not in actual else float(actual), "k")
    assert failures and score["value"] == float("inf")


@pytest.mark.parametrize("metric", ["absolute_tolerance", "relative_tolerance"])
@pytest.mark.parametrize("cell", ["NaN", "sNaN", "-sNaN"])
def test_a_nan_in_a_tolerance_column_fails_rather_than_raises(tmp_path, metric, cell):
    # Decimal parses sNaN, and comparing it with == raises; a result must not be able to stop the check.
    c = Comparator(**comp(metric=metric, column="v", min=None, tolerance=0.1, min_matched=1))
    failures, score = cmp.score_column(c, write(tmp_path / "e.csv", "id,v\na,1\nb,2\n"),
                                       write(tmp_path / "a.csv", f"id,v\na,{cell}\nb,2\n"), "k")
    assert score["value"] == float("inf") and "exceeds the tolerance" in failures[0]


def test_tolerance_on_values():
    c = Comparator(**comp(metric="relative_tolerance", column=None, min=None, min_matched=None, tolerance=0.1,
                          known_wrong=0))
    failures, score = cmp.score_value(c, {"a": 10, "b": [100, 1]}, {"a": 10.5, "b": [99, 1]}, "k")
    assert failures == [] and score["value"] == pytest.approx(0.05)
    failures, _ = cmp.score_value(c, {"a": 10}, {"a": 12}, "k")
    assert "within relative 0.1" in failures[0]


# ---------------------------------------------------------------------------
# A protocol whose tests use comparators: the validator and the checker
# ---------------------------------------------------------------------------

CLUSTER_TEST = {
    "name": "clusters",
    "description": "Clusters six cells, one of them failing QC.",
    "inputs": {"seed": 11},
    "expected_outputs": {"cells": {"path": "cells_expected.csv"}, "top_features": ["A", "B", "C", "D"], "m": 2},
    "evaluation": {"compare": {
        "cells": {"metric": "adjusted_rand_index", "column": "cluster", "min": 0.5, "min_matched": 0.8,
                  "scope": "implementation", "basis": "Lowest of ten runs of two toolkits.",
                  "known_wrong": {"path": "cells_wrong.csv"}},
        "top_features": {"metric": "jaccard", "min": 0.6, "scope": "seed", "basis": "Lowest of ten seeds.",
                         "known_wrong": ["A", "X", "Y", "Z"]},
    }},
}
CELLS = "cell,qc_pass,cluster\nc1,TRUE,x\nc2,TRUE,x\nc3,TRUE,y\nc4,TRUE,y\nc5,FALSE,\nc6,TRUE,z\nc7,TRUE,z\n"
CELLS_WRONG = "cell,qc_pass,cluster\nc1,TRUE,1\nc2,TRUE,2\nc3,TRUE,1\nc4,TRUE,2\nc5,FALSE,\nc6,TRUE,1\nc7,TRUE,2\n"


@pytest.fixture
def crepo(tmp_path):
    """The with-tests fixture plus a test with comparators, committed in a git repository."""
    root = tmp_path / "repo"
    shutil.copytree(FIXTURES / "valid" / "with-tests", root)
    tests = root / "protocols/example-protocol/tests"
    outputs = yaml.safe_load((tests / "outputs.yaml").read_text())
    outputs.update({"cells": {"file": "csv", "header": ["cell", "qc_pass", "cluster"]}, "top_features": "list"})
    (tests / "outputs.yaml").write_text(yaml.safe_dump(outputs, sort_keys=False))
    (tests / "clusters").mkdir()
    (tests / "clusters/test.yaml").write_text(yaml.safe_dump(CLUSTER_TEST, sort_keys=False))
    write(tests / "clusters/cells_expected.csv", CELLS)
    write(tests / "clusters/cells_wrong.csv", CELLS_WRONG)
    git = lambda *a: subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    git("config", "user.email", "t@example.org")
    git("config", "user.name", "t")
    git("add", "-A")
    git("commit", "-qm", "fixture")
    return root


def edit_test(crepo, change):
    path = crepo / "protocols/example-protocol/tests/clusters/test.yaml"
    data = yaml.safe_load(path.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def errors_of(crepo):
    notes = []
    _, errors = validate_tests_dir(crepo / "protocols/example-protocol", notes)
    return errors, notes


def test_a_valid_comparator_test_validates(crepo):
    errors, notes = errors_of(crepo)
    assert errors == []
    # The author sees how near each known-wrong result is to its bound.
    where = "tests/clusters/test.yaml: evaluation.compare"
    assert notes == [
        f"{where}.cells: known_wrong scores adjusted_rand_index -0.363636364, below the bound 0.5",
        f"{where}.top_features: known_wrong scores jaccard 0.142857143, below the bound 0.6",
    ]


def test_a_tolerance_known_wrong_note_gives_its_deviation(crepo):
    edit_test(crepo, lambda d: d["evaluation"]["compare"].update(m={
        "metric": "absolute_tolerance", "tolerance": 0.5, "scope": "seed", "basis": "Spread of ten seeds.",
        "known_wrong": 3}))
    errors, notes = errors_of(crepo)
    assert errors == []
    assert any(n.endswith(".m: known_wrong has a largest absolute deviation of 1, above the tolerance 0.5")
               for n in notes), notes


def test_a_rejected_known_wrong_gets_no_note(crepo):
    write(crepo / "protocols/example-protocol/tests/clusters/cells_wrong.csv", CELLS.replace("x", "q"))
    errors, notes = errors_of(crepo)
    assert errors and not any(".cells:" in n for n in notes), notes


def test_known_wrong_that_passes_is_rejected(crepo):
    write(crepo / "protocols/example-protocol/tests/clusters/cells_wrong.csv", CELLS.replace("x", "q"))
    errors, _ = errors_of(crepo)
    assert any("known_wrong passes, with adjusted_rand_index 1" in e for e in errors), errors


def test_known_wrong_must_fail_on_the_metric_not_the_join(crepo):
    write(crepo / "protocols/example-protocol/tests/clusters/cells_wrong.csv", "cell,qc_pass,cluster\nc1,TRUE,1\n")
    errors, _ = errors_of(crepo)
    assert any("fails on the match share (1 of 6)" in e for e in errors), errors


def test_known_wrong_value_must_fall_below_the_bound(crepo):
    edit_test(crepo, lambda d: d["evaluation"]["compare"]["top_features"].update(known_wrong=["A", "B", "C"]))
    errors, _ = errors_of(crepo)
    assert any("known_wrong passes, with jaccard 0.75" in e for e in errors), errors


@pytest.mark.parametrize("cells, message", [
    (CELLS.replace(",y", ",x").replace(",z", ",x"), "every scored id has the same label"),
    ("cell,qc_pass,cluster\nc1,TRUE,a\nc2,TRUE,b\nc3,TRUE,c\n", "every scored id has its own label"),
    (CELLS + "c1,TRUE,x\n", "id 'c1' appears more than once in the expected table"),
])
def test_expected_column_must_be_scorable(crepo, cells, message):
    write(crepo / "protocols/example-protocol/tests/clusters/cells_expected.csv", cells)
    errors, _ = errors_of(crepo)
    assert any(message in e for e in errors), errors


@pytest.mark.parametrize("column, message", [
    ("size", "column 'size' is not in the header tests/outputs.yaml gives"),
    ("cell", "is the row identifier, which is not scored"),
])
def test_column_must_be_a_scored_column_of_the_header(crepo, column, message):
    edit_test(crepo, lambda d: d["evaluation"]["compare"]["cells"].update(column=column))
    errors, _ = errors_of(crepo)
    assert any(message in e for e in errors), errors


def test_remote_expected_file_is_left_to_shape(crepo):
    edit_test(crepo, lambda d: d["expected_outputs"].update(
        cells={"url": "https://example.org/cells.csv", "sha256": "0" * 64}))
    errors, notes = errors_of(crepo)
    assert errors == [] and "scored by check_test_result.py --shape" in notes[0]
    assert not any(".cells: known_wrong scores" in n for n in notes), notes


def test_shape_scores_a_remote_known_wrong(crepo, tmp_path, capsys, monkeypatch):
    data = CELLS.replace("x", "q").encode()      # a known-wrong file identical in labels to truth: it passes
    import hashlib
    edit_test(crepo, lambda d: d["expected_outputs"].update(
        cells={"url": "https://example.org/cells.csv", "sha256": hashlib.sha256(data).hexdigest()}))
    write(crepo / "protocols/example-protocol/tests/clusters/cells_wrong.csv", CELLS)

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return data
    monkeypatch.setattr(checker.urllib.request, "urlopen", lambda url: Resp())
    tests = crepo / "protocols/example-protocol/tests"
    assert checker.main(["--shape", str(tests), str(tmp_path / "r")]) == 2
    assert "known_wrong passes" in capsys.readouterr().err


def test_shape_reports_a_malformed_remote_expected_table(crepo, tmp_path, capsys, monkeypatch):
    data = b"cell,qc_pass,cluster\nc1,TRUE\n"
    import hashlib
    edit_test(crepo, lambda d: d["expected_outputs"].update(
        cells={"url": "https://example.org/cells.csv", "sha256": hashlib.sha256(data).hexdigest()}))
    write(crepo / "protocols/example-protocol/tests/clusters/cells_wrong.csv", CELLS)

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return data
    monkeypatch.setattr(checker.urllib.request, "urlopen", lambda url: Resp())
    tests = crepo / "protocols/example-protocol/tests"
    assert checker.main(["--shape", str(tests), str(tmp_path / "r")]) == 2
    assert "the expected table is malformed" in capsys.readouterr().err

def test_shape_hides_the_comparators(crepo, tmp_path, capsys):
    tests = crepo / "protocols/example-protocol/tests"
    assert checker.main(["--shape", str(tests), str(tmp_path / "r"), "--bundle", str(tmp_path / "b")]) == 0
    out = capsys.readouterr().out
    bundle = "\n".join(p.read_text(errors="replace") for p in (tmp_path / "b").rglob("*") if p.is_file())
    for leak in ("adjusted_rand_index", "jaccard", "known_wrong", "min_matched", "Lowest of", "cells_wrong"):
        assert leak not in out and leak not in bundle, leak


def run_check(crepo, tmp_path, capsys, cells: str, top: list):
    tests = crepo / "protocols/example-protocol/tests"
    results = tmp_path / "results"
    assert checker.main(["--shape", str(tests), str(results), "--test", "clusters"]) == 0
    capsys.readouterr()
    (results / "clusters").mkdir()
    write(results / "clusters/cells.csv", cells)
    (results / "clusters/result.yaml").write_text(yaml.safe_dump({
        "outcome": "completed", "observation": "Three clusters.", "m": 2,
        "cells": {"path": "cells.csv"}, "top_features": top}))
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    (results / "executor.yaml").write_text(yaml.safe_dump({
        "started": (now - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "finished": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "executor": {"agent": "pytest"}}))
    rc = checker.main([str(tests), str(results), "--test", "clusters"])
    record = yaml.safe_load((results / "run.yaml").read_text())
    return rc, record["tests"][0], capsys.readouterr().out


def test_check_scores_comparators_and_records_them(crepo, tmp_path, capsys):
    # Clusters renamed and a QC-failed cell left empty: a correct result.
    cells = "cell,qc_pass,cluster\nc7,TRUE,3\nc1,TRUE,1\nc2,TRUE,1\nc3,TRUE,2\nc4,TRUE,2\nc5,FALSE,\nc6,TRUE,3\n"
    rc, entry, _ = run_check(crepo, tmp_path, capsys, cells, ["A", "B", "C", "E"])
    assert rc == 0 and entry["result"] == "pass", entry
    assert entry["compare"] == [
        {"key": "cells", "metric": "adjusted_rand_index", "scope": "implementation", "column": "cluster",
         "value": 1.0, "matched": 6, "dropped": 0},
        {"key": "top_features", "metric": "jaccard", "scope": "seed", "value": 0.6},
    ]


def test_check_fails_a_result_below_the_bound_and_records_the_value(crepo, tmp_path, capsys):
    rc, entry, out = run_check(crepo, tmp_path, capsys, CELLS_WRONG, ["A", "B"])
    assert rc == 1 and entry["result"] == "fail"
    assert "adjusted_rand_index" in out and "below the bound 0.5" in out
    assert "jaccard 0.5 is below the bound 0.6" in out
    assert entry["compare"][0]["value"] < 0.5 and entry["compare"][1]["value"] == 0.5


def test_dropping_hard_cells_fails_the_match_share(crepo, tmp_path, capsys):
    # The QC-passing cells c6 and c7 left without a cluster: dropped, so 4 of 6 match.
    cells = "cell,qc_pass,cluster\nc1,TRUE,1\nc2,TRUE,1\nc3,TRUE,2\nc4,TRUE,2\nc5,FALSE,\nc6,TRUE,\nc7,TRUE,\n"
    rc, entry, out = run_check(crepo, tmp_path, capsys, cells, ["A", "B", "C", "D"])
    assert rc == 1 and "4 of 6 scored ids matched" in out
    assert (entry["compare"][0]["matched"], entry["compare"][0]["dropped"]) == (4, 2)


def _set_tolerance_on_m(d, known_wrong, tolerance=1.0e+300):
    d["evaluation"]["compare"]["m"] = {
        "metric": "absolute_tolerance", "tolerance": tolerance, "scope": "seed",
        "basis": "Any.", "known_wrong": known_wrong}


@pytest.mark.parametrize("wrong", [float("inf"), float("-inf"), float("nan")])
def test_a_non_finite_known_wrong_value_is_rejected(crepo, wrong):
    edit_test(crepo, lambda d: _set_tolerance_on_m(d, wrong))
    errors, _ = errors_of(crepo)
    assert any("known_wrong" in e and "not a finite number" in e for e in errors), errors


@pytest.mark.parametrize("cell", ["NaN", "inf", "-Infinity"])
@pytest.mark.parametrize("metric", ["absolute_tolerance", "relative_tolerance"])
def test_a_non_finite_known_wrong_cell_is_rejected(tmp_path, metric, cell):
    c = Comparator(**comp(metric=metric, column="v", min=None, tolerance=1.0e+300, min_matched=1))
    exp = write(tmp_path / "e.csv", "id,v\na,1\nb,2\n")
    wrong = write(tmp_path / "w.csv", f"id,v\na,{cell}\nb,2\n")
    assert "not a finite number" in (cmp.known_wrong_problem(c, exp, wrong, "k") or "")


def test_a_known_wrong_cell_just_past_the_tolerance_is_accepted(tmp_path):
    c = Comparator(**comp(metric="absolute_tolerance", column="v", min=None, tolerance=0.1, min_matched=1))
    exp = write(tmp_path / "e.csv", "id,v\na,0\n")
    act = write(tmp_path / "w.csv", "id,v\na,0.1000000000000000000001\n")
    assert cmp.known_wrong_problem(c, exp, act, "k") is None


def test_a_known_wrong_integer_just_past_the_tolerance_is_accepted():
    c = Comparator(**comp(metric="absolute_tolerance", column=None, min=None, tolerance=1.0e+17,
                          min_matched=None, known_wrong=0))
    assert cmp.known_wrong_problem(c, 0, 10**17 + 1, "k") is None


def test_an_empty_accepted_outcomes_beside_expected_outputs_is_still_accepted():
    case = ProtocolTest(**exact(evaluation={"mode": "exact", "accepted_outcomes": []}))
    assert case.evaluation.mode == "exact"


def test_shape_leaves_no_remote_expected_table_in_the_results_directory(crepo, tmp_path, capsys, monkeypatch):
    import hashlib
    data = CELLS.encode()
    edit_test(crepo, lambda d: d["expected_outputs"].update(
        cells={"url": "https://example.org/cells.csv", "sha256": hashlib.sha256(data).hexdigest()}))

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return data
    monkeypatch.setattr(checker.urllib.request, "urlopen", lambda url: Resp())
    tests = crepo / "protocols/example-protocol/tests"
    results = tmp_path / "r"
    assert checker.main(["--shape", str(tests), str(results)]) == 0
    held = [p for p in results.rglob("*") if p.is_file() and p.read_bytes() == data]
    assert held == []


HUGE = "0x" + "f" * 4000                      # parses, but has too many digits to print
HUGE_DECIMAL = "9" * 5000                     # refused by the YAML parser itself


@pytest.mark.parametrize("line", [
    f"m: {HUGE}", f"m: {HUGE_DECIMAL}", f"top_features: [{HUGE}]", f"outcome: {HUGE}",
])
def test_an_integer_too_long_to_print_fails_the_result_rather_than_crashing(crepo, tmp_path, capsys, line):
    tests = crepo / "protocols/example-protocol/tests"
    results = tmp_path / "results"
    assert checker.main(["--shape", str(tests), str(results), "--test", "clusters"]) == 0
    (results / "clusters").mkdir()
    write(results / "clusters/cells.csv", CELLS)
    fields = {"outcome": "outcome: completed", "observation": "observation: Done.", "m": "m: 2",
              "cells": "cells: {path: cells.csv}", "top_features": "top_features: [A, B, C, D]"}
    fields[line.split(":")[0]] = line
    write(results / "clusters/result.yaml", "\n".join(fields.values()) + "\n")
    write_executor(results)
    assert checker.main([str(tests), str(results), "--test", "clusters"]) == 1
    entry = yaml.safe_load((results / "run.yaml").read_text())["tests"][0]
    assert entry["result"] == "fail" and "failed to parse" in entry["failures"][0], entry


@pytest.mark.parametrize("number", [HUGE, HUGE_DECIMAL])
def test_an_integer_too_long_to_print_in_executor_yaml_is_reported(crepo, tmp_path, capsys, number):
    tests = crepo / "protocols/example-protocol/tests"
    results = tmp_path / "results"
    assert checker.main(["--shape", str(tests), str(results), "--test", "clusters"]) == 0
    write_executor(results, f"tokens: {number}\n")
    capsys.readouterr()
    assert checker.main([str(tests), str(results), "--test", "clusters"]) == 2
    assert "executor.yaml" in capsys.readouterr().err
    assert not (results / "run.yaml").exists()


def test_an_integer_too_long_to_print_in_test_yaml_is_a_validation_error(crepo):
    path = crepo / "protocols/example-protocol/tests/clusters/test.yaml"
    path.write_text(path.read_text().replace("seed: 11", f"seed: {HUGE}"))
    errors, _ = errors_of(crepo)
    assert any("failed to parse" in e and "too many digits" in e for e in errors), errors


def write_executor(results, extra=""):
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    stamp = "%Y-%m-%dT%H:%M:%SZ"
    write(results / "executor.yaml",
          f"started: '{(now - timedelta(minutes=1)).strftime(stamp)}'\nfinished: '{now.strftime(stamp)}'\n"
          f"executor: {{agent: pytest}}\n{extra}")


def test_a_self_referencing_alias_is_still_loaded():
    from scripts.repo_utils import load_yaml
    data = load_yaml("a: &x [1, *x]\n")
    assert data["a"][1] is data["a"]


@pytest.mark.parametrize("expected", [float("inf"), float("-inf"), float("nan")])
def test_a_known_wrong_against_a_non_finite_expected_value_is_rejected(expected):
    c = Comparator(**comp(metric="absolute_tolerance", column=None, min=None, tolerance=0.1,
                          min_matched=None, known_wrong=0))
    assert "not a finite number" in (cmp.known_wrong_problem(c, expected, 5, "k") or "")


def test_a_remote_expected_table_used_twice_is_downloaded_once(crepo, tmp_path, monkeypatch):
    import hashlib
    data = CELLS.encode()
    edit_test(crepo, lambda d: d["expected_outputs"].update(
        cells={"url": "https://example.org/cells.csv", "sha256": hashlib.sha256(data).hexdigest()}))
    downloads = []

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return data
    monkeypatch.setattr(checker.urllib.request, "urlopen", lambda url: downloads.append(url) or Resp())
    test_dir = crepo / "protocols/example-protocol/tests/clusters"
    case = ProtocolTest(**yaml.safe_load((test_dir / "test.yaml").read_text()))
    checker.check_remote_known_wrong([(test_dir, case), (test_dir, case)], tmp_path / "r")
    assert len(downloads) == 1


# ---------------------------------------------------------------------------
# A tolerance's known-wrong result needs a failure that a wider tolerance would accept (#96)
# ---------------------------------------------------------------------------

def _tolerance(metric, tolerance, column=None):
    return Comparator(**comp(metric=metric, min=None, tolerance=tolerance, column=column,
                             min_matched=1.0 if column else None,
                             known_wrong={"path": "w.csv"} if column else 0))


@pytest.mark.parametrize("metric, tolerance, expected, wrong", [
    ("relative_tolerance", 1.0e+300, {"a": 0, "b": 1}, {"a": 1, "b": 1}),
    ("relative_tolerance", 1.0e+300, 0, 1),
    ("relative_tolerance", 1.0e+300, {"a": 0, "b": 1}, {"a": 1, "b": 100}),  # b is within the tolerance
    ("absolute_tolerance", 0.1, {"a": math.inf, "b": 1}, {"a": 5, "b": 1}),
    ("absolute_tolerance", 0.1, {"a": 1, "b": 1}, {"a": math.nan, "b": 1}),
])
def test_a_known_wrong_that_fails_only_at_every_tolerance_is_rejected(metric, tolerance, expected, wrong):
    problem = cmp.known_wrong_problem(_tolerance(metric, tolerance), expected, wrong, "k")
    assert "fails at any tolerance" in (problem or "")


@pytest.mark.parametrize("metric, expected, wrong", [
    ("absolute_tolerance", {"a": math.inf, "b": 1}, {"a": math.inf, "b": 100}),
    ("absolute_tolerance", {"a": 1, "b": 1}, {"a": math.nan, "b": 100}),
    ("absolute_tolerance", 0, 1),
    ("relative_tolerance", {"a": 0, "b": 1}, {"a": 0, "b": 100}),
    ("relative_tolerance", {"a": 0, "b": 1}, {"a": 1, "b": 100}),
])
def test_a_known_wrong_with_one_failure_the_tolerance_decides_is_accepted(metric, expected, wrong):
    assert cmp.known_wrong_problem(_tolerance(metric, 0.1), expected, wrong, "k") is None


def test_a_known_wrong_equal_to_an_infinite_expected_value_passes():
    c = _tolerance("absolute_tolerance", 0.1)
    assert "known_wrong passes" in (cmp.known_wrong_problem(c, math.inf, math.inf, "k") or "")


@pytest.mark.parametrize("wrong_rows, accepted", [
    ("a,1\nb,1\n", False),    # only the expected 0 fails
    ("a,0\nb,100\n", True),
    ("a,1\nb,100\n", True),
    ("a,0\nb,inf\n", False),
    ("a,inf\nb,100\n", True),
])
def test_a_known_wrong_column_needs_a_failure_the_tolerance_decides(tmp_path, wrong_rows, accepted):
    exp, wrong = tmp_path / "e.csv", tmp_path / "w.csv"
    exp.write_text("id,v\na,0\nb,1\n")
    wrong.write_text("id,v\n" + wrong_rows)
    problem = cmp.known_wrong_problem(_tolerance("relative_tolerance", 0.1, "v"), exp, wrong, "k")
    assert problem is None if accepted else "fails at any tolerance" in (problem or "")
