# Architecture Decision Records

This directory contains Architecture Decision Records (ADRs) for the `agent-protocol-standard` repository.

## Writing an ADR

Start from [template.md](template.md). An ADR records what was decided and why. Keep it short:

- Formats, schemas, file layouts and algorithms go in `PROTOCOL_STANDARD.md` or the skill, not the ADR. Link to them.
- The context summarises the issue and links to it. Don't repeat the issue's examples and tables.
- Give each reason once. Don't repeat an argument made under another decision.
- List an alternative only if a reader would plausibly propose it, with one line on why it was rejected.
- Leave out drafting history, such as what an earlier draft said. It belongs in the PR.

## Index

- [0001. Protocol Format and Federation Standard](0001-protocol-standard.md)
- [0002. Combined Registry and Protocols Repository](0002-combined-registry-and-protocols.md) — superseded in part by 0006
- [0003. Protocol Provenance and Resource Metadata Refinements](0003-protocol-provenance-and-resource-metadata-refinements.md)
- [0004. Atomic and Composite Protocols](0004-atomic-and-composite-protocols.md)
- [0005. Protocol History and Reviews](0005-protocol-history-and-reviews.md)
- [0006. Separate the Standard from Protocol Content](0006-separate-standard-from-protocol-content.md)
- [0007. Host the Protocol Runner with the Standard](0007-host-the-runner-with-the-standard.md)
- [0008. Flat Federation Instead of Hierarchical Registries](0008-flat-federation-instead-of-hierarchical-registries.md)
- [0009. Name Metadata Fields by What They Identify](0009-name-metadata-fields-by-what-they-identify.md) — amends 0001, 0003, 0004
- [0010. Composites May Carry a `method_citation`](0010-composites-may-carry-a-method-citation.md) — corrects 0009
- [0011. Pre-release Tags for the Tooling](0011-pre-release-tags-for-the-tooling.md) — settles a question deferred by 0009
- [0012. Require Materials, Steps, and a Resolvable Citation](0012-require-materials-steps-and-a-resolvable-citation.md)
- [0013. `stable` Is an Assertion by the Authors](0013-stable-is-an-assertion-by-the-authors.md)
- [0014. Ask Two Citation Questions, and Require the Answerable One](0014-two-citation-questions.md) — amends 0009 and 0012
- [0015. Migrate Protocol Validator to Python and Pydantic](0015-migrate-validator-to-python.md)
- [0016. Protocol Tests: Fixtures, a Result Contract, and a Review Status](0016-protocol-tests.md)
- [0017. Conditions on Materials: Where They Live and What a Violation Means](0017-conditions-on-materials.md) — extends 0012 and 0016
- [0018. Resolve Dependencies from the Composite, Not the Index](0018-resolve-dependencies-without-the-index.md) — amends 0004 and 0008
- [0019. Isolate the Executor from the Checker](0019-isolate-the-executor-from-the-checker.md) — amends 0016
- [0020. Record What Decides a Test Run's Outcome](0020-record-what-decides-a-runs-outcome.md) — amends 0019
- [0021. Show Every Test of a Protocol the Same Result Shape](0021-show-every-test-the-same-result-shape.md) — amends 0016 and 0019
- [0022. Compare Outputs That Vary Between Correct Runs](0022-compare-outputs-that-vary-between-correct-runs.md) — amends 0016 and 0020
- [0023. Derive the Evaluation Mode from the Test](0023-derive-the-evaluation-mode.md) — amends 0016


