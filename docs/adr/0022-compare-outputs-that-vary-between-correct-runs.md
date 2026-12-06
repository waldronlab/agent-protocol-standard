# 0022. Compare Outputs That Vary Between Correct Runs

- **Status:** Proposed
- **Date:** 2026-12-05
- **Deciders:** Levi Waldron, Otto Infield-Harm

Amends ADR 0016.

## Context

Issue #78. A test passes when each expected output equals the result, within one `numeric_tolerance` per test. Protocols with a random seed, an approximate algorithm, or a step libraries implement differently have no single correct output: two correct clustering runs number clusters differently and disagree on a few cells. The executor can't measure agreement without seeing the expected output (ADR 0019), so the checker must.

## Decision

1. **Per-key comparators.** `evaluation.compare` in `test.yaml` names a comparator for an output key, applied wherever that key is compared, in either mode. Keys without one are compared as now. Only the checker reads it (ADR 0021).
2. **A fixed set in the checker:** relative tolerance, per-key absolute tolerance, Jaccard on sets, and Spearman correlation and adjusted Rand index on a table column joined on an id column. Standard library only, in a table in `check_test_result.py`. Adding one is a pull request to the standard, with a test.
3. **No third mode.** The mode says whether the input meets the protocol's conditions. A comparator only changes how a key is matched, as `numeric_tolerance` already does.
4. **Each bound states its basis and scope.** `basis` says how the bound was set. `scope` is `seed` (covers the reference implementation's randomness) or `implementation` (covers independent implementations reaching the same conclusion). The validator requires both.
5. **Each bound must reject something.** Each comparator names a known-wrong result, such as shuffled labels, and the validator rejects the test if it passes.
6. **The run record keeps the value.** `run.yaml` records each comparator's metric value and scope, not only pass or fail.

Field names and the comparator list go in `PROTOCOL_STANDARD.md` with the implementation.

## Alternatives Considered

- **Author-defined comparators as code under `tests/`.** Rejected: checking a protocol's tests would run code from every content repository, and one metric name could mean different code in different protocols.
- **Tolerances only, with agreement scored outside the standard.** Rejected: those tests would have no pass or fail and nothing in the run record.
- **A third mode.** Rejected, see decision 3.

## Consequences

- Protocols with stochastic or implementation-dependent steps, such as clustering, can carry tests.
- `scope` is what tests an algorithm substitution. How the runner records one, and which tests it is scored against, is #79.
- Authors write a `basis` and a negative example per bound, so bounds can't be loosened silently.
- Tolerances come first, since they need only the new field. The agreement metrics follow.
- Large outputs, such as embeddings, are still CSV. Declaring a heavy test's cost is a separate issue.

Drafted with [Claude Code](https://claude.com/claude-code).
