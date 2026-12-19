# 0023. Derive the Evaluation Mode from the Test

- **Status:** Proposed
- **Date:** 2026-12-14
- **Deciders:** Levi Waldron, Otto Infield-Harm

Amends ADR 0016.

## Context

Issue #86. ADR 0016 requires `evaluation.mode` in every `test.yaml`. The validator ties it one-to-one to the test's content: `exact` requires top-level `expected_outputs` and forbids `accepted_outcomes`, and `diagnostic` is the reverse. The field repeats what the test already says, and an author must learn it before writing a first test. With the comparators of ADR 0022, `exact` also misnames a test that passes on agreement within a bound.

## Decision

1. **`evaluation.mode` is optional.** A test with top-level `expected_outputs` is an exact test. A test with `evaluation.accepted_outcomes` is a diagnostic test. A test has exactly one of the two, which the validator already requires. An exact test with no tolerance or comparator may leave `evaluation` out.
2. **Where `mode` is given, it must agree** with the block present. Existing tests stay valid unchanged.
3. **Examples omit it.** The standard, the template and the authoring skills stop showing `mode`.
4. **The two kinds of test keep their names and rules.** ADR 0022's decision 3 stands: there is no third mode.

## Alternatives Considered

- **Remove `mode`.** Rejected: every existing test would need an edit, and a stated mode that the validator checks against the test does no harm.
- **Rename `exact`.** Rejected: a new name would still repeat what the block says.

## Consequences

- The simplest test is `name`, `description`, `inputs` and `expected_outputs`.
- The checker and the run record are unchanged, since the kind of test is still known. The executor never saw the mode (ADR 0021) and still doesn't.

Drafted with [Claude Code](https://claude.com/claude-code).
