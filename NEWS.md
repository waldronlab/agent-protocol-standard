# agent-protocol-standard (development version)

## SIGNIFICANT USER-VISIBLE CHANGES

* `protocol-runner` 2.2.1: the list of index fields it relies on now includes
  `authors`, `category` and `tags`, which its later steps already used. The test
  suite fails if that list names a field the standard does not define, omits a
  required one, or misses one a later step uses (#16).

* `protocol-runner` 2.3.0 shows each protocol's review status, from `reviews` in
  the index, in match listings and in the Method Provenance block (#10). Only
  reviews of the version about to run count. It warns when that version is
  unreviewed or has a `changes-requested` or `deprecated` review, for every
  protocol in the chain, and uses review status to break ranking ties.

* Tests can score outputs that vary between correct runs (ADR 0022, #78,
  #86). `check_test_result.py` 0.6.0:

  * `evaluation.compare` names a comparator per output key:
    `absolute_tolerance` or `relative_tolerance` on a value or a table column,
    `jaccard` on a list, and `spearman` or `adjusted_rand_index` on a table
    column. A comparator on a table scores one `column`, joins rows on the
    first column, and requires `min_matched`, the share of scored expected ids
    the result must match.
  * Every comparator states its bound's `basis` and `scope` (`seed` or
    `implementation`) and names a `known_wrong` result. The validator scores
    it, rejects the test if it passes and otherwise prints its score beside
    the bound; for a remote expected file, `--shape` scores it.
  * `run.yaml` lists each comparator's value, scope, and matched and dropped
    counts under `compare` in the test's entry.
  * Existing tests are unchanged.
  * The `validate-protocol` skill 0.1.3 lists the validator's comparator
    messages.

* Comparator gaps found in the review of #88 (#93):

  * A tolerance's `known_wrong` must have at least one failing number that a
    wider tolerance would accept. NaN, infinity and, for a relative tolerance,
    an expected 0 fail at any tolerance, so a bound too wide to reject anything
    passed. Such numbers may still appear beside one that qualifies (#96).
  * A known-wrong result just past its tolerance is no longer refused when its
    recorded float rounds onto the bound.
  * `--shape` downloads a remote expected table to a temporary directory to
    score its known-wrong result, so it no longer leaves the table in the
    results directory before execution.
  * `mode: exact` with `accepted_outcomes: []` is accepted again.
  * An integer with too many digits to print in `result.yaml`, `executor.yaml`
    or `test.yaml` is reported as a parse failure instead of crashing with a
    `ValueError`.

* `evaluation.mode` is optional (ADR 0023). A test with top-level
  `expected_outputs` is exact, one with `accepted_outcomes` is diagnostic, and
  a given `mode` must agree. `evaluation` may be left out. The standard and the
  template no longer show `mode`.

* Small fixes from the 12-21 audit (#91):

  * The validator rejects a ragged expected table and a symlink under
    `tests/`, which the checker refused only later. Dates must be exactly
    `YYYY-MM-DD`; Python 3.11+ also accepted `20260115` and `2026-W03-1`.
  * `--shape` refuses a symlink in `tests/` before creating any directory,
    and refuses inputs whose bundle file names differ only in case.
  * `generate_protocols_yaml.py` runs on Python 3.10 again.
  * The standard's example protocol has `## Materials` and `## Steps`; the
    template's test uses the protocol's own input name, `counts`.
  * The site counts a `verified-with-benchmark` review as approval and shows
    a missing `type` as `atomic`.
  * Skills: `test-protocol` 0.5.1, `validate-protocol` 0.1.2,
    `create-protocol` 0.1.2 and `update-protocol` 0.1.1 correct their text.
    ADRs that were amended now say so at the top.

* Every test of a protocol shows the executor the same result shape (ADR 0021,
  #63). Before, a diagnostic test's shape named its only accepted outcome, such
  as `refused_for_missing_values`, so a pass showed only that the label was
  copied. `check_test_result.py` 0.5.0 and the `test-protocol` skill 0.5.0:

  * Every `result.yaml` reports `outcome: completed | refused` and an
    `observation`. In `test.yaml`, an accepted outcome's protocol-specific name
    moves to `label`, which only the checker reads, and `outcome` becomes its
    kind. Optional `expected_reason` is a phrase the observation must contain.
    When several outcomes share a kind, any match passes and `run.yaml` records
    the label that matched.
  * `tests/outputs.yaml` declares each output key and its type once per
    protocol, with each table's header rule: a fixed list, `{input: <key>}`, or
    `withheld`. It is required. The validator checks every test against it.
    `header:` on an expected file slot is gone.
  * The shape no longer shows a test's name, description, mode, tolerance,
    accepted outcomes or `expected_absent`.
  * `--shape --bundle` names tests `test_01`, `test_02`, ... in random order and
    names input files after their input key. `source.yaml` maps IDs to names,
    and `run.yaml` keeps both.
  * The checker reads only the new format. Diagnostic passes from checker 0.3.0
    and 0.4.0 are not evidence for #5 or a `verified-with-benchmark` review.
  * `create-protocol` and `validate-protocol` 0.1.1 cover `outputs.yaml` and the
    new validator messages.

* `protocol-runner` 2.2.0 tightens when and how citations are given, after
  test runs in which they were skipped, late, or reformatted:

  * Its `description` now matches ordinary analysis requests, such as
    filtering rare taxa, so the skill is used even when the user does not
    mention protocols. Before, only requests naming protocols triggered it,
    and Methods text was drafted with no citation at all.
  * The Method Provenance block must be emitted before the first tool call
    that touches the user's data, and a sub-agent also writes it to
    `method_provenance.md`. Every run that used the skill gave it only
    after execution.
  * The template's headings and labels are reproduced exactly, and no
    bibliographic detail is added from memory.
  * With no method origin to cite, the Level 2 heading is left out, not
    written with "None" under it.
  * The rule to reproduce the template's headings exactly no longer lists the
    Level 2 heading unconditionally, and the template marks it as conditional,
    so the two rules agree.
  * The Publication DOI line is omitted when `protocol_citation` equals either
    the Repository DOI or the Protocol DOI, as step 5.1 already said. The
    template named only the Repository DOI.
  * Where no protocol matches, or the registry cannot be reached, the agent
    says so and carries on without a protocol: no Provenance block, and no
    DOI given from memory. An unreachable registry no longer stops an
    ordinary analysis request.
  * The Draft Methods Section cites only DOIs and PMIDs from the frontmatter
    of a protocol in the chain (#62). The software example citing MetaPhlAn by
    a DOI no frontmatter carries is replaced.
  * The skill's version is stated in its body as well as its frontmatter,
    because agent software can strip frontmatter on load, leaving the Skill
    Execution Record without a version.

* The executor of a protocol's tests is isolated from the checker (ADR 0019,
  #59). `check_test_result.py` 0.3.0 and the `test-protocol` skill 0.3.0:

  * `--shape --bundle <directory>` copies `protocol.md`, the protocols it uses,
    each test's inputs, and the shape into a bundle, and nothing else. The
    executor works from the bundle and writes into `<bundle>/results/`.
  * `test-protocol` runs the executor as a fresh agent given only the bundle by
    default, and checks its results itself; a single-session mode remains for
    agent software that cannot start one. `executor.isolation` records which.
  * A run is checked once. The checker refuses a results directory that
    already holds `run.yaml`, where it used to overwrite it.
  * `run.yaml` records `shaped` and `checked`, the checker's own times, and the
    checker refuses executor timestamps that do not fit between them.

  `run_record` stays at 1: keys are added, none changes meaning.

* The run record says more about what decided a run's outcome (ADR 0020, #61).
  `check_test_result.py` 0.4.0 and the `test-protocol` skill 0.4.0:

  * `run.yaml` records `results_digest`, a sha256 over the results the checker
    compared, so a copy kept elsewhere can be shown to be the one checked.
  * `abandoned: <reason>` in `executor.yaml` marks a run stopped before the
    executor finished. Such a run is still checked, and the skill requires that
    every run started with `--shape` is.
  * Exit status 3 means no test failed but at least one was not run, including
    when nothing was compared. Such runs used to exit 0, or 2 when nothing was
    compared. Exit 2 now means only a contract error, with no record.
  * `harness_config`, `model_digest`, `quantization` and `isolation_method` are
    recommended additional keys under `executor`.
  * The skill reports the executor's reply but treats the checker's report as
    the evidence.

  `run_record` stays at 1.

* New `scripts/check_citations.py` checks the citations an agent gave when it
  ran a protocol, against the protocol's frontmatter. It reads the Method
  Provenance block in the format `protocol-runner` defines and reports, check
  by check:

  * whether the block and its Level 1 and Level 2 headings are present;
  * whether Level 1 names the right protocol, version, and DOIs, and leaves
    out the Publication DOI for a first definition;
  * whether Level 2 lists exactly the method origin citations, including a
    composite's constituents, with no Level 1 citation moved into it;
  * any DOI or PMID the protocol does not carry, in the block or elsewhere in
    the output.

  It exits 0 on pass, 1 on fail and 2 when it cannot run, as
  `check_test_result.py` does, and 3 when nothing failed but the output has no
  Draft Methods Section, so a caller can tell that apart without parsing the
  report (`--require-methods` makes it a failure instead). It does not check when the block was written,
  which only the transcript shows; resolving each cited DOI and PMID is
  opt-in, with `--resolve`.

## NEW FEATURES

* `draft-protocol-from-source` 0.1.0 drafts a protocol from a paper's full
  text and, optionally, its analysis code (#77). Each fact in the draft has a
  source in `provenance.yaml` beside `protocol.md`: a verbatim quote, a
  `path:lines` at a commit, or none (not stated). `scripts/check_provenance.py`
  0.1.0 confirms each quote occurs in the text and each line exists at the
  commit, and requires every fact that is not stated, disputed between paper
  and code, or supplied by the author to be named in `## Notes`.

# agent-protocol-standard 0.4.1 (2026-10-23)

## SIGNIFICANT USER-VISIBLE CHANGES

* `spec_version` in the generated index becomes `0.2.0`. The format changed in
  ADRs 0012, 0014, 0016, and 0017 while the index kept announcing `0.1.0`; the
  format axis moves separately from the tooling (ADR 0009), and this is the
  first time it has moved since.

# agent-protocol-standard 0.4.0 (2026-10-23)

Tooling release. The format changed as well (ADRs 0012, 0014, 0016, 0017);
`spec_version` in the generated index remains `0.1.0`.

## SIGNIFICANT USER-VISIBLE CHANGES

* Two citation questions, asked separately (ADR 0014). `protocol_citation`,
  who published these instructions, is required. `method_citation` is renamed
  `method_origin_citation`, who invented the method, and is optional: a protocol
  that originates no method omits it rather than guessing. The validator rejects
  the old name and names the replacement.

* A protocol must carry `## Materials`, `## Steps` with at least one `### Step`
  heading, and a `protocol_citation` that is a DOI or PubMed ID rather than the
  template placeholder (ADR 0012).

* `stable` is an assertion by the authors, not something the validator infers
  from reviews (ADR 0013). `status` must be one of `draft`, `stable`,
  `deprecated`, `superseded`.

* Conditions on inputs live in `## Materials` and nowhere else (ADR 0017).
  A *must* condition that fails stops the executor before Step 1; a *should*
  condition that fails warns and proceeds, and the warning is recorded with the
  run. The `protocol-runner` skill (2.1.0) and `test-protocol` skill (0.2.0)
  apply this.

* The validator is Python and Pydantic (ADR 0015), replacing the R script.
  Run it as `python3 scripts/validate_protocol.py <protocols dir>`; the actions
  are unchanged for consumers. `DEVELOPMENT.md` describes how to change the
  schema.

* The template's workflows reference the actions at `@main` rather than `@v0`
  (#42), so a content repository always validates against the current standard.
  The moving tag `@v0` still exists and is retargeted on every qualifying
  release by `retarget-major-tag.yml` (#30), for anyone who has a reason to
  hold it.

* Index generation in a content repository authenticates as a GitHub App (#41),
  so it can push to a protected default branch.

* `protocols_used.version` on a dependency in the same repository must equal
  that dependency's current `version` (#48). A pin that drifted used to pass CI
  and fail in the runner at resolution time.

* `protocol-runner` 2.1.0 reads `protocol_citation` and `method_origin_citation`
  under their ADR 0014 meanings, emits a composite's own method citation when it
  carries one, and checks `## Materials` conditions before Step 1.

* The validator checks that `name` is kebab-case and matches its directory,
  that every ORCID has the right form, and that an atomic protocol declares no
  `protocols_used` while a composite declares at least one (#31).

* ADR 0018 is accepted: a composite resolves same-repository dependencies from
  the snapshot it came from and cross-repository dependencies from a `source`
  it carries, and the index is used for discovery only. The implementation is
  not in this release; it is tracked in #53, #54, #55, and #56.

## NEW FEATURES

* Protocol tests (ADR 0016). A protocol may carry `tests/<name>/test.yaml`
  with inputs and expected outputs, in `exact` or `diagnostic` mode. The
  validator checks the schema; `scripts/check_test_result.py` prints the result
  shape with values withheld, compares an executor's results, and writes a run
  record; the `test-protocol` skill is the executor side.

* `validate-protocol` skill (#37). Runs the validator, fixes every error that
  has exactly one correct answer, and states the judgement calls without
  guessing at them. It never invents a citation, author, date, status, or
  review, and never edits Materials, Steps, or Changes text.

* `create-protocol` skill (#35). Copies the template, fills the frontmatter from
  the current schema, asks the two citation questions separately, walks every
  optional item, and validates before reporting.

* `update-protocol` skill (#36). Bumps `version` and `date`, inserts the History
  entry, and updates the pin in every same-repository composite, checking
  everything before editing anything.

* Every optional item in the template is marked `Optional, delete if
  unneeded.`, so deleting the unused ones is a search rather than a judgement.

## BUG FIXES

* Malformed frontmatter no longer aborts the whole validation run. A `name` or
  `type` that is null or a list is reported for that protocol and the run
  continues (#32).

* `@v0` had drifted 22 commits behind `main`, so content repositories were
  validating with the R tooling after the Python rewrite had merged, and CI was
  green throughout. Tracking `@main` removes that failure mode (#42).

# agent-protocol-standard 0.3.1 (2026-09-12)

* `README.md` and the shipped template reference `@v0`, so a new consuming
  repository starts on the pre-1.0 moving tag.

* The "pin a fixed version" example names the current release rather than the
  oldest.

* Corrects the `protocol-runner` version example, which a blanket rename had
  rewritten to a tooling release.

* Adds ADR 0011, recording why the tooling is versioned `v0.x`.

# agent-protocol-standard 0.3.0 (2026-09-12)

* A composite may carry a `method_citation` (ADR 0010, amending ADR 0009). A
  sequence of methods can itself be published as a method; the validator checks
  only that the field is a single string, as for an atomic protocol.

* The runner's provenance block emits a composite's own `method_citation` when
  present.

* Removes the unused `protocol_type` inference from the validator.

# agent-protocol-standard 0.2.0 (2026-09-12)

* Renames the four provenance fields so each name says what it identifies
  (ADR 0009): `citation` to `method_citation`, `publication_doi` to
  `protocol_citation`, `protocol_doi` to `artifact_doi`, `repository_doi` to
  `collection_doi`. The validator rejects the old names and names the
  replacement.

* `spec_version` becomes `0.1.0`; the previous `1.0.0` claimed a stability the
  standard had not made.

# agent-protocol-standard 0.1.0 (2026-09-12)

* First tagged release of the standard, its validator, index generator, and
  the `protocol-runner` skill.
