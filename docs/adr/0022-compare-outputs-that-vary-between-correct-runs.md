# 0022. Compare Outputs That Vary Between Correct Runs

- **Status:** Accepted
- **Date:** 2026-12-05
- **Deciders:** Levi Waldron, Otto Infield-Harm

Amends ADR 0016 and ADR 0020.

## Context

Issue #78. One `numeric_tolerance` per test can't express agreement between correct runs that differ, as runs with a random seed, an approximate algorithm, or a different library do. The executor can't measure agreement without seeing the expected output (ADR 0019), so the checker must.

## Decision

1. **Per-key comparators.** `evaluation.compare` in `test.yaml` names a comparator for an output key, applied wherever that key is compared, in either mode. Keys without one are compared as now. Only the checker reads it (ADR 0021).
2. **A fixed set, owned by the checker:** tolerances and agreement metrics (Jaccard, Spearman, adjusted Rand index). Adding one is a pull request to the standard, with a test. A comparator that joins on an id drops unmatched ids. The test sets the minimum share of expected ids that must match, which the validator requires, and an empty expected value is not scored.
3. **No third mode.** The mode says whether the input meets the protocol's conditions. A comparator only changes how a key is matched, as `numeric_tolerance` already does.
4. **Each bound states its basis and scope.** `basis` says how the bound was set. `scope` is `seed` (covers the reference implementation's randomness) or `implementation` (covers independent implementations reaching the same conclusion). The validator requires both.
5. **Each bound must reject something.** Each comparator names the nearest known-wrong result the author can construct: in a file in the test's directory, or inline in `test.yaml` for a value that is not a file. Like expected outputs, it is never bundled. The validator scores it against the expected output with the checker's comparator, without running the protocol, and rejects the test if it passes. In a diagnostic outcome it is scored against that outcome's expected output.
6. **The run record keeps the value.** `run.yaml` records, per test and key, the comparator's metric value and scope, not only pass or fail. For a join, it also records the number of ids matched and dropped.

Field names and the comparator list go in `PROTOCOL_STANDARD.md` with the implementation.

## Alternatives Considered

- **Author-defined comparators as code under `tests/`.** Rejected: checking a protocol's tests would run code from every content repository, and one metric name could mean different code in different protocols.
- **Tolerances only, with agreement scored outside the standard.** Rejected: those tests would have no pass or fail and nothing in the run record.
- **A third mode.** Rejected, see decision 3.

## Consequences

- Protocols with stochastic or implementation-dependent steps, such as clustering, can carry tests.
- `scope` is what tests an algorithm substitution. How the runner records one, and which tests it is scored against, is #79.
- Loosening a bound means changing its `basis`, which a reviewer sees.
- Large outputs, such as embeddings, are still CSV. Declaring a heavy test's cost is #82.

Drafted with [Claude Code](https://claude.com/claude-code).
