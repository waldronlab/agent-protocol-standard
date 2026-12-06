#!/usr/bin/env python3
"""Check the sources a drafted protocol gives for its facts.

Usage:
    check_provenance.py PROVENANCE --text FULLTEXT [--code CHECKOUT] [--protocol PROTOCOL_MD]

PROVENANCE is the provenance.yaml that `draft-protocol-from-source` writes beside
protocol.md. FULLTEXT is the paper's full text as supplied to the skill: JATS XML
(.xml) or plain text extracted from a PDF. CHECKOUT is a git checkout of the
analysis code; it must contain the commit provenance.yaml names, but need not
have it checked out.

provenance.yaml:

    source:
      citation: "10.1000/xyz"          # the paper: a DOI or PMID:12345678
      text_sha256: <hex>                # sha256 of FULLTEXT, so quotes are checked
                                        # against the same text they came from
      code:                             # omit when no code was supplied
        repository: https://github.com/owner/repo
        commit: <40-hex sha>
    facts:
      - id: min-cells-per-gene          # kebab-case, unique
        in: Materials                   # Materials, "Step 2", or frontmatter
        fact: Genes detected in fewer cells than this are removed
        value: 3                        # null while not stated or unresolved
        sources:
          - kind: paper
            quote: genes detected in fewer than 3 cells were removed
            location: Methods, Quality control
            value: 3
          - kind: code
            path: R/qc.R
            lines: "42"                 # or "40-44"
            value: 3
          - kind: author                # a value the author supplied or chose
            note: why
            value: 3

Checks, per source:

  * every source gives a non-null value. A quote that names a parameter but not
    its value is not a source for the value.
  * paper: the quote occurs in FULLTEXT, after both are normalised (Unicode NFKC,
    typographic quotes and dashes to ASCII, line-break hyphenation joined,
    whitespace collapsed). Case is kept.
  * code: the path exists at the commit, and the lines are within the file.
  * paper or code: the value's text appears in the quote or the cited lines.
    This is a warning, not a failure, since "0.8" and "0.80" are the same value.

Checks, per fact:

  * no sources: value is null. The fact is not stated.
  * an author source: value equals the author's value.
  * otherwise, sources that agree: value equals theirs. Sources that disagree:
    value is null until an author source chooses. The fact is a conflict.
  * with --protocol: every fact whose value is null or comes from an author
    source is named, in backticks by its id, in the protocol's `## Notes`.

It prints a YAML report. Its summary lists the facts that are not stated, the
conflicts, and the author-supplied values: the open questions for the author.

Exit status:

    0   no check failed (warnings and open questions allowed)
    1   a check failed
    2   it could not run (unreadable or malformed provenance, missing text)
"""
import argparse
import hashlib
import re
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

CHECKER_NAME = "check_provenance.py"
CHECKER_VERSION = "0.1.0"

ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
CITATION_RE = re.compile(r"^(10\.\d{4,9}/\S+|PMID:\d{1,9})$")
SHA1_RE = re.compile(r"^[0-9a-f]{40}$")
LINES_RE = re.compile(r"^(\d+)(?:-(\d+))?$")
KINDS = ("paper", "code", "author")

_TRANSLATE = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-",
    "−": "-", "­": None,
})


class ContractError(Exception):
    """The checker was given something it cannot check."""


def normalise(text: str, keep_hyphen: bool) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_TRANSLATE)
    text = re.sub(r"-[ \t]*\r?\n\s*", "-" if keep_hyphen else "", text)
    return re.sub(r"\s+", " ", text).strip()


# JATS elements that sit inside a run of text. Every other element, such as <p>, <title> or
# <td>, is a block and is separated from its neighbours by a space, so "<title>QC</title><p>Genes"
# reads "QC Genes", not "QCGenes".
JATS_INLINE = {"italic", "bold", "sub", "sup", "sc", "monospace", "underline", "overline",
               "roman", "sans-serif", "xref", "ext-link", "uri", "email", "abbrev",
               "named-content", "styled-content", "inline-formula", "inline-graphic"}
MATHML_NS = "{http://www.w3.org/1998/Math/MathML}"


def _jats_text(el) -> str:
    parts = [el.text or ""]
    for child in el:
        parts += [_jats_text(child), child.tail or ""]
    inner = "".join(parts)
    tag = el.tag if isinstance(el.tag, str) else ""
    if tag.startswith(MATHML_NS) or tag.rsplit("}", 1)[-1] in JATS_INLINE:
        return inner
    return f" {inner} "


def read_fulltext(path: Path) -> str:
    raw = path.read_bytes()
    if path.suffix.lower() == ".xml":
        try:
            return _jats_text(ET.fromstring(raw))
        except ET.ParseError as e:
            raise ContractError(f"{path}: not well-formed XML: {e}")
    return raw.decode("utf-8")


class Text:
    """The full text in both hyphenation readings, so a quote matches either."""

    def __init__(self, raw: str):
        self.variants = {normalise(raw, True), normalise(raw, False)}

    def contains(self, quote: str) -> bool:
        q = normalise(quote, True)
        return any(q in v for v in self.variants)


class Code:
    def __init__(self, checkout: Path, commit: str):
        self.checkout, self.commit, self.cache = checkout, commit, {}
        ok = subprocess.run(["git", "-C", str(checkout), "cat-file", "-e", f"{commit}^{{commit}}"],
                            capture_output=True)
        if ok.returncode != 0:
            raise ContractError(f"{checkout}: commit {commit} not found")

    def lines(self, path: str):
        """The file's lines at the commit, or None if it does not exist there."""
        if path not in self.cache:
            out = subprocess.run(["git", "-C", str(self.checkout), "show", f"{self.commit}:{path}"],
                                 capture_output=True)
            self.cache[path] = (out.stdout.decode("utf-8", "replace").splitlines()
                                if out.returncode == 0 else None)
        return self.cache[path]


def value_text(value) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def load_provenance(path: Path) -> dict:
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise ContractError(f"{path}: {e}")
    if not isinstance(doc, dict) or not isinstance(doc.get("source"), dict) \
            or not isinstance(doc.get("facts"), list):
        raise ContractError(f"{path}: needs a 'source' mapping and a 'facts' list")
    return doc


def notes_section(protocol_md: Path) -> str:
    text = protocol_md.read_text(encoding="utf-8")
    m = re.search(r"^## Notes[ \t]*\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    return m.group(1) if m else ""


def check(doc: dict, fulltext: str, text_sha256: str, code_checkout: Path = None,
          protocol_md: Path = None):
    results, summary = [], {"not_stated": [], "conflicts": [], "author_supplied": [],
                            "failed_sources": []}

    def add(check_name, result, detail="", fact=None, source=None):
        entry = {"check": check_name, "result": result}
        if fact is not None:
            entry["fact"] = fact
        if source is not None:
            entry["source"] = source
        if detail:
            entry["detail"] = detail
        results.append(entry)
        if result == "fail" and source is not None:
            summary["failed_sources"].append(f"{fact}[{source}]")

    src = doc["source"]
    citation = str(src.get("citation", ""))
    add("citation", "pass" if CITATION_RE.match(citation) else "fail",
        "" if CITATION_RE.match(citation) else f"'{citation}' is not a DOI or PMID:n")
    recorded = str(src.get("text_sha256", ""))
    add("text_sha256", "pass" if recorded == text_sha256 else "fail",
        "" if recorded == text_sha256 else
        f"provenance records {recorded or 'nothing'}, the text given is {text_sha256}")
    text = Text(fulltext)

    code = None
    code_src = src.get("code")
    if code_src is not None:
        commit = str(code_src.get("commit", "")) if isinstance(code_src, dict) else ""
        if not SHA1_RE.match(commit):
            add("code_commit", "fail", f"'{commit}' is not a full 40-character commit sha")
        elif code_checkout is None:
            add("code_commit", "skip", "no --code checkout given")
        else:
            code = Code(code_checkout, commit)
            add("code_commit", "pass")

    seen = set()
    for i, fact in enumerate(doc["facts"]):
        if not isinstance(fact, dict):
            add("fact", "fail", f"facts[{i}] is not a mapping")
            continue
        fid = str(fact.get("id", f"facts[{i}]"))
        if not ID_RE.match(fid):
            add("fact_id", "fail", "id must be kebab-case", fact=fid)
        if fid in seen:
            add("fact_id", "fail", "id is not unique", fact=fid)
        seen.add(fid)
        for key in ("in", "fact"):
            if not fact.get(key):
                add("fact_fields", "fail", f"missing '{key}'", fact=fid)
        sources = fact.get("sources") or []
        if not isinstance(sources, list):
            add("fact_fields", "fail", "'sources' is not a list", fact=fid)
            sources = []

        for j, s in enumerate(sources):
            kind = s.get("kind") if isinstance(s, dict) else None
            if kind not in KINDS:
                add("source_kind", "fail", f"kind must be one of {', '.join(KINDS)}", fact=fid, source=j)
                continue
            if s.get("value") is None:
                add("source_fields", "fail",
                    "needs a non-null 'value'; a source that does not give the value is not a source for it",
                    fact=fid, source=j)
            if kind == "paper":
                quote = str(s.get("quote") or "")
                if not quote or not s.get("location"):
                    add("paper_quote", "fail", "needs 'quote' and 'location'", fact=fid, source=j)
                elif not text.contains(quote):
                    add("paper_quote", "fail", "quote not found in the full text", fact=fid, source=j)
                else:
                    add("paper_quote", "pass", fact=fid, source=j)
                    if s.get("value") is not None and normalise(value_text(s["value"]), True) not in normalise(quote, True):
                        add("value_in_source", "warn", f"'{s['value']}' not in the quote", fact=fid, source=j)
            elif kind == "code":
                path, span = str(s.get("path") or ""), LINES_RE.match(str(s.get("lines") or ""))
                if not path or not span:
                    add("code_line", "fail", "needs 'path' and 'lines' as N or N-M", fact=fid, source=j)
                elif code_src is None:
                    add("code_line", "fail", "a code source, but provenance names no code", fact=fid, source=j)
                elif code is None:
                    add("code_line", "skip", "code not checked", fact=fid, source=j)
                else:
                    first, last = int(span.group(1)), int(span.group(2) or span.group(1))
                    lines = code.lines(path)
                    if lines is None:
                        add("code_line", "fail", f"{path} does not exist at the commit", fact=fid, source=j)
                    elif not 1 <= first <= last <= len(lines):
                        add("code_line", "fail", f"{path} has {len(lines)} lines; cited {first}-{last}",
                            fact=fid, source=j)
                    else:
                        add("code_line", "pass", fact=fid, source=j)
                        cited = "\n".join(lines[first - 1:last])
                        if s.get("value") is not None and value_text(s["value"]) not in cited:
                            add("value_in_source", "warn", f"'{s['value']}' not on {path}:{first}-{last}",
                                fact=fid, source=j)
            elif not s.get("note"):
                add("author_note", "fail", "an author source needs a 'note' saying who and why",
                    fact=fid, source=j)

        valid = [s for s in sources
                 if isinstance(s, dict) and s.get("kind") in KINDS and s.get("value") is not None]
        value = fact.get("value")
        authors = [s for s in valid if s["kind"] == "author"]
        found = {value_text(s["value"]) for s in valid if s["kind"] != "author"}
        if authors:
            summary["author_supplied"].append(fid)
            want = authors[-1]["value"]
            ok = value is not None and value_text(value) == value_text(want)
            add("fact_value", "pass" if ok else "fail",
                "" if ok else f"value is {value!r}; the author source gives {want!r}", fact=fid)
        elif not valid:
            summary["not_stated"].append(fid)
            add("fact_value", "pass" if value is None else "fail",
                "" if value is None else "no source states this value; it must be null", fact=fid)
        elif len(found) > 1:
            summary["conflicts"].append(fid)
            add("fact_value", "pass" if value is None else "fail",
                "" if value is None else
                f"sources disagree ({', '.join(sorted(found))}); null until an author source chooses",
                fact=fid)
        else:
            ok = value is not None and value_text(value) in found
            add("fact_value", "pass" if ok else "fail",
                "" if ok else f"value is {value!r}; the sources give {found.pop()!r}", fact=fid)

    if protocol_md is not None:
        notes = notes_section(protocol_md)
        for fid in summary["not_stated"] + summary["conflicts"] + summary["author_supplied"]:
            named = f"`{fid}`" in notes
            add("listed_in_notes", "pass" if named else "fail",
                "" if named else f"`{fid}` is not named in ## Notes", fact=fid)

    return results, summary


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("provenance", type=Path)
    p.add_argument("--text", type=Path, required=True)
    p.add_argument("--code", type=Path)
    p.add_argument("--protocol", type=Path)
    args = p.parse_args(argv)
    try:
        doc = load_provenance(args.provenance)
        if not args.text.is_file():
            raise ContractError(f"{args.text}: no such file")
        if args.protocol is not None and not args.protocol.is_file():
            raise ContractError(f"{args.protocol}: no such file")
        fulltext = read_fulltext(args.text)
        digest = hashlib.sha256(args.text.read_bytes()).hexdigest()
        results, summary = check(doc, fulltext, digest, args.code, args.protocol)
    except (ContractError, UnicodeDecodeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    failed = any(r["result"] == "fail" for r in results)
    report = {"checker": {"name": CHECKER_NAME, "version": CHECKER_VERSION},
              "result": "fail" if failed else "pass",
              "summary": {"facts": len(doc["facts"]), **summary},
              "checks": results}
    yaml.safe_dump(report, sys.stdout, sort_keys=False, allow_unicode=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
