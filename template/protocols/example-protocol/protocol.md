---
# Replace every value below. The directory name must match `name` exactly.
# Every optional item carries a marker comment saying so. Fill the item in or delete it, and
# remove the marker either way, so that no marker survives in a finished protocol.
name: example-protocol
description: One sentence saying what this protocol does.
version: 1.0.0
authors:
  - name: Your Name
    orcid: 0000-0000-0000-0000   # Optional, delete if unneeded. Validated when present.
date: 2026-09-11
status: draft                     # draft | stable | deprecated | superseded

license: CC-BY-4.0                # Optional, delete if unneeded.
type: atomic                      # Optional, delete if unneeded. atomic | composite

# REQUIRED. Who published THESE INSTRUCTIONS? Name the publication that describes this procedure as
# written here, parameters included. Where no publication describes it — you are writing the first
# definition — name this protocol's own DOI instead: `artifact_doi` if it has one, otherwise
# `collection_doi`. Repeating `collection_doi` here is how a protocol says "published here, by us".
protocol_citation: "10.0000/replace-with-a-real-doi"

# Optional, delete if unneeded. Who invented the method? Uncomment and name the primary literature
# where it was FIRST PROPOSED, not a paper that applies an already-established method. Leave it
# out entirely if the protocol originates no method: documenting how to operate a tool is not a
# method someone proposed. Never set it to null.
# method_origin_citation: "10.1000/xyz"

# DOIs identifying this document and the collection housing it, if they exist.
artifact_doi: ~                   # Optional, delete if unneeded.
collection_doi: ~                 # Optional, delete if unneeded.

# Where an agent can find the tools and reference data this protocol needs.
upstream_repositories: []         # Optional, delete if unneeded.
database_urls: []                 # Optional, delete if unneeded.

protocols_used: []                # Optional, delete if unneeded. Composites list constituents here.
key_packages: []                  # Optional, delete if unneeded.
category: example                 # Optional, delete if unneeded.
tags: [example]                   # Optional, delete if unneeded.
---

# Example Protocol

One or two sentences of overview: what this produces, and what it is for.

## Materials

- **Input data:**
  - `counts` — a CSV table, one row per feature and one column per sample. The first column must
    hold unique feature identifiers; every other cell must be a non-negative number. Samples should
    share a sequencing depth; if they do not, warn that values are not comparable across samples.
- **Parameters:**
  - `threshold` — the minimum proportion retained, default `0.9`; must be between 0 and 1.
- **Software & Repositories:**
  - `tool-name` (https://example.org/tool-name) — what it is, and which version this protocol assumes.
- **Databases & Reference Data:**
  - `database-name` (https://example.org/database) — which build or release.

## Steps

### Step 1: Do the first thing

Write the step as an unambiguous English-language instruction, with explicit parameter values. An
agent executing this in a different language or pipeline framework should not have to guess.

```sh
tool-name --input reads.fastq --output counts.tsv --threshold 0.9
```

### Step 2: Do the next thing

Say *why* a parameter has the value it has whenever the reason is not obvious. That is the part a
reader cannot reconstruct from the code.

Name every quantity a test checks. Record `n_retained`, the number of features kept, and write the
kept rows of `counts` as `retained`, with the same header.

## Notes
<!-- Optional, delete if unneeded. -->

Caveats, computational and HPC requirements, and troubleshooting. Anything a Methods section would
omit but someone reproducing the work would need.

## History & Reviews
<!-- Newest versions at the top -->

### Version 1.0.0 (2026-09-11)

#### Changes
- Initial protocol creation.

#### Reviews
*No reviews yet.*
