# Protocol Standard

This document defines the standard for publishing AI agent-compatible protocols in any repository federated into this registry. Conforming to this standard ensures that your protocol can be discovered, executed, and correctly cited by the `protocol-runner` agent skill.

## File Structure

Each protocol must be housed in its own directory under `protocols/`. The directory name must exactly match the `name` field in the protocol's YAML frontmatter.

The protocol file itself must be named `protocol.md` and placed directly within its directory.

Example:
`protocols/humann4-sgb-aggregation/protocol.md`

## The `protocol.md` Format

A protocol file consists of two parts:
1. **YAML Frontmatter**: Machine-readable metadata (provenance, DOIs, dependencies).
2. **Markdown Content**: Human-readable instructions for the procedure.

## Protocol Types: Atomic vs. Composite

Protocols follow a modular two-tier design:

1. **Atomic Protocols**:
   * Implement a single, focused methodological operation.
   * **At most 1 `method_origin_citation`:** A single DOI/PMID naming the primary literature where the method was originally published — the paper that *proposed* it, not one that applied it. Omitted where the protocol originates no method; see [The two citation fields](#the-two-citation-fields).
   * Do not compose other protocols (`protocols_used: []`).
2. **Composite Protocols**:
   * Implement multi-step workflows or end-to-end pipelines by composing atomic protocols.
   * **Composition:** List all constituent atomic protocols in `protocols_used`.
   * **Provenance:** Automatically inherit and aggregate the `method_origin_citation` of every constituent atomic protocol upon execution. Most composites add no `method_origin_citation` of their own — they sequence methods rather than proposing one, and a paper describing the pipeline belongs in `protocol_citation`. Where the composition is *itself* a published method, `method_origin_citation` names the paper that proposed it.

### The two citation fields

Each answers one question. Answer them separately; do not define them against each other.

| Field | The question it answers | Example |
|---|---|---|
| `protocol_citation` *(required)* | **Who published these instructions?** | Pasolli et al. 2016, for a protocol written from that paper's procedure |
| `method_origin_citation` *(optional)* | **Who invented the method?** | Breiman 2001, for random forests |

**Where no publication describes the procedure, `protocol_citation` names this protocol's own DOI.**
This is the exception, and it should be rare: a protocol usually encodes a procedure someone has
published, and that paper is the answer. Reach for self-citation only after looking for the paper and
concluding there is none. When it does apply, it is a claim rather than a gap:

Compare against whichever DOI the protocol actually has — the protocol's own DOI — `artifact_doi` where it has one, otherwise `collection_doi`:

*   `protocol_citation` matches neither of this protocol's own DOIs — an external publication describes
    this procedure.
*   `protocol_citation` equals this protocol's own DOI — **a first definition, published here.**

An absent field could mean either of those, or that nobody filled it in. Requiring the field forces the
distinction to be stated, and CI can check the answer is a resolvable identifier.

**A collection with no DOI cannot yet host a first definition.** There is nothing for such a protocol to
cite: the procedure is unpublished and so is the collection. Deposit the collection — Zenodo mints a DOI
from a GitHub release — and write that DOI into `collection_doi`. Until then, only protocols transcribed
from an existing publication can conform. This is a deliberate consequence: a repository claiming to hold
citable protocols should be citable itself.

Use the **concept** DOI rather than a version DOI. A version DOI names the exact bytes, which sounds
more precise, but it cannot be written into a protocol before the release that mints it exists. Name,
version, and concept DOI together identify the exact protocol without that circularity.

**One method can be the basis of several protocols.** Random forest classification has a single origin,
but a published microbiome parameterization and a different published parameterization are genuinely
different procedures producing different results from the same inputs. Each is its own protocol. They
share a `method_origin_citation` and are distinguished by their `protocol_citation`.

**Not every protocol originates a method, and it is wrong to invent one.** A protocol documenting how to
build a tool's reference database performs no method that anybody proposed. Omit
`method_origin_citation` there; a field filled in to satisfy a validator is worse than an absent one.

Both fields must be a DOI (`10.1000/xyz`) or a PubMed ID (`PMID:12345678`) — something a reader or an
agent can resolve. Free text naming a paper is not enough, and neither is the placeholder the starter
protocol in `template/` ships: a new repository's validation stays red until a real citation replaces
it, because that is the one thing the template cannot supply.

### YAML Frontmatter Schema

All fields must use `snake_case`.

**Required Fields:**
*   `name`: (String) A unique, kebab-case identifier for the protocol.
*   `description`: (String) A brief, one-sentence summary of the protocol's purpose.
*   `version`: (String) Semantic versioning (e.g., "1.0.0").
*   `authors`: (Array of Objects) At least one author must be specified.
    *   `name`: (String) Author's name.
    *   `orcid`: (String, Optional) Author's ORCID. Recommended rather than required, but validated
        when present: a malformed ORCID is a claim about a named person that resolves to nobody.
*   `date`: (Date: YYYY-MM-DD) Creation or last modification date.
*   `protocol_citation`: (String) DOI or PMID answering **who published these instructions**. Where a
    publication describes this procedure as written here — parameters included — name it. Where none
    does, name this protocol's own DOI: `artifact_doi` if it has one, otherwise `collection_doi`.
*   `status`: (String: `draft` | `stable` | `deprecated` | `superseded`) The protocol's own lifecycle.
    *   `draft`: still being worked out; expect it to change.
    *   `stable`: there is reasonable confidence in the protocol and no further changes are immediately
        planned. It is an assertion by the authors about the protocol's readiness, not a count of reviews
        — the `reviews:` feed records what others think of it, separately.
    *   `deprecated`: should not be used. The runner refuses to execute a deprecated protocol.
    *   `superseded`: replaced by another protocol, which the `## Notes` section should name.

**Optional Fields:**
*   `type`: (String: `atomic` | `composite`) Protocol architectural type (defaults to `atomic` if `protocols_used` is empty).
*   `license`: (String) License identifier (e.g., "CC-BY-4.0").
*   `method_origin_citation`: (String) DOI or PMID answering **who invented the method** — the primary literature where it was *first proposed*, not a paper that applies an already-established method. Omit it entirely where the protocol originates no method: documenting how to operate a tool is not a method someone proposed. A composite may carry one where the composition was itself published as a method.
*   `artifact_doi`: (String) DOI identifying **this document** as a citable artifact (e.g., from protocols.io).
*   `collection_doi`: (String) DOI identifying the **repository or collection** housing this protocol (e.g., a Zenodo record).
*   `upstream_repositories`: (Array of Strings) URLs to source code repositories containing upstream tools or pipeline implementations.
*   `database_urls`: (Array of Strings) URLs for pre-computed, reference, or previous versions of database artifacts.
*   `protocols_used`: (Array of Objects) Sequential execution dependencies / constituent protocols (for composite workflows).
    *   `name`: (String) Name of the dependency protocol.
    *   `repository`: (String) The repository hosting the dependency.
    *   `version`: (String) Exact version required. When the dependency lives in the same repository, the validator rejects a pin that does not equal the dependency's current `version`.
*   `key_packages`: (Array of Strings) Primary R/Bioconductor, Python, or software packages used.
*   `category`: (String) High-level domain category.
*   `tags`: (Array of Strings) Searchable keywords.
*   `reviews`: (Array of Objects) Human expert reviews of this protocol, newest first. Machine-readable
    counterpart of the review blocks in the `## History & Reviews` section; every entry must have a
    matching markdown block and vice versa. Omit the field entirely if the protocol has not been
    reviewed.
    *   `name`: (String) Reviewer's name.
    *   `orcid`: (String, Optional) Reviewer's ORCID. Optional in exactly the same way as it is for
        `authors`; when present it must match `^[0-9]{4}-[0-9]{4}-[0-9]{4}-[0-9]{3}[0-9X]$`.
    *   `date`: (Date: YYYY-MM-DD) The date the review was given.
    *   `protocol_version`: (String) The protocol version that was reviewed. This is frequently
        *older* than the current `version:` — a reviewer approves a specific release, and the
        protocol may have moved on since. It must correspond to a version documented in
        `## History & Reviews`.
    *   `status`: (String) One of the review statuses defined below.

#### Review Statuses

The `status` of a review is a controlled vocabulary, so that agents across the federation can
interpret reviews from repositories they have never seen before:

*   `approved`: A domain expert has read and vetted the protocol for scientific soundness.
*   `verified-with-benchmark`: A domain expert has actively executed the protocol and verified the
    outputs against a benchmark or expected result.
*   `changes-requested`: A domain expert has reviewed the protocol and found it broadly sound, but
    has requested revisions before it can be considered approved.
*   `deprecated`: A domain expert has reviewed the protocol and found it scientifically invalid,
    obsolete, or superseded.

Note that this vocabulary is **distinct from the protocol-level `status:` field**, which describes
the protocol's own lifecycle (`draft` | `stable` | `deprecated` | `superseded`) rather than any
individual's assessment of it.

There is deliberately no "unreviewed" status. Every status is a claim made by a named reviewer, so a
version that nobody has reviewed simply has no entry. A machine reader determines that the current
release is unreviewed when no `reviews:` entry carries a `protocol_version` equal to `version:`.


### Markdown Content Structure

The markdown body must contain a `## Materials` section and a `## Steps` section with at least one
`### Step` heading, and `## History & Reviews` must be the last section. A document with metadata but no
materials and no steps is not a protocol, however complete its frontmatter is, and CI rejects it.

`## Materials` lists every input the protocol consumes (data, parameters, software, reference data)
and every condition an input must or should satisfy. Steps consume materials; they do not introduce
new conditions on inputs. Statements about what the protocol does or does not do belong in the
overview or `## Notes`, not in Materials.

A condition on a material is written with **must** or **should**, in the sense of RFC 2119, and an
executor checks every condition before Step 1:

*   A condition written with **must** is a requirement. An executor that finds it violated stops,
    reports which condition failed, and produces none of the protocol's outputs.
*   A condition written with **should** is an advisory. The executor proceeds, warns the user naming
    the condition and its consequence, and records the warning with the execution.

This applies to conditions written in a protocol's Materials section. The standard's own prose uses
these words in their ordinary sense. A check that can only be made during computation, such as a
sample whose total is zero, belongs in the step where it arises.

The remaining structure is a recommendation rather than a requirement, and follows it for compatibility
with future export tools such as protocols.io integration:

```markdown
# [Title of Protocol]

Brief overview (1-2 sentences).

## Materials

- **Input data:**
  - `input table` — what it is, and its conditions: columns must be ..., values should be ...;
    if they are not, warn that ...
- **Parameters:**
  - `theta` — what it controls, its default, and the values it must take.
- **Software & Repositories:**
  - `ToolName` ([Repository URL]) — Description/version.
- **Databases & Reference Data:**
  - `DatabaseName` ([Database URL]) — Baseline reference or previous build URL.

## Steps

### Step 1: [Action]
Explanation and code...

### Step 2: [Action]
Explanation and code...

## Notes

Additional context, caveats, computational/HPC requirements, or troubleshooting tips.

## History & Reviews
<!-- Newest versions at the top -->

### Version 1.0.0 (2026-08-08)

#### Changes
- Initial protocol creation.

#### Reviews
*No reviews yet.*
```

### History & Reviews

Every protocol must end with a `## History & Reviews` section. It is a NEWS.md-like feed serving two
purposes: recording what changed in each release, and recording which human experts vetted which
release. Keeping it inside `protocol.md` means a protocol remains a single self-contained, portable
file.

The section must be the **last** `##` section of the file, and its version entries are ordered
**reverse-chronologically, newest at the top**. Include the template comment beneath the heading so
that human authors and AI agents prepend rather than append:

```markdown
## History & Reviews
<!-- Newest versions at the top -->

### Version 1.1.0 (2026-08-18)

#### Changes
- Updated `MMseqs2` clustering parameter from `--min-seq-id 0.8` to `--min-seq-id 0.9` for UniRef90 consistency.
- Added HPC memory requirements to the Notes section.

#### Reviews
*No reviews yet.*

### Version 1.0.0 (2026-08-08)

#### Changes
- Initial protocol creation.

#### Reviews

**Review by Jane Doe ([0000-0002-1825-0097](https://orcid.org/0000-0002-1825-0097))**
- **Date:** 2026-08-10
- **Status:** `verified-with-benchmark`
- **Notes:** I ran this protocol against the new MetaPhlAn 4.2 SGB release using the mock community
  dataset. The memory footprint on our SLURM cluster peaked at 120GB, which is within expected bounds.

**Review by John Roe**
- **Date:** 2026-08-08
- **Status:** `changes-requested`
- **Notes:** The method is sound, but Step 2 needs explicit parameter values before I can recommend it.
```

Rules:

*   Every level-3 heading in the section is a **version heading**, of the form
    `### Version X.Y.Z (YYYY-MM-DD)`. The date is the **version's release date** — the value of
    frontmatter `date:` when that version was published — *not* the date the entry was written.
*   The **topmost version entry must match the frontmatter `version:` and `date:` fields**, since it
    describes the current release. Bumping `version:` therefore always means adding a new entry.
*   Each version entry has a `#### Changes` subsection listing what changed as **at least one bullet
    point**, and a `#### Reviews` subsection.
*   **Review blocks** are headed `**Review by <Name>**`, optionally followed by a linked ORCID:
    `**Review by Jane Doe ([0000-0002-1825-0097](https://orcid.org/0000-0002-1825-0097))**`. Each
    requires a `- **Date:**` line, a `- **Status:**` line (backticked, from the vocabulary above),
    and a `- **Notes:**` line. Notes are free text and peer-review-style detail is encouraged.
*   Every review block must have a corresponding entry in the frontmatter `reviews:` array whose
    `protocol_version` is the version it appears under, and every frontmatter entry must have a
    corresponding block. Where the two representations record the same fact — the date, the status,
    and the ORCID when the markdown gives one — they must agree, so that a machine reader and a human
    reader of the same protocol never draw different conclusions.

A brand-new protocol, or a release nobody has reviewed yet, still carries the section — only the
`#### Reviews` body is a placeholder, and the `reviews:` frontmatter field is omitted entirely:

```markdown
## History & Reviews
<!-- Newest versions at the top -->

### Version 1.0.0 (2026-08-08)

#### Changes
- Initial protocol creation.

#### Reviews
*No reviews yet.*
```

These rules are enforced by `scripts/validate_protocol.py`, which runs on every pull request.

## Tests

A protocol may carry tests: known inputs with the outputs a correct execution produces. Tests are
optional. When present they live beside the protocol, one directory per test, with the protocol's
output schema beside them:

```text
protocols/<name>/
├── protocol.md
└── tests/
    ├── outputs.yaml         # every output key and its type, once for all tests
    └── <test-name>/
        ├── test.yaml
        ├── input.csv        # local data referenced from test.yaml
        └── retained.csv     # an expected output file
```

### `test.yaml`

```yaml
name: variance_rows                 # must match the directory name
description: Unbiased variance filtering with features in rows.
inputs:                             # everything the executor is given
  data: {path: input.csv}           # a file: path, or url + sha256 (below)
  filter: variance
  theta: 0.4
  tie_breaker: feature_id_ascending
expected_outputs:                   # what a correct execution produces
  summary:
    A: 0
    B: 1.3333333333333333
    C: 1.3333333333333333
    D: 33.333333333333336
    E: 48
  removed_features: [A, B]
  retained_matrix: {path: retained.csv}   # a file, compared as a table
evaluation:                         # optional; read by the checker only
  numeric_tolerance: 1.0e-12        # optional, default 0
```

*   `name`: (String) Kebab or snake case; must equal the directory name.
*   `description`: (String) One sentence.
*   `inputs`: (Mapping) Parameter values and data files. Keys are the protocol's own parameter
    names where it has them.
*   `expected_outputs`: (Mapping) Values and files a correct execution produces. Keys are the
    quantities the protocol says to record, each declared in `outputs.yaml`.
*   `evaluation`: (Mapping, optional) `numeric_tolerance` is an absolute tolerance applied to every
    numeric comparison a comparator does not cover, default `0`. `compare` names a comparator per output key (see
    [Comparators](#comparators)). `mode` is optional and derived from the test (ADR 0023): a test with
    top-level `expected_outputs` is `exact`, a test with `accepted_outcomes` is `diagnostic`, and a
    test has exactly one of the two. Where `mode` is given, it must agree.

A **file** is a mapping with exactly one of two shapes: `{path: <relative path>}`, inside the test
directory with no `..`, or `{url: <https URL>, sha256: <hex digest>}`. A file is always a direct
value of `inputs` or `expected_outputs`; a file inside a nested mapping or list is rejected. Any
other string is a literal value, so `data: input.csv` is the string `input.csv`, not a file. The remote form is for
data too large to commit; the digest is verified after download, and a mismatch stops the check with a contract error (exit 2), since the test itself is broken. Keep
local files small. A table's header rule is declared in `outputs.yaml`, not on the file slot.

### `outputs.yaml`

Every output key the protocol produces, with its type, declared once for all of its tests
(ADR 0021). Every test shows the executor this same schema, so the shape of the result never
identifies the test.

```yaml
n_samples: [number, mapping]                     # a list allows any of these types
n_detected: mapping
cutoff: [number, "null"]
removed_features: list
filtered_table: {file: csv, header: {input: data}}
result: {file: csv, header: [sample_id, shannon]}
```

*   **Types** are `number`, `string`, `boolean`, `null`, `list` and `mapping`. Quote `"null"`. A
    key may allow more than one type, because a protocol's outputs can differ in type with its
    parameters, such as a count that becomes a mapping per dataset.
*   **A table** is `{file: csv, header: <rule>}`. The header is a fixed list of column names;
    `{input: <key>}`, the header of that input table; or `withheld`, when the protocol prescribes
    the columns and naming them would give an answer away, as in a test that selects columns.
*   The keys `outcome`, `observation` and `warnings` are reserved and may not be declared.

The validator refuses a `tests/` directory without `outputs.yaml`, and checks every test against
it: each key in `expected_outputs` or `expected_absent` is declared, each expected value has a
declared type, a file is expected exactly where a table is declared, and each local expected
table's header follows its rule. A test that takes a header from an input must supply that input as
a CSV file. Keys that no test checks may still be declared.

### Evaluation modes

Every result reports one of two outcome kinds, `completed` or `refused` (ADR 0021). The accepted
outcomes and their evidence stay in `test.yaml`, which only the checker reads. A test's mode is
the block it has, so the examples here leave `mode` out.

**`exact`**: the input meets the protocol's conditions. The result must report `completed`, and
every entry in `expected_outputs` must be present in the result and match. `expected_outputs`
must have at least one entry; a test that checks nothing is invalid.

**`diagnostic`**: the input fails a condition in Materials, and the test checks what the
executor does about it. `evaluation.accepted_outcomes` lists the outcomes that count as correct.
Each has a `label`, the protocol's name for it, recorded in the run record and never shown to the
executor, and an `outcome`, the kind the executor must report. The top-level `expected_outputs` is
omitted; each outcome carries its own evidence instead, at least one of:

*   `expected_outputs`, compared as in `exact` mode;
*   `expected_absent`, keys that must not appear in the result. This is how a refusal is checked:
    an executor that refused did not produce the protocol's outputs. A `refused` outcome carries
    `expected_absent` and no `expected_outputs`.

An outcome with neither, or with both empty, is invalid, because the kind alone is the executor's
word. An outcome may add `expected_warning`, a phrase that must appear, case-insensitively, in
one of the executor's `warnings`. This is how a **should** condition in Materials is checked: the
executor proceeded, produced the outputs, and said what was wrong with the input. It may add
`expected_reason`, a phrase that must appear, case-insensitively, in `observation`. This checks
that a refusal was for the right reason, without telling the executor the reason. A warning and a
reason are also the executor's word, so they accompany evidence rather than replacing it. Labels
are unique within a test. When several accepted outcomes share the reported kind, the test passes
if any of them matches, and the run record names the one that did. A correction, such as
transposing a table given in the wrong orientation, is a `completed` outcome told apart by its
evidence. The keys `outcome`, `observation`, and `warnings` are reserved for the executor's report
and may appear in neither `expected_outputs` nor `expected_absent`; the validator rejects a test
that uses them.

```yaml
evaluation:
  accepted_outcomes:
    - label: orientation_corrected
      outcome: completed
      expected_outputs:
        removed_features: [A, B]
        retained_features: [C, D, E]
      expected_warning: orientation
    - label: refused_for_orientation
      outcome: refused
      expected_absent: [removed_features, retained_features, retained_matrix]
      expected_reason: orientation
```

### Comparators

The rules above compare a result to one expected output. Where correct executions differ, through
a random seed, an approximate algorithm or another implementation, a key can instead be scored by
a comparator, which passes it when the result agrees with the expected output within a bound
(ADR 0022). Only the checker reads comparators. A test without `compare` is unaffected.

```yaml
evaluation:
  compare:
    cells:                                   # an output key the test expects
      metric: adjusted_rand_index
      column: cluster                        # for a table: the one column scored
      min: 0.962                             # lowest passing value
      min_matched: 0.9871                    # for a column: share of scored ids that must match
      scope: implementation                  # seed | implementation
      basis: "Lowest of 40 runs (four toolkits, seeds 1 to 10), less the spread between toolkits."
      known_wrong: {path: cells_labels_reassigned.csv}
    top_features:
      metric: jaccard
      min: 0.8
      scope: seed
      basis: "Lowest of 20 seeds of the reference implementation."
      known_wrong: [A, B, X, Y, Z]
```

| `metric` | Scores | Bound | Value recorded |
|---|---|---|---|
| `absolute_tolerance` | a number, list or mapping, or a table column | `tolerance` | largest absolute deviation |
| `relative_tolerance` | the same | `tolerance` | largest deviation relative to the expected value |
| `jaccard` | a list | `min` | intersection over union, the lists taken as sets |
| `spearman` | a table column | `min` | Pearson correlation of ranks, tied values given their mean rank |
| `adjusted_rand_index` | a table column | `min` | Hubert and Arabie's adjusted Rand index |

A tolerance comparator compares a value as the default rules do, with its own tolerance in place
of `numeric_tolerance`. A relative deviation from an expected `0` is `0` for a result of `0` and
infinite otherwise. `jaccard` compares strings, booleans and nulls by value and numbers by exact
value. The adjusted Rand index compares labels as strings, so a cluster `4` is not `4.0`.

**A comparator on a table** names the one column it scores and joins the result to the expected
table on the first column, the row identifier. The other columns are not compared, though the
result's header must still equal the expected one; an expected file keeps the declared header and
may leave the columns it does not score empty. Row order and row count do not matter. An expected
id whose value is empty is not scored. A scored id is **matched** when the result has a row for it
with a value in the column, and **dropped** otherwise, whether the row is missing or the value is
empty. Result ids that are not expected are ignored. The share matched, `matched / (matched +
dropped)`, must reach `min_matched`, which stops an executor from passing by leaving out the hard
cases. The metric is computed over the matched ids. A result id that appears twice, or a non-empty
value that is not a number in a `spearman` or tolerance column, fails the key.

**Every bound states its basis and scope.** `basis` says how the bound was set, such as from which
runs, and has no length limit. `scope` is `seed` when the bound covers the reference
implementation's randomness, and `implementation` when it covers independent implementations.
A bound may have no width, as `min: 1` where every reference run agreed.

**Every bound must reject something.** `known_wrong` is the nearest wrong result the author can
construct: a value, or for a table, a CSV file in the test's directory with the expected file's
header. Like expected outputs, it is never bundled. The validator scores it against each expected
output of the key and rejects the test if it passes, or if it fails for any reason but the bound:
a known-wrong table must reach `min_matched` and fall outside the bound. For a tolerance, at least
one number must fail that a wider tolerance would accept: the result and the expected value are
both finite and, for `relative_tolerance`, the expected value is not `0`. Any other failing number
fails at every tolerance, so it shows nothing about this one. For a valid test it prints each
known-wrong result's score beside the bound, so the author sees how near the two are. Where the
expected file is remote, the validator does not download it and says so;
`check_test_result.py --shape` scores the known-wrong result and refuses to shape the run if it
passes.

The validator also rejects a comparator whose key no expected output of the test holds, a
tolerance on an expected value that holds no number, a `column` the header does not have or that
is the row identifier, an expected column with a repeated
id, and an expected column on which the metric is undefined: fewer than two scored values for
`spearman` or `adjusted_rand_index`, all values equal for `spearman`, or one label or a label per
id for `adjusted_rand_index`. A result on which the metric is undefined fails the key.

### The result contract

An executor, human or agent, is given each test's `inputs`, the **result shape**, and, unless the
run is deliberately unguided (`invocation.kind: unguided` in the run record), `protocol.md`. The
result shape is the same for every test of a protocol (ADR 0021): `outcome: completed | refused`,
`observation`, `warnings`, and the output keys and types from `outputs.yaml`. A test's name,
description, mode, `numeric_tolerance`, accepted outcomes and expected values are never shown, so
only the inputs differ between tests. The executor writes numbers at full precision.
`scripts/check_test_result.py --shape <tests directory> <results directory>` prints the shape and
each test's inputs, for every test or for one with `--test <name>`. A remote input is downloaded
then, verified against its digest, and handed to the executor as a local path, so nothing runs on
unverified bytes. The command also writes `source.yaml` into the results directory: the commit the checkout is at, whether the protocol directory has uncommitted
changes, and a digest of `protocol.md` and the tests directory. That is the snapshot the run is
attributed to. It is taken before execution because the checkout can move afterwards.

With `--bundle <bundle directory>`, `--shape` also copies everything the executor may see into a
**bundle** (ADR 0019): `protocol.md`, the `protocol.md` of every protocol it uses, transitively, the
files each test's inputs name, and the shape as `shape.yaml`, with input paths relative to each
test's directory in the bundle. Nothing else is copied: no `test.yaml`, no `outputs.yaml` beyond
what the shape shows, no expected file, and no dependency's tests. In the bundle each test has an
opaque ID, `test_01`, `test_02` and so on, assigned in random order, and each input file is named
after its input key with the original extension, such as `data.csv`, so neither the author's test
names nor file names reach the executor. `source.yaml` maps the IDs to the test names; the
executor never sees it. A dependency is copied from the checkout, found at
`<protocols directory>/<name>/protocol.md` with the pinned version; one that is not there cannot be
bundled until cross-repository resolution is defined (issue #55). The bundle must be new, outside
the checkout, and neither inside the results directory nor containing it, since `--shape` caches
remote expected files in the results directory.

The executor performs the protocol in any language and writes its results, one subdirectory per
test named after the test's ID, each holding `result.yaml` and any output files. With a bundle they
go in `<bundle>/results/<ID>/`, and the executor needs nothing outside the bundle. Without one
they go in the **results directory**, the ID is the test's name, and inputs are read from the
test directories beside `test.yaml`. A run without a bundle is therefore not blind; a run offered
as evidence uses a bundle. The results directory must be empty when `--shape` writes
`source.yaml` into it, so a run can never be checked against a previous run's files, and it must
lie outside the protocol directory, whose digest it would otherwise change. The checker refuses
both. The executor does not read `expected_outputs` itself.

*   `result.yaml` has `outcome`, `completed` or `refused`, and `observation`, one sentence saying
    what was found.
*   A completed result has the output keys the protocol produces for that input. A file slot is
    filled with `{path: <file in that test's result subdirectory>}`, and a table's header follows
    its rule in `outputs.yaml`. Inside a nested mapping, such as one keyed by feature, the entries
    are exactly those the protocol produces.
*   A refused result says why in `observation` and has none of the protocol's outputs.
*   `result.yaml` may have `warnings`, a list of strings, one per warning the executor gave because
    a **should** condition in Materials was not met. It is required when an outcome carries
    `expected_warning`.

`scripts/check_test_result.py <tests directory> <results directory>` compares every test that has a
result subdirectory, or one with `--test <name>`, and is the only thing that decides pass or fail. A
test with no result subdirectory, or one that `--shape` did not bundle, is reported as not run,
which is neither pass nor fail. A run is
checked **once**: the checker refuses a results directory that already holds `run.yaml`, because a
failure message names the expected value, and a result corrected after reading one is no longer a
blind execution. A failed run is reported as it stands; another attempt is a new run, from
`--shape` in new directories. Every run that `--shape` starts ends in a check, including one stopped
before the executor finished, which records why in `abandoned` (see the run record). Otherwise an
invoker could discard runs that look bad and check only the good ones. The checker exits 0 when
every test ran and passed, 1 when any failed, and 3 when none failed but at least one was not run,
including when nothing was compared; each writes the record. Exit 2 is a contract error, which
writes no record, so it can be corrected and the run checked. Its comparison rules:

*   Numbers match within `numeric_tolerance`, unless a comparator covers the key. Strings, booleans and nulls match exactly. Lists match
    element by element, in order. At the top level of `result.yaml`, a key missing from the result
    fails and a key present only in the result is ignored, so an executor may record more than the
    test asks. A nested mapping must have exactly the expected key set, because its membership is
    data and an extra feature is a wrong answer.
*   Files are compared as tables. The only table format is CSV: UTF-8, comma delimited, double-quote
    quoting as in RFC 4180, with a header row. A file slot compared as a table must have a name
    ending in `.csv`, in `path` or in the URL; the validator rejects anything else, and no other
    file format is defined yet.
*   Two tables match when the header rows are identical as strings, the rows are in the same order,
    and every cell matches. The first column is the row identifier and is compared as a string, as
    is the header, so `001` and `1` differ. In every other column a cell is numeric, within
    tolerance, when the expected cell parses as a number, and a string otherwise. An empty cell is a
    missing value and matches only an empty cell.

### The run record

A run is not a review and adds nothing to the protocol. The checker writes `run.yaml` at the top of
the results directory, one record covering every test it compared:

```yaml
run_record: 1                   # schema version of this record
protocol: independent-filtering-variance
version: 1.2.1
repository: waldronlab/agent-protocols
protocol_commit: 844ce92        # commit the protocol and tests were read at, from source.yaml
uncommitted: false              # true, with no commit, if the checkout was dirty
source_digest: sha256:9f2c...   # digest of protocol.md and tests/, from source.yaml
results_digest: sha256:41d7...  # digest of the results the executor left
unreadable_results: [results/t3/out.csv]  # only present when non-empty: files hashed as <unreadable>
started: 2026-10-18T14:02:11Z   # UTC timestamps, from the executor
finished: 2026-10-18T14:09:40Z
shaped: 2026-10-18T14:02:05Z    # UTC timestamps, from the checker: when --shape ran,
checked: 2026-10-18T14:09:52Z   # and when the results were compared
executor:
  agent: claude-code            # the agent or person that performed the protocol
  harness: Claude Code 2.1.0    # the agent software and version, distinct from the model
  model: claude-fable-5-1       # omitted for a human executor
  language: R                   # what the execution was written in, if known
  isolation: subagent           # subagent | container | none
  invocation:                   # how the protocol reached the agent
    kind: skill                 # skill | in-context | unguided
    skill: test-protocol 0.5.0  # name and version, for kind: skill
  prompt: |                     # verbatim text that started the run
    Run the tests for independent-filtering-variance.
checker: check_test_result.py 0.6.0
tests:
  - name: variance_rows
    id: test_02                 # the test's directory in the bundle, when there was one
    result: pass                # pass | fail | not_run (no result subdirectory)
  - name: mean_columns
    id: test_01
    result: pass
    outcome: orientation_corrected   # diagnostic mode only: the label of the outcome that matched
  - name: p1_defaults
    id: test_03
    result: pass
    compare:                    # one entry per key scored by a comparator
      - key: cells
        metric: adjusted_rand_index
        scope: implementation
        column: cluster
        value: 1.0              # the metric, or for a tolerance the largest deviation
        matched: 156            # for a column: scored ids matched and dropped
        dropped: 0
```

`compare` is present when a test has comparators and lists, per key scored, the metric's value,
which is null when it could not be computed. In a diagnostic test each entry also names the
`outcome` it was scored for: those of the outcome that matched, or of every outcome tried when none
did.

The executor writes `executor.yaml` at the top of the results directory before invoking the checker,
containing the `executor` block and the `started` and `finished` timestamps; the checker copies
them into the record and fills the rest from the test directory and its own version. A missing
`executor.yaml` is an error, not a guess. `protocol_commit` and `uncommitted` come from
`source.yaml`, written by `--shape` before execution. The checker recomputes the digest from the
current checkout and refuses to write a record if it differs, so a record never names a commit
that does not contain what was executed. A run from a dirty checkout records `uncommitted: true`
and no commit. The checker also refuses a record whose times do not fit between its own:
`started` must not be after `finished`, `finished` must not be before `shaped`, since execution
follows `--shape`, and `finished` must not be later than `checked`. A time written by hand can
still pass these rules, but `shaped` and `checked` bound the run whatever the executor wrote. Within `executor`, `agent` is required; `harness`,
`model`, `language`, `isolation`, `invocation`, and `prompt` are optional, since a human executor
has no prompt and a prompt may hold paths or data its author does not want shared. An agent
running a skill fills all of them. `invocation.kind` distinguishes a run through a skill, a run
with the protocol text supplied in context, and a run given no protocol at all; two runs that
differ only there are different experiments. `isolation` says what separated the executor from
the tests: `subagent`, a fresh agent given only the bundle; `container`, an executor that could
reach nothing but the bundle; or `none`, an executor in the same session as whoever invoked it.
Two runs that differ only there are different experiments too. `container` is defined by what the
executor could reach, not by how that was enforced: a container with only the bundle mounted, an
OS sandbox around a tool loop, or a virtual machine all qualify, and say which in
`isolation_method` (below).

`abandoned`, at the top level of `executor.yaml`, is the reason a run was stopped before the
executor finished, for example a broken harness or a time limit. When present it must be
non-empty text, and the checker copies it into the record. An abandoned run is checked like any
other, and every test it has no result for is `not_run`. It does not change the exit status, which
depends only on the results: an abandoned run with no failures exits 3, as any run with `not_run`
tests does. Whether a run was abandoned is read from the record. Without the key, a run whose harness
broke and a run whose executor wrote nothing look the same.

`results_digest` is a sha256 over the results the executor left, taken at check time and
computed as `source_digest` is: for each file, in order of its path, the path, a NUL byte, its
contents and a NUL byte. With a bundle it covers every file under `<bundle>/results/` except symlinks,
including files the executor left there beyond its results, and not `<bundle>/work/`. Without one it covers
the subdirectories of the results directory, not its top-level files, which belong to the invoker
and the checker, and not the checker's download cache. Each path is written as
`results/<path under that directory>`, so a copy of the results kept anywhere as `results/` can be
shown to be the one that was checked. Symlinks, in either case, are neither followed nor covered,
so a copy that replaces one with the file it points to does not match. A file the checker cannot read
is hashed as the text `<unreadable>` in place of its contents, so the record is still written, and
its path is listed under `unreadable_results` in the record (the key is absent when none were). A copy
of the archived tree has those files readable, so whoever recomputes the digest hashes the listed
paths as `<unreadable>` too. With
`--test` the digest still covers every test's results, not only the one compared. The executor's
reply is not evidence of what it wrote: an executor can report a result for every test while
writing none. The record and the results it digests are.

Additional keys, at the top level of `executor.yaml` or under `executor`, are permitted and
preserved, so a study that records cost, token counts, attempts, or an experimental condition
adds them without a schema change. Some settings decide whether a run can finish at all, so
recording them under `executor` is recommended, under these names, until they are defined:

*   `harness_config`, a mapping of every harness setting that changes the executor's behaviour,
    such as `context_window`, `max_output_tokens`, whether the model's reasoning is kept in its
    context, and a `system_prompt_digest`;
*   `model_digest`, for an open-weight model, since a tag such as `qwen3:4b` can move;
*   `quantization`, for an open-weight model, such as `Q4_K_M`;
*   `isolation_method`, free text saying how `isolation` was achieved, such as
    `"OS sandbox: read/write bundle only, no network"`.

The keys the checker writes itself, `run_record`, `protocol`, `version`, `repository`,
`protocol_commit`, `uncommitted`, `source_digest`, `results_digest`, `unreadable_results`, `shaped`, `checked`,
`checker`, and `tests`, are reserved: an `executor.yaml` that supplies any of them is rejected
rather than silently overridden. `run_record` is incremented when a defined key changes meaning;
adding a key does not change the meaning of the others.

Run records are archived in
[waldronlab/agent-protocol-runs](https://github.com/waldronlab/agent-protocol-runs), submitted by
pull request. Its README defines the layout of an archived run and the audit that accompanies it.
Link the archived run from the pull request or issue it is relevant to.

A reviewer who has run the tests may record a `verified-with-benchmark` review (see Review Statuses
above), citing the run record in Notes. That is a judgement by a named person, made once; it is not
made automatically and not made per run. A run with failures is reported in that pull request or
issue, with the failing comparisons. Which of the executor, its environment, the protocol, or
the test is at fault is found out, not assumed: an agent can execute a correct protocol wrongly,
and measuring how often is what the tests are for.

CI validates each `test.yaml` against this schema and against `outputs.yaml`, and checks that local
files exist, through the same `scripts/validate_protocol.py` that validates `protocol.md`. It does not fetch remote files or
execute tests. The `test-protocol` skill in this repository implements the result contract for an
agent, executing from a bundle in a fresh executor by default.

## Example Protocol

```yaml
---
name: humann4-sgb-aggregation
description: Download representative isolate genomes and MAGs for MetaPhlAn 4.2 SGBs and subsample overrepresented SGBs.
version: 1.0.0
authors:
  - name: Levi Waldron
    orcid: 0000-0003-2725-0694
reviews:
  - name: Jane Doe
    orcid: 0000-0002-1825-0097
    date: 2026-08-10
    protocol_version: 1.0.0
    status: verified-with-benchmark
date: 2026-08-08
status: draft
license: CC-BY-4.0
type: atomic

artifact_doi: ~
collection_doi: "10.5281/zenodo.0000000"
protocol_citation: "10.7554/eLife.65088"

method_origin_citation: "10.1016/j.cell.2019.01.001"

upstream_repositories:
  - "https://github.com/biobakery/metaphlan"

database_urls:
  - "http://cmprod1.cibio.unitn.it/databases/Metaphlan/mpa_vJan21_CHOCOPhlAnSGB_202103.tar"

protocols_used: []
key_packages: []
category: metagenomics
tags: [humann, metaphlan, sgb, pangenome, mash]
---

# SGB Genome Aggregation & Subsampling

Download representative isolate genomes and MAGs for MetaPhlAn 4.2 SGBs...

## Materials

- **Software & Repositories:**
  - `Mash` ([marbl/Mash](https://github.com/marbl/Mash)) — genome distance estimation.
- **Databases & Reference Data:**
  - MetaPhlAn 4.2 SGB genome catalog — reference isolate genomes and MAGs.

## Steps

### Step 1: Retrieve SGB genomes

Download every representative isolate genome and MAG for the MetaPhlAn 4.2 SGB definitions...

### Step 2: Subsample overrepresented SGBs

For an SGB with more than 100 member genomes, keep the 100 that maximize pairwise Mash distance...

## History & Reviews
<!-- Newest versions at the top -->

### Version 1.0.0 (2026-08-08)

#### Changes
- Initial protocol creation.

#### Reviews

**Review by Jane Doe ([0000-0002-1825-0097](https://orcid.org/0000-0002-1825-0097))**
- **Date:** 2026-08-10
- **Status:** `verified-with-benchmark`
- **Notes:** Executed against the MetaPhlAn 4.2 SGB release; outputs matched the expected genome counts.
```


