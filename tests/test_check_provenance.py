"""check_provenance.py: the sources a drafted protocol gives for its facts."""
import hashlib
import subprocess

import pytest
import yaml

from scripts import check_provenance as cp

FULLTEXT = (
    "Methods\n\nQuality control. Genes detected in fewer than 3 cells were re-\n"
    "moved, and cells with “more than 5% mitochondrial reads” were excluded.\n"
    "Clustering used the Leiden algorithm at resolution 0.8.\n"
)
SHA = hashlib.sha256(FULLTEXT.encode()).hexdigest()


@pytest.fixture
def repo(tmp_path):
    d = tmp_path / "code"
    d.mkdir()
    (d / "qc.R").write_text("x <- 1\nmin_cells <- 3\nmax_mt <- 10\n")
    run = lambda *a: subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True)
    run("init", "-q")
    run("add", ".")
    run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c")
    sha = subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD"], capture_output=True,
                         text=True, check=True).stdout.strip()
    return d, sha


def doc(facts, commit=None):
    source = {"citation": "10.1000/xyz", "text_sha256": SHA}
    if commit:
        source["code"] = {"repository": "https://example.org/r", "commit": commit}
    return {"source": source, "facts": facts}


def paper(quote, value, location="Methods"):
    return {"kind": "paper", "quote": quote, "location": location, "value": value}


def fact(fid, value, *sources):
    return {"id": fid, "in": "Materials", "fact": "a fact", "value": value, "sources": list(sources)}


def failures(d, code=None, protocol=None):
    results, summary = cp.check(d, FULLTEXT, SHA, code, protocol)
    return {(r["check"], r.get("fact")) for r in results if r["result"] == "fail"}, summary


def test_quote_matches_across_hyphenation_and_typographic_quotes():
    d = doc([fact("min-cells", 3, paper("Genes detected in fewer than 3 cells were removed", 3)),
             fact("max-mt", 5, paper('cells with "more than 5% mitochondrial reads"', 5))])
    assert failures(d)[0] == set()


def test_quote_not_in_text_fails():
    d = doc([fact("resolution", 1.0, paper("Leiden algorithm at resolution 1.0", 1.0))])
    assert ("paper_quote", "resolution") in failures(d)[0]


def test_changed_text_fails_the_digest():
    d = doc([])
    d["source"]["text_sha256"] = "0" * 64
    assert ("text_sha256", None) in failures(d)[0]


def test_not_stated_must_be_null_and_listed():
    fails, summary = failures(doc([fact("seed", 42)]))
    assert ("fact_value", "seed") in fails
    fails, summary = failures(doc([fact("seed", None)]))
    assert fails == set() and summary["not_stated"] == ["seed"]


def test_paper_and_code_disagree_is_a_conflict_until_an_author_chooses(repo):
    path, sha = repo
    code = {"kind": "code", "path": "qc.R", "lines": "3", "value": 10}
    p = paper("more than 5% mitochondrial reads", 5)
    fails, summary = failures(doc([fact("max-mt", 5, p, code)], sha), path)
    assert ("fact_value", "max-mt") in fails
    fails, summary = failures(doc([fact("max-mt", None, p, code)], sha), path)
    assert fails == set() and summary["conflicts"] == ["max-mt"]
    chosen = {"kind": "author", "note": "A. Author: the code produced the figures", "value": 10}
    fails, summary = failures(doc([fact("max-mt", 10, p, code, chosen)], sha), path)
    assert fails == set() and summary["author_supplied"] == ["max-mt"]


def test_code_line_must_exist_at_the_commit(repo):
    path, sha = repo
    ok = {"kind": "code", "path": "qc.R", "lines": "2", "value": 3}
    past_end = {"kind": "code", "path": "qc.R", "lines": "2-9", "value": 3}
    missing = {"kind": "code", "path": "nope.R", "lines": "1", "value": 3}
    fails, _ = failures(doc([fact("a", 3, ok), fact("b", 3, past_end), fact("c", 3, missing)], sha), path)
    assert fails == {("code_line", "b"), ("code_line", "c")}


def test_value_missing_from_cited_line_warns(repo):
    path, sha = repo
    d = doc([fact("a", 3, {"kind": "code", "path": "qc.R", "lines": "1", "value": 3})], sha)
    results, _ = cp.check(d, FULLTEXT, SHA, path)
    assert any(r["check"] == "value_in_source" and r["result"] == "warn" for r in results)


def test_open_facts_must_be_named_in_notes(tmp_path):
    md = tmp_path / "protocol.md"
    md.write_text("## Steps\n\n`seed` here does not count.\n\n## Notes\n\n- `other`\n\n## History & Reviews\n")
    fails, _ = failures(doc([fact("seed", None)]), protocol=md)
    assert ("listed_in_notes", "seed") in fails
    md.write_text("## Notes\n\n- `seed`: not stated in the paper.\n\n## History & Reviews\n")
    assert failures(doc([fact("seed", None)]), protocol=md)[0] == set()


def test_cli_exit_status(tmp_path):
    text = tmp_path / "paper.txt"
    text.write_bytes(FULLTEXT.encode())
    prov = tmp_path / "provenance.yaml"
    prov.write_text(yaml.safe_dump(doc([fact("seed", None)])))
    assert cp.main([str(prov), "--text", str(text)]) == 0
    prov.write_text(yaml.safe_dump(doc([fact("seed", 1)])))
    assert cp.main([str(prov), "--text", str(text)]) == 1
    assert cp.main([str(prov), "--text", str(tmp_path / "absent.txt")]) == 2


def test_jats_xml_is_read_as_text(tmp_path):
    xml = tmp_path / "paper.xml"
    xml.write_text("<article><body><sec><p>Clustering used the <italic>Leiden</italic> "
                   "algorithm at resolution 0.8.</p></sec></body></article>")
    assert cp.Text(cp.read_fulltext(xml)).contains("the Leiden algorithm at resolution 0.8")


def test_jats_block_elements_are_separated(tmp_path):
    xml = tmp_path / "paper.xml"
    xml.write_text("<article><sec><title>Quality control</title><p>Genes were removed.</p>"
                   "<p>Cells were kept.</p></sec></article>")
    text = cp.Text(cp.read_fulltext(xml))
    assert text.contains("Quality control Genes were removed. Cells were kept.")
    assert not text.contains("controlGenes")


def test_malformed_xml_exits_2(tmp_path):
    xml = tmp_path / "paper.xml"
    xml.write_text("<article><p>unclosed</article>")
    prov = tmp_path / "provenance.yaml"
    prov.write_text(yaml.safe_dump(doc([])))
    assert cp.main([str(prov), "--text", str(xml)]) == 2


def test_source_with_null_value_fails_and_is_not_counted():
    named_only = paper("Clustering used the Leiden algorithm at resolution 0.8", None)
    fails, summary = failures(doc([fact("resolution", None, named_only)]))
    assert ("source_fields", "resolution") in fails
    assert ("fact_value", "resolution") not in fails
    assert summary["not_stated"] == ["resolution"]
    stated = paper("Leiden algorithm at resolution 0.8", 0.8)
    fails, summary = failures(doc([fact("resolution", 0.8, stated, named_only)]))
    assert ("fact_value", "resolution") not in fails and summary["conflicts"] == []


def test_code_source_without_checkout_is_skipped(repo):
    _, sha = repo
    d = doc([fact("a", 3, {"kind": "code", "path": "qc.R", "lines": "2", "value": 3})], sha)
    results, _ = cp.check(d, FULLTEXT, SHA)
    assert {r["check"]: r["result"] for r in results}["code_line"] == "skip"
    assert {r["check"]: r["result"] for r in results}["code_commit"] == "skip"


def test_code_source_without_code_in_provenance_fails():
    d = doc([fact("a", 3, {"kind": "code", "path": "qc.R", "lines": "2", "value": 3})])
    assert ("code_line", "a") in failures(d)[0]


def test_author_source_needs_a_note():
    d = doc([fact("seed", 42, {"kind": "author", "value": 42})])
    assert ("author_note", "seed") in failures(d)[0]


def test_short_commit_and_bad_citation_fail():
    d = doc([], commit="abc1234")
    d["source"]["citation"] = "doi.org/10.1000/xyz"
    fails, _ = failures(d)
    assert {("code_commit", None), ("citation", None)} <= fails
