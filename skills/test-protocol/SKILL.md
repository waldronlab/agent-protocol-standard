---
name: test-protocol
description: Execute a protocol's tests from a bundle that holds only what the executor may see, by default in a fresh executor, then check the results once with the deterministic checker
version: 0.5.1
category: protocols
author: waldronlab
tags: [protocol, tests, benchmark, verification, provenance]
---

# test-protocol

Runs the tests a protocol carries under `protocols/<name>/tests/`, following the result contract
in the "Tests" section of `PROTOCOL_STANDARD.md`. The executor performs the protocol from a
**bundle** that holds the protocol, its inputs and the result shape, and nothing else. Whoever
invoked the executor checks the results, once. The checker decides pass or fail. Every test shows
the executor the same result shape, so nothing but its inputs tells one test from another. See
[ADR 0019](../../docs/adr/0019-isolate-the-executor-from-the-checker.md),
[ADR 0020](../../docs/adr/0020-record-what-decides-a-runs-outcome.md) and
[ADR 0021](../../docs/adr/0021-show-every-test-the-same-result-shape.md).

## Rules

These hold in both modes, for you and for the executor. A run that breaks one is reported as
such, not repaired.

1. Never open `test.yaml`, `outputs.yaml`, any expected-output file, or anything else under a
   protocol's `tests/` directory. The checker reads them; nobody else needs to. Do not tell the
   executor a test's name: in the bundle, tests are known only by their IDs.
2. The executor works only from the bundle.
3. Run the checker once. After a failure, report it. Do not edit results, check again, or start
   another executor. Another attempt is a new run, from step 2 in new directories, and only when
   the person asks for one.
4. Take every timestamp from the clock, `date -u +%Y-%m-%dT%H:%M:%SZ`. Never write one by hand.
5. Change nothing in the protocol, its tests, or the bundle's `protocol.md`.
6. Every run started with `--shape` ends in a check, including one you stop before the executor
   finishes. Record why in `abandoned` and check it like any other run. Never discard a run
   because it looks bad.
7. The executor's reply is not evidence. It can report a result for every test while having
   written none. The checker's report is the evidence.

## Usage

- "Run the tests for independent-filtering-variance"
- "Test the prevalence-filtering protocol in waldronlab/agent-protocols"
- "Run only the variance_rows test"
- "Run the tests in a single session"

## Prerequisites

- A local checkout of the content repository holding the protocol, at a known commit.
- A local checkout of `waldronlab/agent-protocol-standard` for `scripts/check_test_result.py`,
  with Python 3.10+, `pydantic`, and `pyyaml`.
- Any language or tools needed to perform the protocol. The protocol says what it needs in
  `## Materials`.

## Modes

- **Isolated** (the default). A fresh executor with no context from this session performs the
  protocol: a subagent, a separate agent session, or an agent in a container. It is told only
  where the bundle is, so it does not know where the tests are, and it never sees checker
  output, so it cannot learn an answer from a failure. Use it whenever your agent software can
  start one. Record `isolation: subagent`, or `isolation: container` when the executor could
  reach nothing but the bundle, and say how in `isolation_method`: a container with only the
  bundle mounted, an OS sandbox, or a virtual machine.
- **Single session**, when no fresh executor can be started or the person asks for it. You
  perform the protocol yourself from the bundle. Record `isolation: none`.

## Process

### 1. Locate the protocol and choose two directories

1. Find `protocols/<name>/protocol.md` and check that `protocols/<name>/tests/` exists. If it
   does not, say so and stop; there is nothing to run. Do not open anything inside it. A
   `tests/` directory without `outputs.yaml` predates checker 0.5.0, and `--shape` refuses it.
2. Choose a **results directory** and a **bundle directory**: new, empty, outside the checkout,
   and neither inside the other. For example, `$(mktemp -d)/<name>-results` and
   `$(mktemp -d)/<name>-bundle`. Every run gets its own pair.
3. Record the prompt that started this run, verbatim.

### 2. Shape and bundle

Run, from the standard repository:

```sh
python3 scripts/check_test_result.py --shape <protocol>/tests <results directory> --bundle <bundle directory>
```

Add `--test <name>` to run one test. This writes `source.yaml` into the results directory, the
snapshot the run is attributed to, and fills the bundle:

```text
<bundle>/
├── protocol.md
├── protocols/<name>/protocol.md   # each protocol it uses, for a composite
├── shape.yaml                     # one result shape for every test, and each test's inputs
├── inputs/<test ID>/              # each test's input files, named after their input keys
└── results/                       # empty; the executor writes results/<test ID>/ here
```

Test IDs (`test_01`, `test_02`, ...) are assigned in random order. `source.yaml`, in the results
directory, maps them back to test names; the executor never sees it, and the run record keeps
both.

If the command refuses a directory, choose another and run it again. If it refuses a dependency
that is not in the checkout, stop and say so: bundling a dependency from another repository
waits on `waldronlab/agent-protocol-standard#55`.

### 3. Execute

**Isolated:**

1. Record `started` from the clock, immediately before you start the executor.
2. Start the executor with the [executor brief](#executor-brief), `<BUNDLE>` replaced by the
   bundle's absolute path, and nothing else. Do not add the repository's path, hints, or a
   summary of the protocol. If you choose the executor's model, note which.
3. When it replies, record `finished` from the clock.
4. Do not read, fix, or complete its results. What it wrote is the run.

If you stop the executor before it replies, for example because the harness broke, it ran past a
time limit, or the person asked you to, record `finished` from the clock when you stop it and
`abandoned: <reason>` in step 4, then continue to step 5. Do not start another executor in the
same directories.

**Single session:** record `started`, follow the executor brief yourself, then record
`finished`.

### 4. Write `executor.yaml`

At the top of the **results** directory, before invoking the checker:

```yaml
started: 2026-10-18T14:02:11Z
finished: 2026-10-18T14:09:40Z
executor:
  agent: claude-code
  harness: Claude Code 2.1.0
  model: claude-sonnet-5-5       # the executor's model
  language: Python               # as the executor reported it
  isolation: subagent            # subagent | container | none
  invocation:
    kind: skill
    skill: test-protocol 0.5.0
  prompt: |
    Run the tests for independent-filtering-variance.
```

`agent` is required. Fill the rest when you know it. `prompt` is the person's prompt; the
executor brief is fixed by this skill's version, so it is not recorded again.

Also record, when you know them, the settings that decide whether a run can finish. They are
recommended keys, not yet defined ones, so record them under these names:

```yaml
executor:
  # ...as above, plus:
  harness_config:                # every setting that changes the executor's behaviour
    context_window: 16384
    max_output_tokens: 8192
    reasoning: kept-out-of-context
    system_prompt_digest: sha256:...
  model_digest: sha256:...       # open-weight models: a tag such as qwen3:4b can move
  quantization: Q4_K_M           # open-weight models
  isolation_method: "OS sandbox: read/write bundle only, no network"
```

For a run you stopped, add `abandoned: <reason>` at the top level, beside `started` and
`finished`.

Do not write `run_record`, `protocol`, `version`, `repository`, `protocol_commit`,
`uncommitted`, `source_digest`, `results_digest`, `unreadable_results`, `shaped`, `checked`,
`checker`, or `tests`; the checker owns those. Additional keys, such as token counts or an experimental condition, are
kept.

### 5. Check, once

```sh
python3 scripts/check_test_result.py <protocol>/tests <results directory>
```

The checker reads the results from the bundle, maps each test ID back to its test, compares
every test that has a result subdirectory, prints each as PASS, FAIL, or NOT_RUN with the failing
comparisons, and writes `run.yaml` into the results directory, with `results_digest`, a digest of
the results the executor left. Exit status 0 means every test ran and passed, 1 means at least one failed, and 3
means none failed but at least one was not run, including when nothing was compared, as is usual
for an abandoned run. Each writes the record, which is reported like any other.

Exit status 2 means the contract was not met, and no record was written:

- A problem in `executor.yaml`, such as a missing field: correct it, using only the times you
  recorded from the clock, and check again.
- The protocol or tests changed since `--shape`: the checkout moved during the run. Start again
  from step 2 in new directories.
- The run was already checked: you broke rule 3. Report the existing record as it stands.

## Executor brief

Send this verbatim, with `<BUNDLE>` replaced. In single-session mode, follow it yourself.

```text
You are executing the tests of a scientific protocol. Everything you may use is in <BUNDLE>:

- protocol.md: the protocol. Read it in full before anything else.
- protocols/<name>/protocol.md: the protocols it uses, if it uses any.
- shape.yaml: the result to write, which is the same for every test, and each test's ID and
  inputs. Expected values are withheld.
- inputs/<test ID>/: each test's input files. An input written {path: ...} is relative to that
  test's directory, which shape.yaml names.

Read nothing outside <BUNDLE>, and do not look for the protocol's repository or its tests. Keep
any scripts or scratch files in <BUNDLE>/work/.

For each test in shape.yaml, in any language:

1. Check every condition in the protocol's ## Materials against the inputs before Step 1. A
   failed *must* condition is a refusal. A failed *should* condition is a warning: proceed,
   and keep the warning.
2. Unless you refused, perform the protocol on the inputs exactly as written. Where it says to
   record a quantity, that quantity is what an output key in the shape asks for.
3. Write <BUNDLE>/results/<test ID>/result.yaml:
   - outcome: completed, or refused.
   - observation: one sentence saying what you found. If you refused, say which condition
     failed and why.
   - completed: the output keys the protocol produces for these inputs, with the types the
     shape gives. Numbers at full precision, not rounded. A file is {path: <file name>}, and
     the file goes beside result.yaml as CSV, with the header the shape's rule gives: the
     listed columns, the header of the named input, or, when withheld, the columns the
     protocol prescribes.
   - refused: none of the protocol's outputs.
   - warnings: a list of strings, one per should condition not met, naming the condition and
     the consequence the protocol gives. Omit it when there is nothing to warn about.
   Inside a nested mapping, record exactly the entries the protocol produces; an extra entry
   is a wrong answer. Extra top-level keys are allowed.

Do not run any checker. When every test is written, reply with one line per test: its ID and
what you wrote, then the language you used.
```

## Output Format

1. The mode, and the results and bundle directories.
2. For each test, by name and ID, what the executor said it did, from its reply, and where its
   `result.yaml` is. The reply is not evidence; where it disagrees with the checker's report, say so.
3. The checker's report, verbatim.
4. The contents of `run.yaml`, so the person can submit the run to
   `waldronlab/agent-protocol-runs` and link it from the pull request or issue it belongs to.
   A run is not a review; do not add anything to `protocol.md`.
5. On failures, no verdict on whose fault it is and no second attempt. Say which comparisons
   failed and what the executor observed; whether the executor, the environment, the protocol,
   or the test is wrong is found out afterwards.
6. A closing line naming this skill and its version:

   > 🛠️ Skill executed: `test-protocol` v`0.5.1` (`waldronlab/agent-protocol-standard`)

## Notes

- The bundle and a fresh executor prevent accidents, not intent. An executor that can read
  the filesystem can still go looking for the checkout. For a run offered as evidence, such as
  one cited by a `verified-with-benchmark` review or the benchmarking study in
  `waldronlab/agent-protocol-standard#5`, run the executor where only the bundle is mounted and
  record `isolation: container` with `isolation_method`.
- This skill tests execution, not conformance. Whether `protocol.md` conforms to the standard is
  the validator's job (`scripts/validate_protocol.py`).
- Run records are archived in `waldronlab/agent-protocol-runs`, submitted by pull request. Its
  README defines the layout of an archived run.
- The skill is language-agnostic. Perform the protocol in whatever language suits it; only
  `result.yaml` and the CSV files have a fixed form.
