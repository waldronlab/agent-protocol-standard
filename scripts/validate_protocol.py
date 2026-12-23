#!/usr/bin/env python3
import sys
import os
import re
import yaml
from pathlib import Path
from datetime import datetime

# Make sure scripts directory is in path
sys.path.insert(0, str(Path(__file__).parent))
from models import ProtocolFrontmatter, check_renamed_fields, SEMVER_PATTERN, ORCID_PATTERN
from models import ProtocolTest, walk_section_file_refs, FileRef, TableSpec, parse_outputs, check_against_outputs
import csv
from repo_utils import detect_repository, load_yaml


def load_test_case(test_dir):
    """Parse and validate one tests/<name>/ directory. Returns (ProtocolTest or None, [errors])."""
    test_dir = Path(test_dir)
    label = f"tests/{test_dir.name}"
    test_yaml = test_dir / "test.yaml"
    if not test_yaml.is_file():
        return None, [f"{label}: no test.yaml; every directory under tests/ is a test"]
    try:
        raw = load_yaml(test_yaml.read_text(encoding='utf-8'))
    except Exception as e:
        return None, [f"{label}/test.yaml: failed to parse YAML: {e}"]
    if not isinstance(raw, dict):
        return None, [f"{label}/test.yaml: document is not a mapping"]
    try:
        case = ProtocolTest(**raw)
    except Exception as e:
        errors = []
        try:
            for err in e.errors():
                loc = ".".join(str(l) for l in err["loc"])
                msg = err["msg"].replace("Value error, ", "")
                if err["type"] == "missing":
                    errors.append(f"{label}/test.yaml: missing required field '{loc}'")
                else:
                    errors.append(f"{label}/test.yaml: {loc + ': ' if loc else ''}{msg}")
        except Exception:
            errors.append(f"{label}/test.yaml: {e}")
        return None, errors
    errors = []
    if case.name != test_dir.name:
        errors.append(f"{label}/test.yaml: 'name' is '{case.name}' but the directory is '{test_dir.name}'")
    for section in (case.inputs, case.expected_outputs or {}):
        for key, raw_ref in walk_section_file_refs(section):
            ref = FileRef(**raw_ref)
            if ref.path is not None and not (test_dir / ref.path).is_file():
                errors.append(f"{label}/test.yaml: {key} names '{ref.path}', which does not exist in {label}/")
    for outcome in case.evaluation.accepted_outcomes or []:
        for key, raw_ref in walk_section_file_refs(outcome.expected_outputs or {}):
            ref = FileRef(**raw_ref)
            if ref.path is not None and not (test_dir / ref.path).is_file():
                errors.append(f"{label}/test.yaml: outcome '{outcome.label}' {key} names '{ref.path}', which does not exist in {label}/")
    return (case if not errors else None), errors


OUTPUTS_FILE = "outputs.yaml"


def load_outputs(tests_dir):
    """Parse tests/outputs.yaml, the protocol's output schema (ADR 0021). Returns (specs or None, [errors])."""
    path = Path(tests_dir) / OUTPUTS_FILE
    if not path.is_file():
        return None, [f"tests/{OUTPUTS_FILE} is missing; since ADR 0021 a protocol with tests declares its output "
                      "keys and their types there (see PROTOCOL_STANDARD.md, \"Tests\")"]
    try:
        raw = yaml.safe_load(path.read_text(encoding='utf-8'))
    except Exception as e:
        return None, [f"tests/{OUTPUTS_FILE}: failed to parse YAML: {e}"]
    try:
        return parse_outputs(raw), []
    except ValueError as e:
        return None, [f"tests/{e}"]


def _csv_header(path):
    with open(path, newline='', encoding='utf-8') as f:
        return next(csv.reader(f), [])


def _ragged_row(path):
    """The first row of a CSV file whose width differs from the header's, as (row number, width,
    header width), or None. The checker refuses such an expected table only at check time."""
    with open(path, newline='', encoding='utf-8') as f:
        rows = csv.reader(f, strict=True)
        width = len(next(rows, []))
        for i, r in enumerate(rows, start=1):
            if len(r) != width:
                return i, len(r), width
    return None


def check_test_outputs(test_dir, case, specs):
    """A loaded test against the output schema: declared keys and types, and each expected table's
    header against its rule. Only local files are read; remote ones are verified by the checker."""
    test_dir = Path(test_dir)
    label = f"tests/{test_dir.name}/test.yaml"
    errors = [f"{label}: {e}" for e in check_against_outputs(case, specs)]
    if errors:
        return errors
    for where, expected, _ in case.expectation_sections():
        for k, v in expected.items():
            spec = specs[k]
            if not isinstance(spec, TableSpec) or spec.header == 'withheld' or FileRef(**v).path is None:
                continue
            try:
                ragged = _ragged_row(test_dir / v['path'])
                if ragged:
                    errors.append(f"{label}: {where} '{k}': row {ragged[0]} has {ragged[1]} cells but the header "
                                  f"has {ragged[2]}")
                    continue
                header = _csv_header(test_dir / v['path'])
                if spec.header_input() is None:
                    rule, want = "tests/outputs.yaml", spec.header
                else:
                    ref = FileRef(**case.inputs[spec.header_input()])
                    if ref.path is None:
                        continue
                    rule, want = f"input '{spec.header_input()}'", _csv_header(test_dir / ref.path)
            except (OSError, UnicodeDecodeError, csv.Error) as e:
                errors.append(f"{label}: {where} '{k}': could not read a header: {e}")
                continue
            if header != want:
                errors.append(f"{label}: {where} '{k}' has header {header}, but {rule} gives {want}")
    return errors


def check_comparators(test_dir, case, specs, notes=None):
    """Each comparator against the files it reads (ADR 0022): a column the expected table has, not its
    identifier; an expected column the metric can score; and a known-wrong result that reaches the
    match share and falls outside the bound, whose score goes into notes for the author. A remote
    expected file is not read here: --shape scores its known-wrong result, and a note says so."""
    import comparators
    test_dir = Path(test_dir)
    label = f"tests/{test_dir.name}/test.yaml"
    errors = []
    for key, comp in (case.evaluation.compare or {}).items():
        where = f"{label}: evaluation.compare.{key}"
        spec = specs.get(key)
        if comp.column is not None and isinstance(spec, TableSpec) and isinstance(spec.header, list):
            if comp.column not in spec.header:
                errors.append(f"{where}: column '{comp.column}' is not in the header tests/outputs.yaml gives, "
                              f"{spec.header}")
                continue
            if spec.header.index(comp.column) == 0:
                errors.append(f"{where}: column '{comp.column}' is the row identifier, which is not scored")
                continue
        wrong = comp.known_wrong
        if comp.column is not None:
            wrong_path = test_dir / wrong['path']
            if not wrong_path.is_file():
                errors.append(f"{where}: known_wrong names '{wrong['path']}', which does not exist in tests/{test_dir.name}/")
                continue
        for section, expected, _ in case.expectation_sections():
            if key not in expected:
                continue
            at = f"{where} ({section})" if section != "expected_outputs" else where
            value = expected[key]
            if comp.column is not None:
                ref = FileRef(**value)
                if ref.path is None:
                    if notes is not None:
                        notes.append(f"{at}: the expected file is remote, so its known-wrong result is scored "
                                     "by check_test_result.py --shape, not here")
                    continue
                value, wrong_value = test_dir / ref.path, wrong_path
            else:
                wrong_value = wrong
            try:
                if comp.column is not None:
                    header, rows = comparators.read_csv(value)
                    problems = comparators.problems_with_expected(
                        comp, comparators.expected_column(comp, header, rows, at))
                    if problems:
                        errors.append(f"{at}: the expected column '{comp.column}' cannot be scored: {problems[0]}")
                        continue
                problem, score = comparators.score_known_wrong(comp, value, wrong_value, key)
            except (comparators.ContractError, comparators.TableError) as e:
                errors.append(f"{at}: {e}")
                continue
            if problem:
                errors.append(f"{at}: {problem}")
            elif notes is not None:
                notes.append(f"{at}: {comparators.known_wrong_note(comp, score)}")
    return errors


def validate_tests_dir(protocol_dir, notes=None):
    """Validate protocols/<name>/tests/ if present. Returns (number of tests, [errors])."""
    tests_dir = Path(protocol_dir) / "tests"
    if not tests_dir.exists():
        return 0, []
    if tests_dir.is_symlink() or not tests_dir.is_dir():
        return 0, ["'tests' exists but is not a directory"]
    # The checker refuses symlinks here, since the source digest would not cover what they point to.
    links = [p for p in sorted(tests_dir.rglob("*")) if p.is_symlink()]
    if links:
        return 0, [f"tests/{p.relative_to(tests_dir)} is a symlink; tests/ may not contain symlinks" for p in links]
    errors = []
    count = 0
    loaded = []
    for entry in sorted(tests_dir.iterdir()):
        if entry.name.startswith('.') or entry.name == OUTPUTS_FILE:
            continue
        if not entry.is_dir():
            errors.append(f"tests/{entry.name}: only test directories and {OUTPUTS_FILE} belong directly under tests/")
            continue
        case, errs = load_test_case(entry)
        errors.extend(errs)
        if case is not None:
            loaded.append((entry, case))
        count += 1
    if count == 0 and not errors:
        errors.append("tests/ exists but contains no tests; remove it or add a test")
        return count, errors
    specs, errs = load_outputs(tests_dir)
    errors.extend(errs)
    if specs is not None:
        for entry, case in loaded:
            found = check_test_outputs(entry, case, specs)
            errors.extend(found or check_comparators(entry, case, specs, notes))
    return count, errors

def strip_frontmatter_and_code(lines):
    keep = [True] * len(lines)
    in_fence = False
    fence = None
    fence_length = 0
    in_frontmatter = False
    
    for i, line in enumerate(lines):
        if not in_fence and i == 0 and re.match(r'^---[ \t]*$', line):
            in_frontmatter = True
            keep[i] = False
            continue
            
        if in_frontmatter:
            keep[i] = False
            if re.match(r'^(---|\.\.\.)[ \t]*$', line):
                in_frontmatter = False
            continue
            
        marker_match = re.match(r'^[ \t]{0,3}(`{3,}|~{3,})', line)
        if marker_match:
            run = marker_match.group(1).strip()
            token = run[0]
            run_length = len(run)
            suffix = line[marker_match.end():]
            
            if not in_fence:
                if token != '`' or '`' not in suffix:
                    in_fence = True
                    fence = token
                    fence_length = run_length
                    keep[i] = False
                    continue
            elif token == fence and run_length >= fence_length and re.match(r'^[ \t]*$', suffix):
                in_fence = False
                fence = None
                fence_length = 0
                keep[i] = False
                continue
                
        if in_fence:
            keep[i] = False
            
    return [line for k, line in zip(keep, lines) if k]

def strip_orcid_suffix(x):
    return re.sub(r'[ \t]*\(\[.*\]\(.*\)\)$', '', x).strip()

def is_valid_date(x):
    if not re.match(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$', x):
        return False
    try:
        datetime.strptime(x, "%Y-%m-%d")
        return True
    except ValueError:
        return False

def extract_frontmatter(file_path):
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    match = re.match(r'^---[ \t]*[\r\n]+(.*?[\r\n]+)(?:---|\.\.\.)[ \t]*(?:[\r\n]|$)', content, re.DOTALL)
    if not match:
        return None
        
    try:
        # Load yaml safely
        # We need to manually parse the date as string if PyYAML parses it as date directly
        # but PyYAML parsing to date is fine since pydantic handles it. However pydantic models need dicts.
        parsed = yaml.safe_load(match.group(1))
        return parsed
    except Exception as e:
        raise Exception(f"Failed to parse YAML frontmatter: {str(e)}")

def validate_history(file_path, frontmatter, frontmatter_reviews):
    errors = []
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = [line.rstrip('\r\n') for line in f]
        
    lines = strip_frontmatter_and_code(lines)
    heading_idx = [i for i, line in enumerate(lines) if re.match(r'^##[ \t]+History & Reviews[ \t]*$', line)]
    if not heading_idx:
        print("  [ERROR] Missing required '## History & Reviews' section (see PROTOCOL_STANDARD.md).")
        return False
    if len(heading_idx) > 1:
        print("  [ERROR] Found multiple '## History & Reviews' headings; there must be exactly one.")
        return False
        
    section = lines[heading_idx[0]+1:]
    
    later_section = [i for i, line in enumerate(section) if re.match(r'^##[ \t]', line)]
    if later_section:
        errors.append(f"'## History & Reviews' must be the last section, but '{section[later_section[0]].strip()}' appears after it")
        
    version_idx = [i for i, line in enumerate(section) if re.match(r'^###[ \t]', line)]
    if not version_idx:
        print("  [ERROR] '## History & Reviews' has no '### Version X.Y.Z (YYYY-MM-DD)' entries.")
        return False
        
    versions = []
    heading_dates = []
    parseable = []
    
    version_heading_pattern = r'^###[ \t]+Version[ \t]+([^ \t]+)[ \t]+\(([0-9]{4}-[0-9]{2}-[0-9]{2})\)[ \t]*$'
    
    for idx in version_idx:
        heading = section[idx]
        match = re.match(version_heading_pattern, heading)
        if not match:
            errors.append(f"Malformed version heading '{heading.strip()}'; expected '### Version X.Y.Z (YYYY-MM-DD)'")
            versions.append(None)
            heading_dates.append(None)
            parseable.append(False)
            continue
            
        v = match.group(1)
        d = match.group(2)
        versions.append(v)
        heading_dates.append(d)
        
        if not re.match(SEMVER_PATTERN, v):
            errors.append(f"Version '{v}' in '## History & Reviews' is not semantic versioning (X.Y.Z)")
            parseable.append(False)
        else:
            parseable.append(True)
            
        if not is_valid_date(d):
            errors.append(f"Invalid date '{d}' in heading '{heading.strip()}'")

    if len(versions) > 1:
        for i in range(len(versions) - 1):
            if not parseable[i] or not parseable[i+1]:
                continue
            v1 = list(map(int, versions[i].split('.')))
            v2 = list(map(int, versions[i+1].split('.')))
            if v1 == v2:
                errors.append(f"Duplicate version entry '{versions[i]}' in '## History & Reviews'")
            elif v1 < v2:
                errors.append(f"Version entries must be in descending order (newest at the top), but '{versions[i]}' appears above '{versions[i+1]}'")
                
    fm_version = str(frontmatter.get('version', ''))
    if parseable[0] and versions[0] != fm_version:
        errors.append(f"Top entry in '## History & Reviews' is version '{versions[0]}', but frontmatter declares version '{fm_version}'")
        
    fm_date = str(frontmatter.get('date', ''))
    if heading_dates[0] is not None and heading_dates[0] != fm_date:
        errors.append(f"Top entry in '## History & Reviews' is dated '{heading_dates[0]}', but frontmatter declares date '{fm_date}'. The heading date is the version's release date.")

    bounds = version_idx + [len(section)]
    md_reviews = []

    for k in range(len(version_idx)):
        label = versions[k] if versions[k] is not None else section[version_idx[k]].strip()
        body = section[version_idx[k]+1:bounds[k+1]]
        
        changes_idx = [i for i, line in enumerate(body) if re.match(r'^####[ \t]+Changes[ \t]*$', line)]
        if not changes_idx:
            errors.append(f"Version {label} is missing a '#### Changes' subsection")
        else:
            subsequent = [i for i, line in enumerate(body) if re.match(r'^####[ \t]', line)]
            next_heading = [i for i in subsequent if i > changes_idx[0]]
            changes_end = next_heading[0] if next_heading else len(body)
            changes_body = body[changes_idx[0]+1:changes_end]
            if not any(re.match(r'^-[ \t]+[^ \t]', line) for line in changes_body):
                errors.append(f"Version {label} has an empty '#### Changes' subsection; list what changed as bullet points")
                
        reviews_idx = [i for i, line in enumerate(body) if re.match(r'^####[ \t]+Reviews[ \t]*$', line)]
        if not reviews_idx:
            errors.append(f"Version {label} is missing a '#### Reviews' subsection")
            continue
            
        reviews_body = body[reviews_idx[0]+1:]
        block_starts = [i for i, line in enumerate(reviews_body) if re.match(r'^\*\*Review by', line)]
        block_bounds = block_starts + [len(reviews_body)]
        reviewer_names = []
        
        for b in range(len(block_starts)):
            heading = reviews_body[block_starts[b]]
            block = reviews_body[block_starts[b]+1:block_bounds[b+1]]
            
            match = re.match(r'^\*\*Review by[ \t]+(.+)\*\*[ \t]*$', heading)
            if not match:
                errors.append(f"Malformed review heading '{heading.strip()}' under version {label}; expected '**Review by <Name>**'")
                continue
                
            who = match.group(1)
            block_orcid = None
            linked_orcid_match = re.search(r'\(\[([^]]*)\]\([^)]*\)\)[ \t]*$', who)
            if linked_orcid_match:
                block_orcid = linked_orcid_match.group(1)
                if not re.match(ORCID_PATTERN, block_orcid):
                    errors.append(f"Invalid ORCID '{block_orcid}' in review block under version {label}")
                    
            reviewer = strip_orcid_suffix(who)
            reviewer_names.append(reviewer)
            
            date_line = [line for line in block if re.match(r'^-[ \t]+\*\*Date:\*\*', line)]
            block_date = None
            if not date_line:
                errors.append(f"Review by '{reviewer}' under version {label} is missing a '- **Date:**' line")
            else:
                block_date = re.sub(r'^-[ \t]+\*\*Date:\*\*', '', date_line[0]).strip()
                if not is_valid_date(block_date):
                    errors.append(f"Review by '{reviewer}' under version {label} has an invalid date '{block_date}' (expected YYYY-MM-DD)")
                    
            status_line = [line for line in block if re.match(r'^-[ \t]+\*\*Status:\*\*', line)]
            block_status = None
            if not status_line:
                errors.append(f"Review by '{reviewer}' under version {label} is missing a '- **Status:**' line")
            else:
                quoted = re.search(r'`([^`]*)`', status_line[0])
                if not quoted:
                    errors.append(f"Review by '{reviewer}' under version {label} must give a backtick-quoted status")
                else:
                    block_status = quoted.group(1)
                    if block_status not in ['approved', 'verified-with-benchmark', 'changes-requested', 'deprecated']:
                        errors.append(
                            f"Review by '{reviewer}' has invalid status '{block_status}' under version {label}. "
                            "Must be one of: approved, verified-with-benchmark, changes-requested, deprecated"
                        )

            if not any(re.match(r'^-[ \t]+\*\*Notes:\*\*', line) for line in block):
                errors.append(f"Review by '{reviewer}' under version {label} is missing a '- **Notes:**' line")
                
            if versions[k] is not None:
                md_reviews.append({
                    'version': versions[k],
                    'name': reviewer,
                    'date': block_date,
                    'status': block_status,
                    'orcid': block_orcid
                })

        placeholder = any(re.match(r'^\*No reviews yet\.\*[ \t]*$', line) for line in reviews_body)
        if not reviewer_names and not placeholder:
            errors.append(f"Version {label} has no review blocks; its '#### Reviews' subsection must contain '*No reviews yet.*'")
        if reviewer_names and placeholder:
            errors.append(f"Version {label} has review blocks but is also marked '*No reviews yet.*'")

    # Convert frontmatter_reviews to similar dict format to compare
    fm_reviews_list = []
    if isinstance(frontmatter_reviews, list):
        for r in frontmatter_reviews:
            r_dict = r.model_dump() if hasattr(r, 'model_dump') else r
            if not isinstance(r_dict, dict):
                continue
                
            # Check version
            if r_dict.get('protocol_version') not in [v for i, v in enumerate(versions) if parseable[i]]:
                errors.append(f"Review by '{r_dict.get('name', 'Unknown')}' declares protocol_version '{r_dict.get('protocol_version')}', which has no matching entry in '## History & Reviews'")
                
            fm_reviews_list.append({
                'version': r_dict.get('protocol_version'),
                'name': r_dict.get('name'),
                'date': str(r_dict.get('date')) if r_dict.get('date') else None,
                'status': r_dict.get('status'),
                'orcid': r_dict.get('orcid')
            })

    def review_key(r):
        return f"version {r['version']}, reviewer '{r['name']}'"
        
    md_keys = {review_key(r): r for r in md_reviews}
    fm_keys = {review_key(r): r for r in fm_reviews_list}
    
    for key in set(md_keys.keys()) - set(fm_keys.keys()):
        errors.append(f"Review block for {key} has no matching entry in the frontmatter 'reviews' array")
    for key in set(fm_keys.keys()) - set(md_keys.keys()):
        errors.append(f"Frontmatter review for {key} has no matching '**Review by ...**' block under that version")
        
    for key in set(md_keys.keys()) & set(fm_keys.keys()):
        from_md = md_keys[key]
        from_fm = fm_keys[key]
        for field in ['date', 'status', 'orcid']:
            md_value = from_md.get(field)
            fm_value = from_fm.get(field)
            if md_value is None:
                continue
            if md_value != fm_value:
                errors.append(f"Review for {key} disagrees between the markdown block and the frontmatter: {field} is '{md_value}' in the section but '{fm_value}' in 'reviews'")

    if errors:
        for message in errors:
            print(f"  [ERROR] {message}")
        return False
    return True

def validate_protocol(file_path, protocols_dir, this_repository=None):
    print(f"Validating {file_path}...")
    try:
        raw_frontmatter = extract_frontmatter(file_path)
    except Exception as e:
        print(f"  [ERROR] {e}")
        return False
        
    if raw_frontmatter is None:
        print("  [ERROR] Failed to parse YAML frontmatter: missing or invalid")
        return False
        
    if not isinstance(raw_frontmatter, dict):
        print("  [ERROR] Failed to parse YAML frontmatter: document is not a mapping")
        return False

    errors = check_renamed_fields(raw_frontmatter)
    
    try:
        fm_model = ProtocolFrontmatter(**raw_frontmatter)
    except Exception as e:
        import json
        try:
            # Pydantic ValidationError
            for err in e.errors():
                loc = ".".join(str(l) for l in err["loc"])
                msg = err["msg"]
                # We need to mimic the old R error messages slightly or just output pydantic errors
                if err["type"] == "missing":
                    errors.append(f"Missing required fields: {loc}")
                else:
                    errors.append(f"'{loc}' {msg}")
        except:
            errors.append(f"Frontmatter validation error: {str(e)}")
            
        fm_model = None
        
    dir_name = os.path.basename(os.path.dirname(file_path))
    display_name = raw_frontmatter.get('name', dir_name) if isinstance(raw_frontmatter.get('name'), str) else dir_name

    if isinstance(raw_frontmatter.get('name'), str) and dir_name != raw_frontmatter.get('name'):
        errors.append(f"Directory name '{dir_name}' does not match protocol name '{raw_frontmatter['name']}'")

    # Body sections validation
    with open(file_path, 'r', encoding='utf-8') as f:
        body = [line.rstrip('\r\n') for line in f]
        
    prose = strip_frontmatter_and_code(body)
    if not any(re.match(r'^##[ \t]+Materials[ \t]*$', line) for line in prose):
        errors.append("Missing required '## Materials' section (see PROTOCOL_STANDARD.md)")
        
    step_heading_idx = [i for i, line in enumerate(prose) if re.match(r'^##[ \t]+Steps[ \t]*$', line)]
    if not step_heading_idx:
        errors.append("Missing required '## Steps' section (see PROTOCOL_STANDARD.md)")
    else:
        after = prose[step_heading_idx[0]+1:]
        next_section = [i for i, line in enumerate(after) if re.match(r'^##[ \t]', line)]
        section = after[:next_section[0]] if next_section else after
        if not any(re.match(r'^###[ \t]+Step([ \t]|:|$)', line) for line in section):
            errors.append("'## Steps' contains no '### Step' heading; a protocol must have at least one step")
            
    if fm_model and fm_model.protocols_used:
        if this_repository is None:
            this_repository = detect_repository()
        
        for dep in fm_model.protocols_used:
            if this_repository is None:
                print(f"  [WARN] Cannot determine this repository, so the local availability of dependency '{dep.name}' was not checked. Set GITHUB_REPOSITORY to 'owner/name' to enable this check.")
            elif dep.repository == this_repository:
                dep_path = os.path.join(protocols_dir, dep.name, "protocol.md")
                if not os.path.exists(dep_path):
                    errors.append(f"Dependent protocol '{dep.name}' not found at '{dep_path}'")
                    continue
                # A dependency whose frontmatter will not parse reports that itself when the
                # tree is validated; only a readable version is compared against the pin.
                try:
                    dep_frontmatter = extract_frontmatter(dep_path)
                except Exception:
                    dep_frontmatter = None
                if isinstance(dep_frontmatter, dict):
                    dep_version = str(dep_frontmatter.get('version', ''))
                    if dep_version != dep.version:
                        errors.append(
                            f"'protocols_used' pins '{dep.name}' at version '{dep.version}' but "
                            f"'{dep_path}' declares version '{dep_version}'; the pin is exact, so update the pin"
                        )

    test_notes = []
    n_tests, test_errors = validate_tests_dir(os.path.dirname(file_path), test_notes)
    for note in test_notes:
        print(f"  [INFO] {note}")
    errors.extend(test_errors)

    for msg in errors:
        print(f"  [ERROR] {msg} in '{display_name}'")

    if n_tests and not test_errors:
        print(f"  [INFO] {n_tests} test{'s' if n_tests != 1 else ''} under tests/ conform to the schema.")
        
    fm_reviews = fm_model.reviews if fm_model else []
        
    history_ok = validate_history(file_path, raw_frontmatter, fm_reviews)

    if errors or not history_ok:
        return False

    print("  [OK] Valid.")
    return True

if __name__ == '__main__':
    args = sys.argv[1:]
    protocols_dir = args[0] if len(args) >= 1 and args[0] else "protocols"
    
    if not os.path.isdir(protocols_dir):
        print(f"  [ERROR] No '{protocols_dir}' directory found. Pass the protocols directory as the first argument.")
        sys.exit(1)
        
    protocol_files = list(Path(protocols_dir).rglob("protocol.md"))
    if not protocol_files:
        print(f"  [ERROR] No 'protocol.md' files found under '{protocols_dir}'.")
        sys.exit(1)
        
    this_repository = detect_repository()
    results = [validate_protocol(str(f), protocols_dir, this_repository) for f in protocol_files]
    
    if not all(results):
        print("\nValidation failed for some protocols.")
        sys.exit(1)
    else:
        print("\nAll protocols passed validation!")
