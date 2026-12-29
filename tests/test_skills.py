"""Skills: what the tooling can hold constant about skills/*/SKILL.md."""
import re
from pathlib import Path

import pytest
import yaml

SKILLS = Path(__file__).parent.parent / "skills"


def read_skill(name):
    text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    assert match, f"{name}: no frontmatter"
    return yaml.safe_load(match.group(1)), match.group(2)


def test_protocol_runner_states_its_version_in_the_body():
    # Agent software can strip frontmatter when it loads a skill, and the Skill
    # Execution Record must name the version, so the body repeats it. The two
    # must not drift apart.
    frontmatter, body = read_skill("protocol-runner")
    stated = re.search(r"\*\*Skill version: ([0-9][^*\s]*?)\.?\*\*", body)
    assert stated, "protocol-runner body does not state `**Skill version: X.**`"
    assert stated.group(1) == str(frontmatter["version"])


def test_protocol_runner_examples_cite_no_literal_doi():
    # Only DOIs from a protocol's frontmatter are ground truth (#62), so the
    # skill must not show an agent a DOI to copy.
    _, body = read_skill("protocol-runner")
    assert not re.findall(r"\b10\.\d{4,9}/[^\s`\"')\]]+", body)


def _template_lines():
    _, body = read_skill("protocol-runner")
    fenced = re.search(r"```markdown\n(.*?)```", body, re.DOTALL)
    assert fenced and "## Method Provenance" in fenced.group(1), "provenance template not found"
    return [ln.strip() for ln in fenced.group(1).splitlines() if ln.strip()]


# The checks below read the skill's wording. They cannot show what an agent does with it;
# that was measured by running the skill, and is checked by scripts/check_citations.py.

def test_protocol_runner_template_omits_a_duplicate_publication_doi():
    # Step 5.1: a protocol_citation equal to artifact_doi or collection_doi is a first
    # definition, and the same DOI must not be cited twice. The template must say so for
    # both, so an agent following only the template cannot repeat either.
    line = next(ln for ln in _template_lines() if ln.startswith("Publication DOI:"))
    assert re.search(r"omit this line when it equals the Repository DOI or the Protocol DOI", line)


def test_protocol_runner_level2_heading_is_conditional_everywhere():
    # An unconditional "reproduce the Level 2 heading exactly" next to "omit it when there
    # is no method origin" lets an agent write an empty Level 2 section, which #62 case 2
    # forbids. Every place the heading is required must say when.
    _, body = read_skill("protocol-runner")
    exact = next(ln for ln in body.splitlines() if "Reproduce the template's headings" in ln)
    assert re.search(r"Level 2\)`[^.]*\bonly\b", exact), exact
    lines = _template_lines()
    heading = next(i for i, ln in enumerate(lines) if ln.startswith("### Primary Literature"))
    note = lines[heading - 1]
    assert "only when" in note and "method_origin_citation" in note and "Otherwise" in note, note


# ---------------------------------------------------------------------------
# The runner's field list (#16)
#
# Step 1.2 lists the index fields the skill relies on. It must name only fields the standard
# defines, include every required one, and cover every field a later step uses.
# ---------------------------------------------------------------------------

STANDARD = SKILLS.parent / "PROTOCOL_STANDARD.md"
ADDED_BY_INDEX = {"protocol_url"}          # generate_protocols_yaml.py adds it; not frontmatter
PLACEHOLDER_ALIASES = {"author": "authors"}  # "[Author]" in the provenance template


def standard_fields(text=None):
    """(required, optional) frontmatter fields, from the top-level bullets of the standard's schema."""
    text = text or STANDARD.read_text(encoding="utf-8")
    schema = text.split("### YAML Frontmatter Schema", 1)[1].split("#### Review Statuses", 1)[0]
    required, optional = schema.split("**Optional Fields:**", 1)
    bullet = re.compile(r"^\*\s+`(\w+)`:", re.MULTILINE)
    return set(bullet.findall(required)), set(bullet.findall(optional))


def listed_fields(body):
    line = next(ln for ln in body.splitlines() if "fields this skill relies on:" in ln)
    return set(re.findall(r"`(\w+)`", line.split("fields this skill relies on:", 1)[1].replace("`atomic` | `composite`", "")))


def used_fields(body, known):
    """Known fields that the steps after step 1 name, as `field`, `field: value`, `field.key` or a
    [field] placeholder."""
    later = body.split("### 2. ", 1)[1]
    names = re.findall(r"`(\w+)(?:[.:][^`\n]*)?`", later) + re.findall(r"\[(\w+)[^\]\n]*\]", later)
    names = {PLACEHOLDER_ALIASES.get(n.lower(), n) for n in names}
    return names & known


def field_problems(body, standard_text=None):
    required, optional = standard_fields(standard_text)
    known = required | optional | ADDED_BY_INDEX
    listed = listed_fields(body)
    return {
        "not in the standard": listed - known,
        "required but not listed": required - listed,
        "used but not listed": used_fields(body, known) - listed,
    }


def test_the_standard_field_parser_agrees_with_the_schema():
    from scripts.models import ProtocolFrontmatter
    required, optional = standard_fields()
    fields = ProtocolFrontmatter.model_fields
    assert required == {k for k, f in fields.items() if f.is_required()}
    assert required | optional == set(fields)


def test_protocol_runner_field_list_matches_the_standard_and_its_steps():
    _, body = read_skill("protocol-runner")
    assert field_problems(body) == {"not in the standard": set(), "required but not listed": set(),
                                    "used but not listed": set()}


@pytest.mark.parametrize("change, kind, field", [
    (("`license`,", "`license`, `trust_tier`,"), "not in the standard", "trust_tier"),
    (("`authors`, ", ""), "required but not listed", "authors"),
    (("`tags`, ", ""), "used but not listed", "tags"),
    (("`reviews`, ", ""), "used but not listed", "reviews"),
])
def test_the_field_check_catches_each_kind_of_drift(change, kind, field):
    _, body = read_skill("protocol-runner")
    line = next(ln for ln in body.splitlines() if "fields this skill relies on:" in ln)
    assert change[0] in line
    assert field in field_problems(body.replace(line, line.replace(*change)))[kind]


# ---------------------------------------------------------------------------
# Review status (#10)
# ---------------------------------------------------------------------------

def _step(number):
    _, body = read_skill("protocol-runner")
    return re.search(rf"^### {number}\. .*?(?=^### |^## )", body, re.MULTILINE | re.DOTALL).group(0)


def test_protocol_runner_shows_review_status_in_listings_and_provenance():
    listing = next(ln for ln in _step(3).splitlines() if "For each match, provide" in ln)
    assert "review status" in listing
    lines = _template_lines()
    assert any(ln.startswith("Review status:") for ln in lines), lines


def test_protocol_runner_warns_on_an_unreviewed_version_and_on_every_adverse_review_status():
    from typing import get_args
    from scripts.models import Review
    warnings = [ln for ln in _step(3).splitlines() if ln.strip().startswith("- *Warning*: review status")]
    assert any("unreviewed" in ln for ln in warnings), warnings
    statuses = set(get_args(Review.model_fields["status"].annotation))
    for status in statuses - {"approved", "verified-with-benchmark"}:
        assert any(f"`{status}`" in ln for ln in warnings), status


def test_protocol_runner_ranks_by_review_status_last():
    rank = next(ln for ln in _step(2).splitlines() if "rank them by" in ln)
    assert rank.index("`trust_tier`") < rank.index("`status`") < rank.index("review status")
