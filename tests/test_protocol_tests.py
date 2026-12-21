"""Protocol tests: the test.yaml schema, the validator's tests/ checks, and the checker."""
import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from scripts.models import ProtocolTest
from scripts.validate_protocol import validate_protocol, load_test_case, validate_tests_dir
from scripts import check_test_result as checker

FIXTURES = Path(__file__).parent / "fixtures"
WITH_TESTS = FIXTURES / "valid" / "with-tests" / "protocols" / "example-protocol"


# ---------------------------------------------------------------------------
# Schema, in memory
# ---------------------------------------------------------------------------

def exact_case(**over):
    d = {
        "name": "basic",
        "description": "A test.",
        "inputs": {"theta": 0.5, "data": {"path": "input.csv"}},
        "expected_outputs": {"n": 1, "table": {"path": "out.csv"}},
        "evaluation": {"mode": "exact"},
    }
    d.update(over)
    return d


def test_exact_case_valid():
    case = ProtocolTest(**exact_case())
    assert case.evaluation.numeric_tolerance == 0


def test_remote_file_needs_https_and_digest():
    bad = exact_case(inputs={"data": {"url": "http://example.org/x.csv", "sha256": "0" * 64}})
    with pytest.raises(ValidationError, match="https"):
        ProtocolTest(**bad)
    bad = exact_case(inputs={"data": {"url": "https://example.org/x.csv"}})
    with pytest.raises(ValidationError, match="sha256"):
        ProtocolTest(**bad)


def test_path_may_not_escape():
    with pytest.raises(ValidationError, match="leave the test directory"):
        ProtocolTest(**exact_case(inputs={"data": {"path": "../secret.csv"}}))


def test_header_rule_is_declared_in_outputs_yaml():
    for section in ("inputs", "expected_outputs"):
        with pytest.raises(ValidationError, match="tests/outputs.yaml"):
            ProtocolTest(**exact_case(**{section: {"t": {"path": "out.csv", "header": "withheld"}}}))


def diagnostic(*outcomes):
    return {"name": "diag", "description": "x", "inputs": {},
            "evaluation": {"mode": "diagnostic", "accepted_outcomes": list(outcomes)}}


def refused(label="refused_for_x", **over):
    return {"label": label, "outcome": "refused", "expected_absent": ["n"], **over}


def completed(label="corrected", **over):
    return {"label": label, "outcome": "completed", "expected_outputs": {"n": 1}, **over}


def test_diagnostic_requires_evidence_and_no_top_level_expectations():
    base = diagnostic(refused())
    ProtocolTest(**base)
    with pytest.raises(ValidationError, match="under each accepted outcome"):
        ProtocolTest(**{**base, "expected_outputs": {"n": 1}})
    with pytest.raises(ValidationError, match="needs evidence"):
        ProtocolTest(**diagnostic(refused(expected_absent=[])))
    with pytest.raises(ValidationError, match="reserved key"):
        ProtocolTest(**diagnostic(refused(expected_absent=["observation"])))
    with pytest.raises(ValidationError, match="unique"):
        ProtocolTest(**diagnostic(refused("r"), completed("r")))
    with pytest.raises(ValidationError, match="both expects and forbids"):
        ProtocolTest(**diagnostic(completed(expected_absent=["n"])))


def test_outcome_is_a_kind_and_the_label_is_separate():
    case = ProtocolTest(**diagnostic(refused("refused_a"), refused("refused_b", expected_reason=" depth "),
                                     completed("corrected")))
    assert [o.label for o in case.outcomes_of_kind("refused")] == ["refused_a", "refused_b"]
    assert case.outcomes_of_kind("refused")[1].expected_reason == "depth"
    with pytest.raises(ValidationError, match="since ADR 0021"):    # the 0.4.0 format says how to convert
        ProtocolTest(**diagnostic({"outcome": "refused_for_x", "expected_absent": ["n"]}))
    with pytest.raises(ValidationError, match="must be one of"):
        ProtocolTest(**diagnostic({"label": "x", "outcome": "corrected", "expected_absent": ["n"]}))
    with pytest.raises(ValidationError, match="Field required"):
        ProtocolTest(**diagnostic({"outcome": "refused", "expected_absent": ["n"]}))
    with pytest.raises(ValidationError, match="is a refusal"):
        ProtocolTest(**diagnostic(refused(expected_outputs={"m": 1})))
    with pytest.raises(ValidationError, match="'expected_reason' must not be blank"):
        ProtocolTest(**diagnostic(refused(expected_reason="  ")))


def test_expected_warning_accompanies_evidence():
    base = {"name": "diag", "description": "x", "inputs": {}}
    # a warning alone is not evidence
    with pytest.raises(ValidationError, match="needs evidence"):
        ProtocolTest(**{**base, "evaluation": {"mode": "diagnostic", "accepted_outcomes": [
            {"label": "warned", "outcome": "completed", "expected_warning": "depth"}]}})
    with pytest.raises(ValidationError, match="must not be blank"):
        ProtocolTest(**diagnostic(completed("warned", expected_warning="  ")))
    ProtocolTest(**diagnostic(completed("warned", expected_warning="depth")))
    # `warnings` is the executor's key in either mode
    with pytest.raises(ValidationError, match="reserved key"):
        ProtocolTest(**exact_case(expected_outputs={"warnings": ["x"]}))


def test_negative_or_non_finite_tolerance_rejected():
    for bad in (-1, float("nan"), float("inf")):
        with pytest.raises(ValidationError, match="finite number >= 0"):
            ProtocolTest(**exact_case(evaluation={"mode": "exact", "numeric_tolerance": bad}))


def test_parameter_named_path_is_not_a_file():
    case = ProtocolTest(**exact_case(inputs={"path": "literal", "url": "also literal"},
                                     expected_outputs={"path": "out"}))
    assert case.inputs["path"] == "literal"
    case = ProtocolTest(**exact_case(inputs={"path": {"path": "input.csv"}}))
    assert case.inputs["path"] == {"path": "input.csv"}


# ---------------------------------------------------------------------------
# Validator: fixtures on disk
# ---------------------------------------------------------------------------

def test_with_tests_fixture_validates(capsys, monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "example-org/example-protocols")
    assert validate_protocol(str(WITH_TESTS / "protocol.md"), str(WITH_TESTS.parent))
    assert "2 tests under tests/ conform" in capsys.readouterr().out


def test_load_test_case_reports_missing_test_yaml(tmp_path):
    (tmp_path / "empty").mkdir()
    case, errors = load_test_case(tmp_path / "empty")
    assert case is None and "no test.yaml" in errors[0]


# ---------------------------------------------------------------------------
# Checker, end to end in a throwaway git repository
# ---------------------------------------------------------------------------

@pytest.fixture
def repo(tmp_path):
    """A git repository holding the with-tests fixture, committed."""
    root = tmp_path / "repo"
    shutil.copytree(FIXTURES / "valid" / "with-tests", root)
    git = lambda *a: subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    git("config", "user.email", "t@example.org")
    git("config", "user.name", "t")
    git("add", "-A")
    git("commit", "-qm", "fixture")
    return root


def write_yaml(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def stamp(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def executor(results: Path, **extra):
    # Real times: the checker requires --shape <= finished <= the check.
    now = datetime.now(timezone.utc)
    data = {"started": stamp(now - timedelta(minutes=1)), "finished": stamp(now),
            "executor": {"agent": "pytest", "invocation": {"kind": "in-context"}}}
    data.update(extra)
    write_yaml(results / "executor.yaml", data)


def ids(results: Path) -> dict:
    """{test name: its directory under results/}: the opaque ID with a bundle, else the name."""
    source = yaml.safe_load((results / "source.yaml").read_text())
    mapping = {name: test_id for test_id, name in (source.get("tests") or {}).items()}
    return {name: mapping.get(name, name) for name in ("basic", "orientation")}


def passing_results(root: Path, dirs: dict = None):
    """Correct results for both fixture tests under root, each in dirs[name] (default: its name)."""
    dirs = dirs or {"basic": "basic", "orientation": "orientation"}
    basic, orientation = root / dirs["basic"], root / dirs["orientation"]
    write_yaml(basic / "result.yaml", {
        "outcome": "completed", "observation": "Removed the two lowest-mean features.",
        "summary": {"A": 1, "B": 3, "C": 6.5, "D": 10}, "n_eligible": 4, "m": 2, "cutoff": 3.0,
        "removed_features": ["A", "B"], "retained_matrix": {"path": "retained.csv"}, "extra": "ignored",
    })
    (basic / "retained.csv").write_text("feature,sample_1,sample_2\nC,5,8.0\nD,10,10\n")
    write_yaml(orientation / "result.yaml", {
        "outcome": "completed", "observation": "Transposed the input.",
        # the orientation test's corrected outcome carries expected_warning, so this is required
        "warnings": ["Features were in columns; the orientation was corrected before filtering."],
        "removed_features": ["A", "B"], "retained_features": ["C", "D"],
    })


def shape(repo, results, capsys, *extra):
    tests = repo / "protocols" / "example-protocol" / "tests"
    rc = checker.main(["--shape", str(tests), str(results), *extra])
    return rc, yaml.safe_load(capsys.readouterr().out)


def test_shape_is_the_same_for_every_test(repo, tmp_path, capsys):
    results = tmp_path / "results"
    rc, out = shape(repo, results, capsys)
    assert rc == 0
    assert out["result"] == {
        "outcome": "completed | refused",
        "observation": "string: one sentence saying what was found",
        "warnings": "list of strings: one per should condition not met; omit when there are none",
        "summary": "mapping", "n_eligible": "number", "m": "number", "cutoff": ["number", "null"],
        "removed_features": "list", "retained_features": "list",
        "retained_matrix": {"file": "csv", "header": {"input": "data"}},
    }
    # Each test says only where it is and what its inputs are. Without a bundle the ID is the name.
    assert [set(t) for t in out["tests"]] == [{"id", "test_directory", "inputs"}] * 2
    assert [t["id"] for t in out["tests"]] == ["basic", "orientation"]
    text = yaml.safe_dump(out)
    for leak in ("6.5", "- A\n", "diagnostic", "exact", "tolerance", "refused_for", "orientation_corrected",
                 "expected_absent", "accepted_outcomes", "Features in columns", "column\n"):
        assert leak not in text, leak
    source = yaml.safe_load((results / "source.yaml").read_text())
    assert source["uncommitted"] is False and len(source["protocol_commit"]) == 7
    assert source["source_digest"].startswith("sha256:")


def test_shape_refuses_non_empty_and_inside_protocol(repo, tmp_path, capsys):
    results = tmp_path / "results"
    assert shape(repo, results, capsys)[0] == 0
    assert checker.main(["--shape", str(repo / "protocols/example-protocol/tests"), str(results)]) == 2
    assert checker.main(["--shape", str(repo / "protocols/example-protocol/tests"),
                         str(repo / "protocols/example-protocol/out")]) == 2


def test_shape_on_dirty_checkout_records_no_commit(repo, tmp_path, capsys):
    (repo / "protocols/example-protocol/protocol.md").open("a").write("\n<!-- edited -->\n")
    results = tmp_path / "results"
    assert shape(repo, results, capsys)[0] == 0
    source = yaml.safe_load((results / "source.yaml").read_text())
    assert source["uncommitted"] is True and source["protocol_commit"] is None


def test_check_passes_and_writes_run_record(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    assert shape(repo, results, capsys)[0] == 0
    passing_results(results)
    executor(results, condition="B")
    assert checker.main([str(tests), str(results)]) == 0
    out = capsys.readouterr().out
    assert "[PASS   ] basic" in out and "orientation (orientation_corrected)" in out
    record = yaml.safe_load((results / "run.yaml").read_text())
    assert record["run_record"] == 1
    assert record["protocol"] == "example-protocol" and record["version"] == "1.1.0"
    assert record["checker"].startswith("check_test_result.py ")
    assert record["condition"] == "B"
    assert record["executor"]["agent"] == "pytest"
    assert [t["result"] for t in record["tests"]] == ["pass", "pass"]
    assert record["tests"][1]["outcome"] == "orientation_corrected"


def test_check_reports_failures(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    passing_results(results)
    executor(results)
    r = yaml.safe_load((results / "basic/result.yaml").read_text())
    r["summary"]["E"] = 1              # extra nested key is a wrong answer
    del r["m"]                         # missing top-level key fails
    r["cutoff"] = 3.5                  # out of tolerance
    write_yaml(results / "basic/result.yaml", r)
    (results / "basic/retained.csv").write_text("feature,sample_1,sample_2\nC,5,8.1\nD,10,10\n")
    assert checker.main([str(tests), str(results)]) == 1
    out = capsys.readouterr().out
    assert "unexpected keys ['E']" in out
    assert "m: missing" in out
    assert "cutoff: 3.5" in out
    assert "row 1 column 'sample_2': '8.1'" in out
    record = yaml.safe_load((results / "run.yaml").read_text())
    assert record["tests"][0]["result"] == "fail" and len(record["tests"][0]["failures"]) == 4


def check_variant(tests: Path, results: Path, *extra):
    """Check one variant of a result. A run is checked once, so each variant is a fresh record."""
    (results / "run.yaml").unlink(missing_ok=True)
    return checker.main([*extra, str(tests), str(results)])


def test_check_diagnostic_rules(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    executor(results)
    write_yaml(results / "orientation/result.yaml",
               {"outcome": "refused", "observation": "Features are in columns."})
    assert check_variant(tests, results, "--test", "orientation") == 0
    record = yaml.safe_load((results / "run.yaml").read_text())
    assert record["tests"][0]["outcome"] == "refused_for_orientation"      # the label that matched
    # a refusal that still produced outputs fails
    write_yaml(results / "orientation/result.yaml",
               {"outcome": "refused", "observation": "Features are in columns.", "retained_features": ["C", "D"]})
    assert check_variant(tests, results, "--test", "orientation") == 1
    assert "requires it absent" in capsys.readouterr().out
    # a refusal for another reason fails: expected_reason is a phrase the observation must contain
    write_yaml(results / "orientation/result.yaml", {"outcome": "refused", "observation": "Too few samples."})
    assert check_variant(tests, results, "--test", "orientation") == 1
    assert "does not contain 'column'" in capsys.readouterr().out
    # an unknown kind, or a 0.4.0 label in place of a kind, or a missing observation fails
    for bad in ("gave_up", "refused_for_orientation"):
        write_yaml(results / "orientation/result.yaml", {"outcome": bad})
        assert check_variant(tests, results, "--test", "orientation") == 1
        out = capsys.readouterr().out
        assert "is not one of ['completed', 'refused']" in out and "observation: missing" in out


def test_check_expected_warning(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    _, out = shape(repo, results, capsys)
    assert "warnings" in out["result"]
    shown = yaml.safe_dump({"result": out["result"], "inputs": [t["inputs"] for t in out["tests"]]})
    assert "expected_warning" not in shown and "orientation" not in shown  # the phrase is withheld
    executor(results)
    passing_results(results)
    corrected = yaml.safe_load((results / "orientation/result.yaml").read_text())
    # the outputs are right but nobody was warned
    write_yaml(results / "orientation/result.yaml", {k: v for k, v in corrected.items() if k != "warnings"})
    assert check_variant(tests, results, "--test", "orientation") == 1
    assert "no entry contains 'orientation'" in capsys.readouterr().out
    # a warning about something else does not count
    write_yaml(results / "orientation/result.yaml", {**corrected, "warnings": ["Low depth in s2."]})
    assert check_variant(tests, results, "--test", "orientation") == 1
    # the match is case-insensitive
    write_yaml(results / "orientation/result.yaml", {**corrected, "warnings": ["ORIENTATION corrected."]})
    assert check_variant(tests, results, "--test", "orientation") == 0
    # warnings must be a list of strings, in either mode
    write_yaml(results / "orientation/result.yaml", {**corrected, "warnings": "orientation"})
    assert check_variant(tests, results, "--test", "orientation") == 1
    assert "must be a list of strings" in capsys.readouterr().out
    basic = yaml.safe_load((results / "basic/result.yaml").read_text())
    write_yaml(results / "basic/result.yaml", {**basic, "warnings": [1]})
    assert check_variant(tests, results, "--test", "basic") == 1
    # a refusal need not warn
    write_yaml(results / "orientation/result.yaml",
               {"outcome": "refused", "observation": "Features are in columns."})
    assert check_variant(tests, results, "--test", "orientation") == 0


def test_check_not_run_is_neither(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    passing_results(results)
    shutil.rmtree(results / "orientation")
    executor(results)
    assert checker.main([str(tests), str(results)]) == 3            # incomplete, not a pass
    record = yaml.safe_load((results / "run.yaml").read_text())
    assert [t["result"] for t in record["tests"]] == ["pass", "not_run"]


def test_check_refuses_changed_source_and_bad_executor(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    passing_results(results)
    assert checker.main([str(tests), str(results)]) == 2          # no executor.yaml
    executor(results, protocol_commit="abc1234")
    assert checker.main([str(tests), str(results)]) == 2          # reserved key
    executor(results)
    (repo / "protocols/example-protocol/protocol.md").open("a").write("\n<!-- edited -->\n")
    assert checker.main([str(tests), str(results)]) == 2          # digest changed
    assert not (results / "run.yaml").exists()


def test_table_rules(tmp_path):
    exp = tmp_path / "exp.csv"
    act = tmp_path / "act.csv"
    exp.write_text("id,x,label\n001,1.0,a\n002,,b\n")
    act.write_text("id,x,label\n001,1.0000001,a\n002,,b\n")
    assert checker.compare_table(exp, act, 1e-6, "t") == []
    act.write_text("id,x,label\n1,1.0,a\n002,,b\n")               # identifier column is a string
    assert "'1', expected '001'" in checker.compare_table(exp, act, 1e-6, "t")[0]
    act.write_text("id,x,label\n001,1.0,a\n002,0,b\n")              # empty cell matches only empty
    assert checker.compare_table(exp, act, 1e-6, "t")
    act.write_text("x,id,label\n1.0,001,a\n,002,b\n")               # header order matters
    assert "header" in checker.compare_table(exp, act, 1e-6, "t")[0]
    act.write_text("id,x,label\n001,1.0,a\n")                       # row count
    assert "data rows" in checker.compare_table(exp, act, 1e-6, "t")[0]


def test_nan_never_passes(tmp_path):
    cv = lambda e, a, tol=0: checker.compare_value(e, a, tol, "k", tmp_path, tmp_path, tmp_path)  # noqa: E731
    assert cv(3, float("nan")) and cv(3, float("nan"), 1e9)
    exp = tmp_path / "exp.csv"
    act = tmp_path / "act.csv"
    exp.write_text("id,x\n001,3\n")
    act.write_text("id,x\n001,NaN\n")
    assert checker.compare_table(exp, act, 1e9, "t")


def test_malformed_executor_is_a_contract_error(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    passing_results(results)
    (results / "executor.yaml").write_text("executor: [unclosed\n")
    assert checker.main([str(tests), str(results)]) == 2


def test_shape_output_named_path(tmp_path, capsys):
    """An output key called `path` is a name, not a file slot."""
    from scripts.models import parse_outputs
    shape = checker.result_shape(parse_outputs({"path": "string", "n": ["number", "null"]}))
    assert shape["path"] == "string" and shape["n"] == ["number", "null"]


def test_cached_remote_file_is_verified(tmp_path, monkeypatch):
    from scripts.models import FileRef
    data = b"id,x\n001,1\n"
    import hashlib
    digest = hashlib.sha256(data).hexdigest()
    ref = FileRef(url="https://example.org/t.csv", sha256=digest)
    results = tmp_path / "results"
    cache = results / checker.CACHE_DIR
    cache.mkdir(parents=True)
    (cache / f"{digest}.csv").write_bytes(b"id,x\n001,999\n")      # tampered cache
    calls = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            calls.append(1)
            return data

    monkeypatch.setattr(checker.urllib.request, "urlopen", lambda url: Resp())
    path = checker.resolve_expected_file(tmp_path, results, ref)
    assert path.read_bytes() == data and calls == [1]        # re-downloaded, not trusted
    checker.resolve_expected_file(tmp_path, results, ref)
    assert calls == [1]                                        # good cache reused


def test_nested_file_slot_rejected():
    with pytest.raises(ValidationError, match="direct value of inputs"):
        ProtocolTest(**exact_case(inputs={"files": {"a": {"path": "input.csv"}}}))
    with pytest.raises(ValidationError, match="direct value of expected_outputs"):
        ProtocolTest(**exact_case(expected_outputs={"tables": [{"path": "out.csv"}]}))


def test_shape_refusal_creates_nothing(repo, tmp_path, capsys):
    inside = repo / "protocols/example-protocol/results"
    assert checker.main(["--shape", str(repo / "protocols/example-protocol/tests"), str(inside)]) == 2
    assert not inside.exists()


def test_shape_refuses_a_symlink_in_tests_before_creating_anything(repo, tmp_path, capsys):
    basic = repo / "protocols/example-protocol/tests/basic"
    (basic / "input.csv").rename(basic / "real.csv")
    (basic / "input.csv").symlink_to("real.csv")
    results, bundle = tmp_path / "results", tmp_path / "bundle"
    assert checker.main(["--shape", str(basic.parent), str(results), "--bundle", str(bundle)]) == 2
    assert "symlink" in capsys.readouterr().err
    assert not results.exists() and not bundle.exists()


def copy_with_tests(tmp_path) -> Path:
    dst = tmp_path / "protocols" / "example-protocol"
    shutil.copytree(WITH_TESTS, dst)
    return dst


def test_validator_refuses_a_symlink_in_tests(tmp_path):
    proto = copy_with_tests(tmp_path)
    basic = proto / "tests/basic"
    (basic / "input.csv").rename(basic / "real.csv")
    (basic / "input.csv").symlink_to("real.csv")
    _, errors = validate_tests_dir(proto)
    assert errors == ["tests/basic/input.csv is a symlink; tests/ may not contain symlinks"]


def test_validator_refuses_a_ragged_expected_table(tmp_path):
    proto = copy_with_tests(tmp_path)
    retained = proto / "tests/basic/retained.csv"
    retained.write_text(retained.read_text().rstrip("\n") + ",extra\n")
    _, errors = validate_tests_dir(proto)
    assert any("'retained_matrix': row" in e and "cells but the header has" in e for e in errors), errors


def test_table_width_and_precision(tmp_path):
    exp, act = tmp_path / "exp.csv", tmp_path / "act.csv"
    exp.write_text("id,x\n001,9007199254740993\n")
    act.write_text("id,x\n001,9007199254740992\n")           # adjacent integers beyond float precision
    assert checker.compare_table(exp, act, 0, "t")
    act.write_text("id,x\n001,9007199254740993\n")
    assert checker.compare_table(exp, act, 0, "t") == []
    act.write_text("id,x\n001\n")                           # ragged actual row is a failure
    assert "malformed" in checker.compare_table(exp, act, 0, "t")[0]
    act.write_text("")                                       # empty actual file is a failure
    assert "malformed" in checker.compare_table(exp, act, 0, "t")[0]
    exp.write_text("id,x\n001,1,2\n")                       # ragged expected row is a broken test
    act.write_text("id,x\n001,1\n")
    with pytest.raises(checker.ContractError):
        checker.compare_table(exp, act, 0, "t")


def test_result_symlink_outside_results_fails(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    passing_results(results)
    executor(results)
    (results / "basic/retained.csv").unlink()
    (results / "basic/retained.csv").symlink_to(tests / "basic/retained.csv")
    assert checker.main(["--test", "basic", str(tests), str(results)]) == 1
    assert "resolves outside" in capsys.readouterr().out


def test_timestamps_must_carry_a_timezone(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    passing_results(results)
    executor(results, started="2026-10-20")
    assert checker.main([str(tests), str(results)]) == 2
    executor(results, started="2026-10-20T06:30:00+02:00")
    assert checker.main([str(tests), str(results)]) == 0
    record = yaml.safe_load((results / "run.yaml").read_text())
    assert record["started"] == "2026-10-20T04:30:00Z"


def test_shape_downloads_and_verifies_remote_inputs(repo, tmp_path, capsys, monkeypatch):
    import hashlib
    data = b"feature,s1\nA,1\n"
    digest = hashlib.sha256(data).hexdigest()
    test_yaml = repo / "protocols/example-protocol/tests/basic/test.yaml"
    t = yaml.safe_load(test_yaml.read_text())
    t["inputs"]["data"] = {"url": "https://example.org/input.csv", "sha256": digest}
    test_yaml.write_text(yaml.safe_dump(t))

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return data

    monkeypatch.setattr(checker.urllib.request, "urlopen", lambda url: Resp())
    results = tmp_path / "results"
    rc, out = shape(repo, results, capsys, "--test", "basic")
    assert rc == 0
    given = out["tests"][0]["inputs"]["data"]
    assert given["url"] == "https://example.org/input.csv"
    assert Path(given["path"]).read_bytes() == data
    assert Path(given["path"]).resolve().is_relative_to(results.resolve())
    # a digest mismatch refuses before anything is executed
    t["inputs"]["data"]["sha256"] = "0" * 64
    test_yaml.write_text(yaml.safe_dump(t))
    assert checker.main(["--shape", str(repo / "protocols/example-protocol/tests"), str(tmp_path / "r2"), "--test", "basic"]) == 2


def test_mixed_int_float_precision(tmp_path):
    cv = lambda e, a, tol=0: checker.compare_value(e, a, tol, "k", tmp_path, tmp_path, tmp_path)  # noqa: E731
    assert cv(9007199254740993, 9007199254740992.0)
    assert cv(9007199254740993, 9007199254740993) == []


def test_unterminated_quote_is_malformed(tmp_path):
    exp, act = tmp_path / "exp.csv", tmp_path / "act.csv"
    exp.write_text("id,x\n001,3\n")
    act.write_text('id,x\n001,"3')
    assert "malformed" in checker.compare_table(exp, act, 0, "t")[0]


def test_symlinks_in_source_and_results_are_refused(repo, tmp_path, capsys):
    tests = repo / "protocols/example-protocol/tests"
    real = tmp_path / "elsewhere"
    shutil.copytree(tests / "basic", real)
    (tests / "linked").symlink_to(real)
    assert checker.main(["--shape", str(tests), str(tmp_path / "r1")]) == 2
    (tests / "linked").unlink()
    results = tmp_path / "results"
    shape(repo, results, capsys)
    old = tmp_path / "old-run"
    passing_results(old)
    passing_results(results)
    shutil.rmtree(results / "basic")
    (results / "basic").symlink_to(old / "basic")
    executor(results)
    assert checker.main(["--test", "basic", str(tests), str(results)]) == 1
    assert "symlink" in capsys.readouterr().out


def test_contract_errors_exit_2(repo, tmp_path, capsys):
    tests = repo / "protocols/example-protocol/tests"
    results = tmp_path / "results"
    shape(repo, results, capsys)
    (results / "source.yaml").write_text("- not a mapping\n")
    passing_results(results)
    executor(results)
    assert checker.main([str(tests), str(results)]) == 2
    (repo / "protocols/example-protocol/protocol.md").write_text("---\nname: [unclosed\n---\n")
    assert checker.main(["--shape", str(tests), str(tmp_path / "r2")]) == 2


def test_remote_input_path_is_absolute_for_relative_results_dir(repo, tmp_path, capsys, monkeypatch):
    import hashlib
    data = b"feature,s1\nA,1\n"
    test_yaml = repo / "protocols/example-protocol/tests/basic/test.yaml"
    t = yaml.safe_load(test_yaml.read_text())
    t["inputs"]["data"] = {"url": "https://example.org/input.csv", "sha256": hashlib.sha256(data).hexdigest()}
    test_yaml.write_text(yaml.safe_dump(t))

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return data

    monkeypatch.setattr(checker.urllib.request, "urlopen", lambda url: Resp())
    monkeypatch.chdir(tmp_path)
    rc = checker.main(["--shape", str(repo / "protocols/example-protocol/tests"), "rel-results", "--test", "basic"])
    assert rc == 0
    out = yaml.safe_load(capsys.readouterr().out)
    assert Path(out["tests"][0]["inputs"]["data"]["path"]).is_absolute()


def test_url_validation_and_name():
    from scripts.models import FileRef
    d = "a" * 64
    for bad in ("https:///input.csv", "https://example.org:nope/input.csv", "ftp://example.org/x.csv"):
        with pytest.raises(ValidationError):
            FileRef(url=bad, sha256=d)
    ref = FileRef(url="https://example.org/expected.csv?token=a/b", sha256=d)
    assert ref.name == "expected.csv" and ref.is_table


def test_unsupported_expectation_types_rejected():
    import datetime
    with pytest.raises(ValidationError, match="unsupported value of type date"):
        ProtocolTest(**exact_case(expected_outputs={"day": datetime.date(2026, 10, 18)}))
    with pytest.raises(ValidationError, match="unsupported value"):
        ProtocolTest(**{"name": "d", "description": "x", "inputs": {},
                        "evaluation": {"mode": "diagnostic", "accepted_outcomes": [
                            {"label": "r", "outcome": "completed",
                             "expected_outputs": {"when": [datetime.datetime(2026, 1, 1)]}}]}})


def test_tolerance_boundary_is_exact(tmp_path):
    exp, act = tmp_path / "exp.csv", tmp_path / "act.csv"
    exp.write_text("id,x\n001,0\n")
    act.write_text("id,x\n001,1.0000000000000000000000000001e-12\n")
    assert checker.compare_table(exp, act, 1e-12, "t")          # just outside
    act.write_text("id,x\n001,1e-12\n")
    assert checker.compare_table(exp, act, 1e-12, "t") == []    # on the boundary


def test_ignored_input_is_uncommitted(repo, tmp_path, capsys):
    (repo / ".gitignore").write_text("*.secret\n")
    subprocess.run(["git", "-C", str(repo), "add", ".gitignore"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "ignore"], check=True)
    (repo / "protocols/example-protocol/tests/basic/extra.secret").write_text("x")
    results = tmp_path / "results"
    assert shape(repo, results, capsys)[0] == 0
    source = yaml.safe_load((results / "source.yaml").read_text())
    assert source["uncommitted"] is True and source["protocol_commit"] is None


def test_symlinked_result_yaml_fails(repo, tmp_path, capsys):
    tests = repo / "protocols/example-protocol/tests"
    results = tmp_path / "results"
    shape(repo, results, capsys)
    old = tmp_path / "old"
    passing_results(old)
    passing_results(results)
    (results / "basic/result.yaml").unlink()
    (results / "basic/result.yaml").symlink_to(old / "basic/result.yaml")
    executor(results)
    assert checker.main(["--test", "basic", str(tests), str(results)]) == 1
    assert "symlink" in capsys.readouterr().out


def test_parameter_named_path_does_not_shield_siblings():
    import datetime
    with pytest.raises(ValidationError, match="unsupported value of type date"):
        ProtocolTest(**exact_case(expected_outputs={"path": "literal", "day": datetime.date(2026, 10, 18)}))


def test_checker_rejects_stray_files_and_symlinked_tests_root(repo, tmp_path, capsys):
    tests = repo / "protocols/example-protocol/tests"
    (tests / "README.md").write_text("notes\n")
    assert checker.main(["--shape", str(tests), str(tmp_path / "r1")]) == 2
    (tests / "README.md").unlink()
    real = tmp_path / "real-tests"
    shutil.move(str(tests), str(real))
    tests.symlink_to(real)
    assert checker.main(["--shape", str(tests), str(tmp_path / "r2")]) == 2


def test_undownloadable_url_is_a_contract_error(tmp_path):
    from scripts.models import FileRef
    ref = FileRef(url="https://example.org/my input.csv", sha256="a" * 64)
    with pytest.raises(checker.ContractError, match="could not download"):
        checker.resolve_expected_file(tmp_path, tmp_path / "results", ref)


def test_compare_value_scalars(tmp_path):
    cv = lambda e, a, tol=0: checker.compare_value(e, a, tol, "k", tmp_path, tmp_path, tmp_path)  # noqa: E731
    assert cv(1, 1.0) == []
    assert cv(True, 1)                   # a boolean is not a number
    assert cv(1, True)
    assert cv(None, None) == [] and cv(None, "null")
    assert cv("a", "a") == [] and cv("a", "b")
    assert cv([1, 2], [1, 2]) == [] and cv([1, 2], [2, 1])
    assert cv(1.0, 1.05, 0.1) == [] and cv(1.0, 1.2, 0.1)


# ---------------------------------------------------------------------------
# Check once, timestamps, and the bundle (ADR 0019)
# ---------------------------------------------------------------------------

def test_a_run_is_checked_once(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    passing_results(results)
    assert checker.main([str(tests), str(results)]) == 2           # no executor.yaml: no record,
    assert not (results / "run.yaml").exists()                      # so it can be fixed and checked
    executor(results)
    assert checker.main([str(tests), str(results)]) == 0
    first = (results / "run.yaml").read_text()
    (results / "basic/retained.csv").write_text("feature,sample_1,sample_2\nC,0,0\nD,0,0\n")
    assert checker.main([str(tests), str(results)]) == 2
    assert "already checked" in capsys.readouterr().err
    assert (results / "run.yaml").read_text() == first


def test_timestamps_are_ordered_against_the_checker(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    passing_results(results)
    now = datetime.now(timezone.utc)
    executor(results, started=stamp(now), finished=stamp(now - timedelta(minutes=1)))
    assert checker.main([str(tests), str(results)]) == 2
    assert "is after 'finished'" in capsys.readouterr().err
    executor(results, started=stamp(now - timedelta(days=2)), finished=stamp(now - timedelta(days=1)))
    assert checker.main([str(tests), str(results)]) == 2
    assert "before --shape" in capsys.readouterr().err
    executor(results, finished=stamp(now + timedelta(minutes=11)))
    assert checker.main([str(tests), str(results)]) == 2
    assert "later than now" in capsys.readouterr().err
    executor(results, checked=stamp(now))
    assert checker.main([str(tests), str(results)]) == 2            # reserved: the checker writes it
    executor(results)
    assert checker.main([str(tests), str(results)]) == 0
    record = yaml.safe_load((results / "run.yaml").read_text())
    source = yaml.safe_load((results / "source.yaml").read_text())
    assert record["shaped"] == source["taken"]
    assert record["shaped"] <= record["finished"] <= record["checked"]


def test_bundle_holds_what_the_executor_may_see_and_nothing_else(repo, tmp_path, capsys):
    results, bundle = tmp_path / "results", tmp_path / "bundle"
    tests = repo / "protocols/example-protocol/tests"
    rc, out = shape(repo, results, capsys, "--bundle", str(bundle))
    assert rc == 0
    d = ids(results)
    assert sorted(d.values()) == ["test_01", "test_02"]                 # opaque, in random order
    files = sorted(p.relative_to(bundle).as_posix() for p in bundle.rglob("*") if p.is_file())
    assert files == ["inputs/test_01/data.csv", "inputs/test_02/data.csv", "protocol.md", "shape.yaml"]
    assert (bundle / "results").is_dir() and not any((bundle / "results").iterdir())
    assert (bundle / "protocol.md").read_bytes() == (tests.parent / "protocol.md").read_bytes()
    assert yaml.safe_load((bundle / "shape.yaml").read_text()) == out
    assert out["results_directory"] == str((bundle / "results").resolve())
    assert [t["id"] for t in out["tests"]] == ["test_01", "test_02"]
    basic = next(t for t in out["tests"] if t["id"] == d["basic"])
    assert basic["test_directory"] == str((bundle / "inputs" / d["basic"]).resolve())
    assert basic["inputs"]["data"] == {"path": "data.csv"}             # named after the key, not the author's file
    assert (bundle / "inputs" / d["basic"] / "data.csv").read_bytes() == (tests / "basic/input.csv").read_bytes()
    text = (bundle / "shape.yaml").read_text()
    for leak in ("6.5", "basic", "orientation", "input.csv", "description"):
        assert leak not in text, leak
    # the executor writes into the bundle; the checker reads from there and records in results
    passing_results(bundle / "results", d)
    executor(results, executor={"agent": "pytest", "isolation": "subagent"})
    assert checker.main([str(tests), str(results)]) == 0
    record = yaml.safe_load((results / "run.yaml").read_text())
    assert [(t["name"], t["id"], t["result"]) for t in record["tests"]] == [
        ("basic", d["basic"], "pass"), ("orientation", d["orientation"], "pass")]   # real names kept
    assert record["executor"]["isolation"] == "subagent"
    assert not (bundle / "run.yaml").exists()


def test_bundle_ignores_results_written_beside_the_record(repo, tmp_path, capsys):
    results, bundle = tmp_path / "results", tmp_path / "bundle"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys, "--bundle", str(bundle))
    passing_results(results)                                        # the wrong place
    executor(results)
    assert checker.main([str(tests), str(results)]) == 3            # nothing compared
    assert "Nothing was compared." in capsys.readouterr().out


def test_bundle_location_is_refused_before_anything_is_created(repo, tmp_path, capsys):
    tests = str(repo / "protocols/example-protocol/tests")
    results = tmp_path / "results"
    for bundle in (repo / "bundle", results / "bundle"):
        assert checker.main(["--shape", tests, str(results), "--bundle", str(bundle)]) == 2
        assert not results.exists() and not bundle.exists()
    bundle = tmp_path / "bundle"
    assert checker.main(["--shape", tests, str(bundle / "results"), "--bundle", str(bundle)]) == 2
    assert not bundle.exists()
    bundle.mkdir()
    (bundle / "left-over").write_text("x")
    assert checker.main(["--shape", tests, str(results), "--bundle", str(bundle)]) == 2
    assert not results.exists()
    assert checker.main([tests, str(results), "--bundle", str(tmp_path / "b2")]) == 2   # only with --shape


def _composite(repo: Path, deps: dict, uses: list):
    """Make example-protocol use `uses`, and write each dependency in `deps` (name -> (version, uses))."""
    pin = lambda name, version: {"name": name, "repository": "example/repo", "version": version}  # noqa: E731
    md = repo / "protocols/example-protocol/protocol.md"
    md.write_text(md.read_text().replace("protocols_used: []", "protocols_used: " + yaml.safe_dump(
        [pin(*u) for u in uses], default_flow_style=True).strip()))
    for name, (version, dep_uses) in deps.items():
        fm = {"name": name, "version": version, "protocols_used": [pin(*u) for u in dep_uses]}
        (repo / "protocols" / name).mkdir()
        (repo / "protocols" / name / "protocol.md").write_text("---\n" + yaml.safe_dump(fm) + "---\n\n# x\n")
        (repo / "protocols" / name / "tests").mkdir()
        (repo / "protocols" / name / "tests" / "secret.csv").write_text("answer\n")


def test_bundle_copies_dependencies_from_the_checkout(repo, tmp_path, capsys):
    _composite(repo, {"dep-a": ("1.0.0", [("dep-b", "2.0.0")]), "dep-b": ("2.0.0", [])}, [("dep-a", "1.0.0")])
    bundle = tmp_path / "bundle"
    rc, _ = shape(repo, tmp_path / "results", capsys, "--bundle", str(bundle))
    assert rc == 0
    assert sorted(p.relative_to(bundle).as_posix() for p in (bundle / "protocols").rglob("*") if p.is_file()) == [
        "protocols/dep-a/protocol.md", "protocols/dep-b/protocol.md"]   # transitively, and no tests


@pytest.mark.parametrize("deps, uses, message", [
    ({}, [("dep-a", "1.0.0")], "waits on #55"),
    ({"dep-a": ("1.1.0", [])}, [("dep-a", "1.0.0")], "pins 'dep-a' at 1.0.0"),
    ({"dep-a": ("1.0.0", [("dep-b", "1.0.0")]), "dep-b": ("2.0.0", [])},
     [("dep-a", "1.0.0"), ("dep-b", "2.0.0")], "pinned at both"),
])
def test_bundle_refuses_dependencies_it_cannot_copy(repo, tmp_path, capsys, deps, uses, message):
    _composite(repo, deps, uses)
    tests = str(repo / "protocols/example-protocol/tests")
    assert checker.main(["--shape", tests, str(tmp_path / "results"), "--bundle", str(tmp_path / "bundle")]) == 2
    assert message in capsys.readouterr().err
    assert not (tmp_path / "results").exists() and not (tmp_path / "bundle").exists()


def test_bundle_copies_a_verified_remote_input(repo, tmp_path, capsys, monkeypatch):
    import hashlib
    data = b"feature,s1\nA,1\n"
    test_yaml = repo / "protocols/example-protocol/tests/basic/test.yaml"
    t = yaml.safe_load(test_yaml.read_text())
    t["inputs"]["data"] = {"url": "https://example.org/remote.csv", "sha256": hashlib.sha256(data).hexdigest()}
    test_yaml.write_text(yaml.safe_dump(t))

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return data

    monkeypatch.setattr(checker.urllib.request, "urlopen", lambda url: Resp())
    bundle = tmp_path / "bundle"
    rc, out = shape(repo, tmp_path / "results", capsys, "--test", "basic", "--bundle", str(bundle))
    assert rc == 0
    assert out["tests"][0]["inputs"]["data"] == {"path": "data.csv"}
    assert (bundle / "inputs/test_01/data.csv").read_bytes() == data


@pytest.mark.parametrize("inputs, message", [
    ({"data.csv": {"url": "https://example.org/x/raw", "sha256": "a" * 64}}, "would both be data.csv"),
    ({"a/b": {"path": "input.csv"}}, "input 'a/b' cannot name a file"),
    ({".hidden": {"path": "input.csv"}}, "input '.hidden' cannot name a file"),
    ({"Data": {"path": "input.csv"}}, "on a case-insensitive file system"),
])
def test_bundle_refuses_input_paths_before_anything_is_created(repo, tmp_path, capsys, inputs, message):
    test_yaml = repo / "protocols/example-protocol/tests/basic/test.yaml"
    t = yaml.safe_load(test_yaml.read_text())
    t["inputs"].update(inputs)
    test_yaml.write_text(yaml.safe_dump(t))
    tests = str(repo / "protocols/example-protocol/tests")
    assert checker.main(["--shape", tests, str(tmp_path / "results"), "--bundle", str(tmp_path / "bundle"),
                         "--test", "basic"]) == 2
    assert message in capsys.readouterr().err
    assert not (tmp_path / "results").exists() and not (tmp_path / "bundle").exists()


# ---------------------------------------------------------------------------
# What decides a run's outcome (ADR 0020)
# ---------------------------------------------------------------------------

def archived_digest(results: Path) -> str:
    """The digest as agent-protocol-runs recomputes it from an archived results/ directory,
    written independently of the checker: paths relative to the run directory."""
    import hashlib
    h = hashlib.sha256()
    run_dir = results.parent
    for p in sorted((p for p in results.rglob("*") if p.is_file()),
                    key=lambda p: p.relative_to(run_dir).as_posix()):
        h.update(p.relative_to(run_dir).as_posix().encode("utf-8") + b"\0" + p.read_bytes() + b"\0")
    return "sha256:" + h.hexdigest()


def test_results_digest_covers_the_bundle_results_and_nothing_else(repo, tmp_path, capsys):
    results, bundle = tmp_path / "results", tmp_path / "bundle"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys, "--bundle", str(bundle))
    passing_results(bundle / "results", ids(results))
    (bundle / "results/notes.txt").write_text("an extra file the executor left\n")
    (bundle / "work").mkdir()
    (bundle / "work/script.py").write_text("print(1)\n")
    executor(results)
    assert checker.main([str(tests), str(results)]) == 0
    record = yaml.safe_load((results / "run.yaml").read_text())
    assert record["results_digest"] == archived_digest(bundle / "results")
    # an archived copy of results/ alone reproduces it, wherever it is kept
    copy = tmp_path / "archive/run/results"
    shutil.copytree(bundle / "results", copy)
    assert archived_digest(copy) == record["results_digest"]
    (copy / ids(results)["basic"] / "retained.csv").write_text("feature,sample_1,sample_2\nC,5,8.0\nD,10,11\n")
    assert archived_digest(copy) != record["results_digest"]


def test_results_digest_without_a_bundle_covers_the_test_subdirectories(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    passing_results(results)
    (results / checker.CACHE_DIR).mkdir()
    (results / checker.CACHE_DIR / "cached.csv").write_text("id\n1\n")
    executor(results)
    assert checker.main([str(tests), str(results)]) == 0
    record = yaml.safe_load((results / "run.yaml").read_text())
    copy = tmp_path / "archive/run/results"
    for name in ("basic", "orientation"):
        shutil.copytree(results / name, copy / name)
    assert record["results_digest"] == archived_digest(copy)


def test_results_digest_skips_symlinks_rather_than_refusing_the_run(repo, tmp_path, capsys):
    results, bundle = tmp_path / "results", tmp_path / "bundle"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys, "--bundle", str(bundle))
    passing_results(bundle / "results", ids(results))
    expected = archived_digest(bundle / "results")      # the archive refuses symlinks outright
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "x.txt").write_text("x\n")
    (bundle / "results/link.txt").symlink_to(outside / "x.txt")
    (bundle / "results/linked-dir").symlink_to(outside)
    executor(results)
    assert checker.main([str(tests), str(results)]) == 0
    assert yaml.safe_load((results / "run.yaml").read_text())["results_digest"] == expected


def test_results_digest_hashes_an_unreadable_file_rather_than_refusing_the_run(repo, tmp_path, capsys):
    import hashlib
    results, bundle = tmp_path / "results", tmp_path / "bundle"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys, "--bundle", str(bundle))
    passing_results(bundle / "results", ids(results))
    locked = bundle / "results/locked.txt"
    locked.write_text("the executor left this unreadable\n")
    locked.chmod(0)
    try:
        if os.access(locked, os.R_OK):
            pytest.skip("permissions are not enforced here (running as root)")
        executor(results)
        assert checker.main([str(tests), str(results)]) == 0
        record = yaml.safe_load((results / "run.yaml").read_text())
        digest = record["results_digest"]
    finally:
        locked.chmod(0o644)
    # the same tree with the marker as the file's contents
    assert record["unreadable_results"] == ["results/locked.txt"]
    locked.write_bytes(checker.UNREADABLE_MARKER)
    assert digest == archived_digest(bundle / "results")


def test_results_digest_is_reserved(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    passing_results(results)
    executor(results, results_digest="sha256:00")
    assert checker.main([str(tests), str(results)]) == 2
    assert "results_digest" in capsys.readouterr().err
    assert not (results / "run.yaml").exists()


def test_an_abandoned_run_is_checked_and_recorded(repo, tmp_path, capsys):
    results, bundle = tmp_path / "results", tmp_path / "bundle"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys, "--bundle", str(bundle))
    executor(results, abandoned="the harness stopped returning tool results")
    # nothing compared: exit 3, with a record, unlike a contract error
    assert checker.main([str(tests), str(results)]) == 3
    out = capsys.readouterr().out
    assert "Abandoned: the harness stopped returning tool results" in out
    assert "Nothing was compared." in out
    record = yaml.safe_load((results / "run.yaml").read_text())
    assert record["abandoned"] == "the harness stopped returning tool results"
    assert [t["result"] for t in record["tests"]] == ["not_run", "not_run"]
    assert record["results_digest"] == archived_digest(bundle / "results")


def test_an_abandoned_run_compares_what_was_written(repo, tmp_path, capsys):
    results, bundle = tmp_path / "results", tmp_path / "bundle"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys, "--bundle", str(bundle))
    passing_results(bundle / "results", ids(results))
    shutil.rmtree(bundle / "results" / ids(results)["orientation"])
    executor(results, abandoned="stopped by the invoker after 30 minutes")
    assert checker.main([str(tests), str(results)]) == 3
    record = yaml.safe_load((results / "run.yaml").read_text())
    assert [t["result"] for t in record["tests"]] == ["pass", "not_run"]


@pytest.mark.parametrize("reason", ["", "   ", True, ["broken"]])
def test_abandoned_needs_a_reason(repo, tmp_path, capsys, reason):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    executor(results, abandoned=reason)
    assert checker.main([str(tests), str(results)]) == 2
    assert "abandoned" in capsys.readouterr().err
    assert not (results / "run.yaml").exists()


# ---------------------------------------------------------------------------
# One result shape for every test (ADR 0021)
# ---------------------------------------------------------------------------

from scripts.models import parse_outputs  # noqa: E402
from scripts.validate_protocol import validate_tests_dir  # noqa: E402


@pytest.mark.parametrize("raw, message", [
    (None, "non-empty mapping"),
    ({}, "non-empty mapping"),
    ({"outcome": "string"}, "reserved key 'outcome'"),
    ({"n": "integer"}, "unknown type 'integer'"),
    ({"n": None}, 'quote \\"null\\"'),
    ({"n": ["number", "number"]}, "lists a type twice"),
    ({"n": []}, "must be a type"),
    ({"t": {"file": "tsv", "header": ["a"]}}, "'t'"),
    ({"t": {"file": "csv", "header": []}}, "non-empty list"),
    ({"t": {"file": "csv", "header": {"input": ""}}}, "non-empty list"),
    ({"t": {"file": "csv"}}, "Field required"),
])
def test_outputs_yaml_schema(raw, message):
    with pytest.raises(ValueError, match=message.replace("(", r"\(").replace("[", r"\[")):
        parse_outputs(raw)


def test_outputs_yaml_accepts_each_header_rule():
    specs = parse_outputs({"n": ["number", "null"], "a": {"file": "csv", "header": ["id", "x"]},
                           "b": {"file": "csv", "header": {"input": "data"}},
                           "c": {"file": "csv", "header": "withheld"}})
    assert specs["n"] == ["number", "null"] and specs["b"].header_input() == "data"


def _protocol_with_tests(repo):
    return repo / "protocols/example-protocol"


def edit_outputs(repo, **changes):
    path = _protocol_with_tests(repo) / "tests/outputs.yaml"
    data = yaml.safe_load(path.read_text())
    for k, v in changes.items():
        if v is None:
            data.pop(k)
        else:
            data[k] = v
    write_yaml(path, data)


def test_validator_requires_outputs_yaml(repo, tmp_path, capsys):
    protocol = _protocol_with_tests(repo)
    assert validate_tests_dir(protocol) == (2, [])
    (protocol / "tests/outputs.yaml").unlink()
    _, errors = validate_tests_dir(protocol)
    assert errors and "outputs.yaml is missing" in errors[0]
    assert checker.main(["--shape", str(protocol / "tests"), str(tmp_path / "r")]) == 2   # the checker refuses too
    assert "outputs.yaml is missing" in capsys.readouterr().err


@pytest.mark.parametrize("changes, message", [
    ({"m": None}, "expected_outputs: 'm' is not declared"),
    ({"retained_features": None}, "outcome 'orientation_corrected': 'retained_features' is not declared"),
    ({"cutoff": "string"}, "'cutoff' is number, but tests/outputs.yaml declares ['string']"),
    ({"summary": {"file": "csv", "header": "withheld"}}, "'summary' is declared a table, but the test expects mapping"),
    ({"retained_matrix": "string"}, "'retained_matrix' is a file"),
    ({"retained_matrix": {"file": "csv", "header": ["feature", "s1", "s2"]}},
     "has header ['feature', 'sample_1', 'sample_2'], but tests/outputs.yaml gives ['feature', 's1', 's2']"),
    ({"retained_matrix": {"file": "csv", "header": {"input": "counts"}}},
     "takes its header from input 'counts', which this test does not supply as a CSV file"),
])
def test_validator_checks_each_test_against_outputs_yaml(repo, changes, message):
    edit_outputs(repo, **changes)
    _, errors = validate_tests_dir(_protocol_with_tests(repo))
    assert any(message in e for e in errors), errors


def test_header_from_input_must_match(repo):
    retained = _protocol_with_tests(repo) / "tests/basic/retained.csv"
    retained.write_text("feature,s1,s2\nC,5,8\nD,10,10\n")
    _, errors = validate_tests_dir(_protocol_with_tests(repo))
    assert any("but input 'data' gives ['feature', 'sample_1', 'sample_2']" in e for e in errors), errors
    edit_outputs(repo, retained_matrix={"file": "csv", "header": "withheld"})
    assert validate_tests_dir(_protocol_with_tests(repo)) == (2, [])


def test_exact_tests_need_completed_and_an_observation(repo, tmp_path, capsys):
    results = tmp_path / "results"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys)
    executor(results)
    passing_results(results)
    basic = yaml.safe_load((results / "basic/result.yaml").read_text())
    write_yaml(results / "basic/result.yaml", {"outcome": "refused", "observation": "Looked wrong."})
    assert check_variant(tests, results, "--test", "basic") == 1
    assert "expected 'completed'" in capsys.readouterr().out
    write_yaml(results / "basic/result.yaml", {k: v for k, v in basic.items() if k != "observation"})
    assert check_variant(tests, results, "--test", "basic") == 1
    assert "observation: missing" in capsys.readouterr().out
    write_yaml(results / "basic/result.yaml", {k: v for k, v in basic.items() if k != "outcome"})
    assert check_variant(tests, results, "--test", "basic") == 1
    assert "outcome: None is not one of" in capsys.readouterr().out


def test_any_outcome_of_the_reported_kind_may_match(repo, tmp_path, capsys):
    tests = repo / "protocols/example-protocol/tests"
    t = yaml.safe_load((tests / "orientation/test.yaml").read_text())
    t["evaluation"]["accepted_outcomes"].append(
        {"label": "refused_for_theta", "outcome": "refused", "expected_absent": ["removed_features"],
         "expected_reason": "theta"})
    write_yaml(tests / "orientation/test.yaml", t)
    results = tmp_path / "results"
    shape(repo, results, capsys)
    executor(results)
    write_yaml(results / "orientation/result.yaml", {"outcome": "refused", "observation": "theta is out of range."})
    assert check_variant(tests, results, "--test", "orientation") == 0
    assert yaml.safe_load((results / "run.yaml").read_text())["tests"][0]["outcome"] == "refused_for_theta"
    write_yaml(results / "orientation/result.yaml", {"outcome": "refused", "observation": "Something else."})
    assert check_variant(tests, results, "--test", "orientation") == 1
    out = capsys.readouterr().out
    assert "[refused_for_orientation] observation: does not contain 'column'" in out
    assert "[refused_for_theta] observation: does not contain 'theta'" in out
    # a kind this test does not accept
    t["evaluation"]["accepted_outcomes"] = [o for o in t["evaluation"]["accepted_outcomes"] if o["outcome"] == "refused"]
    write_yaml(tests / "orientation/test.yaml", t)
    results = tmp_path / "results2"
    shape(repo, results, capsys)
    executor(results)
    passing_results(results)
    assert checker.main(["--test", "orientation", str(tests), str(results)]) == 1
    assert "this test accepts only ['refused']" in capsys.readouterr().out


def test_bundle_of_one_test_leaves_the_others_not_run(repo, tmp_path, capsys):
    results, bundle = tmp_path / "results", tmp_path / "bundle"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys, "--test", "basic", "--bundle", str(bundle))
    assert yaml.safe_load((results / "source.yaml").read_text())["tests"] == {"test_01": "basic"}
    passing_results(bundle / "results", {"basic": "test_01", "orientation": "unused"})
    shutil.rmtree(bundle / "results/unused")
    executor(results)
    assert checker.main([str(tests), str(results)]) == 3
    record = yaml.safe_load((results / "run.yaml").read_text())
    assert record["tests"] == [{"name": "basic", "id": "test_01", "result": "pass"},
                               {"name": "orientation", "result": "not_run"}]


def test_a_bundle_shaped_before_0_5_0_is_refused(repo, tmp_path, capsys):
    results, bundle = tmp_path / "results", tmp_path / "bundle"
    tests = repo / "protocols/example-protocol/tests"
    shape(repo, results, capsys, "--bundle", str(bundle))
    source = yaml.safe_load((results / "source.yaml").read_text())
    del source["tests"]
    write_yaml(results / "source.yaml", source)
    executor(results)
    assert checker.main([str(tests), str(results)]) == 2
    assert "before 0.5.0" in capsys.readouterr().err
