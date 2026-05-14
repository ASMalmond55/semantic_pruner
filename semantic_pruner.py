import re
import tkinter as tk
from tkinter import filedialog, messagebox


# --- Semantic Pruning Engine ---

# Filler / hedge words that add no meaning in prompts
FILLER_WORDS = {
    "just", "really", "very", "actually", "basically", "simply",
    "obviously", "clearly", "definitely", "certainly", "absolutely",
    "perhaps", "maybe", "possibly", "somewhat", "rather", "quite",
    "pretty", "fairly", "slightly", "a bit", "a little",
    "in order to", "the fact that", "it is important to note that",
    "please note that", "it should be noted that", "keep in mind that",
    "as mentioned earlier", "as previously stated", "as discussed above",
    "needless to say", "it goes without saying",
}

# Verbose phrase -> concise replacement
PHRASE_COMPRESSIONS = [
    # Verb phrase reductions
    (r"\bin order to\b", "to"),
    (r"\bdue to the fact that\b", "because"),
    (r"\bfor the purpose of\b", "to"),
    (r"\bwith regard to\b", "regarding"),
    (r"\bwith respect to\b", "regarding"),
    (r"\bin the event that\b", "if"),
    (r"\bin the case of\b", "for"),
    (r"\bat this point in time\b", "now"),
    (r"\bat the present time\b", "now"),
    (r"\bin spite of the fact that\b", "although"),
    (r"\bon the other hand\b", "alternatively"),
    (r"\bas a result of\b", "from"),
    (r"\bprior to\b", "before"),
    (r"\bsubsequent to\b", "after"),
    (r"\bin addition to\b", "besides"),
    (r"\ba large number of\b", "many"),
    (r"\ba small number of\b", "few"),
    (r"\bis able to\b", "can"),
    (r"\bare able to\b", "can"),
    (r"\bhas the ability to\b", "can"),
    (r"\bhave the ability to\b", "can"),
    (r"\bmake sure that\b", "ensure"),
    (r"\bmake sure\b", "ensure"),
    (r"\btake into account\b", "consider"),
    (r"\btake into consideration\b", "consider"),
    (r"\bthe way in which\b", "how"),
    (r"\bin the near future\b", "soon"),
    (r"\bin close proximity to\b", "near"),
    (r"\ba wide variety of\b", "various"),
    (r"\beach and every\b", "every"),
    (r"\bfirst and foremost\b", "first"),
    (r"\blast but not least\b", "finally"),
    (r"\bone of the most\b", "a top"),
    (r"\bit is important to\b", "important:"),
    (r"\bit is necessary to\b", "must"),
    (r"\bthere is a need to\b", "must"),
    (r"\bit is recommended that\b", "recommend:"),
    (r"\bplease make sure to\b", "ensure"),
    (r"\bplease ensure that\b", "ensure"),
    (r"\bplease note that\b", "note:"),
    (r"\bkeep in mind that\b", "note:"),
    (r"\bit should be noted that\b", "note:"),
    (r"\bas well as\b", "and"),
    (r"\bin terms of\b", "for"),
    (r"\bwhen it comes to\b", "for"),
    (r"\bon a regular basis\b", "regularly"),
    (r"\bat the end of the day\b", "ultimately"),
    (r"\bthe purpose of this is to\b", "this"),
    (r"\bthe reason for this is\b", "because"),
    (r"\bin the process of\b", "currently"),
    # Prompt-specific reductions
    (r"\byou should\b", ""),
    (r"\byou must\b", "must"),
    (r"\byou need to\b", "must"),
    (r"\byou are expected to\b", "must"),
    (r"\byou will need to\b", "must"),
    (r"\bthe following\b", "these"),
    (r"\bas follows\b", ":"),
    (r"\bstructured as follows\b", "structured:"),
    (r"\bfor example\b", "e.g."),
    (r"\bsuch as\b", "e.g."),
    (r"\bthat is to say\b", "i.e."),
    (r"\bin other words\b", "i.e."),
]

# Redundant instruction verbs at start of bullets (when context is clear)
REDUNDANT_INSTRUCTION_PREFIXES = [
    r"^(\s*[\*\-]\s*)(?:Explain|Describe|Discuss|Elaborate on|Provide details about|Talk about|Go over|Walk through|Cover)\s+",
]

# Redundant section-ending phrases
TRAILING_FILLER = [
    r"\s*---\s*$",
]


def compress_phrases(text: str) -> str:
    """Replace verbose multi-word phrases with concise equivalents."""
    for pattern, replacement in PHRASE_COMPRESSIONS:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


# --- Structural Redesign Engine ---

def _parse_sections(text: str) -> list[dict]:
    """
    Parse markdown text into a list of sections.
    Each section = {level: int, title: str, body: str, children: [], raw_header: str}
    """
    lines = text.split("\n")
    sections = []
    current = {"level": 0, "title": "", "body_lines": [], "raw_header": "", "start": 0}

    for i, line in enumerate(lines):
        header_match = re.match(r"^(#{1,6})\s+(.*)", line)
        if header_match:
            # Flush current section
            if current["title"] or current["body_lines"]:
                current["body"] = "\n".join(current["body_lines"]).strip()
                sections.append(current)
            level = len(header_match.group(1))
            title = header_match.group(2).strip()
            current = {
                "level": level,
                "title": title,
                "body_lines": [],
                "raw_header": line,
                "start": i,
            }
        else:
            current["body_lines"].append(line)

    # Flush last section
    current["body"] = "\n".join(current["body_lines"]).strip()
    sections.append(current)
    return sections


def _rebuild_from_sections(sections: list[dict]) -> str:
    """Reconstruct markdown text from parsed sections."""
    parts = []
    for sec in sections:
        if sec["level"] > 0:
            parts.append("#" * sec["level"] + " " + sec["title"])
        if sec["body"]:
            parts.append(sec["body"])
        parts.append("")  # blank line between sections
    return "\n".join(parts).strip()


def merge_thin_sections(text: str) -> str:
    """
    Merge sections whose body is very short (< 30 chars) into their parent or
    sibling, reducing header overhead.
    A header + near-empty body wastes tokens on structural markup.
    """
    sections = _parse_sections(text)
    if len(sections) <= 2:
        return text

    merged = []
    i = 0
    while i < len(sections):
        sec = sections[i]
        body_len = len(sec["body"].strip())

        # If body is tiny and there's a next section at same or deeper level, merge forward
        if (
            sec["level"] > 0
            and body_len < 30
            and body_len > 0
            and i + 1 < len(sections)
            and sections[i + 1]["level"] >= sec["level"]
        ):
            # Prepend this section's content as a bold label into next section
            next_sec = sections[i + 1]
            prefix = f"**{sec['title']}**: {sec['body']}"
            next_sec["body"] = prefix + "\n" + next_sec["body"]
            i += 1
            continue

        merged.append(sec)
        i += 1

    return _rebuild_from_sections(merged)


def flatten_deep_nesting(text: str) -> str:
    """
    Flatten heading levels deeper than 3 into bold labels within the parent body.
    Deep nesting (####, #####) adds tokens for headers that could be inline labels.
    '#### Foo' + body -> '**Foo**' + body appended to parent.
    """
    sections = _parse_sections(text)
    result = []

    for sec in sections:
        if sec["level"] >= 4:
            # Convert to bold inline label
            if result:
                label = f"\n**{sec['title']}**"
                if sec["body"]:
                    label += "\n" + sec["body"]
                result[-1]["body"] += label
            else:
                # No parent to merge into, keep as ###
                sec["level"] = 3
                result.append(sec)
        else:
            result.append(sec)

    return _rebuild_from_sections(result)


def consolidate_overlapping_sections(text: str) -> str:
    """
    Detect sections with high title similarity and merge them.
    e.g., 'Error Handling & Resilience' and 'Retry mechanisms' under a parent
    that already covers error handling get folded in.
    """
    sections = _parse_sections(text)
    if len(sections) <= 2:
        return text

    def _title_words(title):
        return set(re.findall(r"\w{3,}", title.lower()))

    merged = []
    used = set()

    for i, sec in enumerate(sections):
        if i in used:
            continue

        words_i = _title_words(sec["title"])
        if not words_i:
            merged.append(sec)
            continue

        # Look for later sections at the same level with overlapping titles
        for j in range(i + 1, len(sections)):
            if j in used:
                continue
            if sections[j]["level"] != sec["level"]:
                continue
            words_j = _title_words(sections[j]["title"])
            if not words_j:
                continue
            overlap = words_i & words_j
            # If >50% of the smaller set overlaps, merge
            min_len = min(len(words_i), len(words_j))
            if min_len > 0 and len(overlap) / min_len >= 0.5:
                # Merge j into i
                sec["body"] += f"\n\n**{sections[j]['title']}**\n{sections[j]['body']}"
                used.add(j)

        merged.append(sec)

    return _rebuild_from_sections(merged)


def convert_sparse_bullets_to_inline(text: str) -> str:
    """
    When a bullet list has items that are each a single short phrase,
    convert the list into a single inline sentence.
    '* A\\n* B\\n* C' -> 'A, B, C'
    Only applies to runs of 3+ consecutive short bullet items.
    """
    lines = text.split("\n")
    result = []
    bullet_buffer = []

    def flush():
        if not bullet_buffer:
            return
        contents = []
        for b in bullet_buffer:
            m = re.match(r"^\s*[\*\-]\s*(.*)", b)
            if m:
                contents.append(m.group(1).strip())
        # Only inline if all items are very short single-phrase items
        if len(contents) >= 3 and all(len(c) < 50 and "\n" not in c for c in contents):
            # Check if items are enumerable (no sub-structure)
            if all(not re.match(r"^[\*\-]", c) for c in contents):
                result.append(", ".join(contents))
                bullet_buffer.clear()
                return
        result.extend(bullet_buffer)
        bullet_buffer.clear()

    for line in lines:
        if re.match(r"^\s*[\*\-]\s+\S", line):
            bullet_buffer.append(line)
        else:
            flush()
            result.append(line)
    flush()
    return "\n".join(result)


def compress_repeated_patterns(text: str) -> str:
    """
    Detect repeated structural patterns across sections and compress them.
    e.g., if multiple sections follow the pattern:
      '## X\\n* point1\\n* point2\\n* point3'
    and the bullet points are structurally similar, collapse into a table-like format.
    """
    sections = _parse_sections(text)
    if len(sections) < 3:
        return text

    # Find consecutive same-level sections with similar body structure
    i = 0
    groups = []
    while i < len(sections):
        sec = sections[i]
        if sec["level"] == 0 or not sec["body"]:
            groups.append([sec])
            i += 1
            continue

        # Count bullet points in body
        bullets = re.findall(r"^\s*[\*\-]\s+", sec["body"], re.MULTILINE)
        group = [sec]

        j = i + 1
        while j < len(sections):
            next_sec = sections[j]
            if next_sec["level"] != sec["level"]:
                break
            next_bullets = re.findall(r"^\s*[\*\-]\s+", next_sec["body"], re.MULTILINE)
            # Similar structure = same level + similar bullet count (±2)
            if abs(len(next_bullets) - len(bullets)) <= 2 and len(bullets) >= 2:
                group.append(next_sec)
                j += 1
            else:
                break

        groups.append(group)
        i = j if j > i + 1 else i + 1

    # For groups of 3+ structurally similar sections, compress into a compact format
    result_sections = []
    for group in groups:
        if len(group) >= 3:
            # Convert to compact format: "**Title**: bullet1, bullet2, ..."
            for sec in group:
                bullet_items = re.findall(r"^\s*[\*\-]\s+(.*)", sec["body"], re.MULTILINE)
                non_bullet = re.sub(r"^\s*[\*\-]\s+.*$", "", sec["body"], flags=re.MULTILINE).strip()
                if bullet_items and all(len(b) < 60 for b in bullet_items):
                    sec["body"] = ", ".join(b.strip() for b in bullet_items)
                    if non_bullet:
                        sec["body"] = non_bullet + "\n" + sec["body"]
            result_sections.extend(group)
        else:
            result_sections.extend(group)

    return _rebuild_from_sections(result_sections)


def extract_abbreviation_table(text: str) -> str:
    """
    Find repeated long entity names and introduce abbreviations after first use.
    e.g., 'Service Manager' appears 10 times -> define 'Service Manager (SM)' once,
    then replace subsequent occurrences with 'SM'.
    """
    # Common multi-word entities that appear in technical prompts
    # Find repeated multi-word capitalized phrases (2+ words, 3+ occurrences)
    candidates = re.findall(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b", text)
    freq = {}
    for c in candidates:
        freq[c] = freq.get(c, 0) + 1

    # Only abbreviate phrases that appear 3+ times and are 2+ words
    for phrase, count in sorted(freq.items(), key=lambda x: -x[1]):
        if count < 3:
            continue
        words = phrase.split()
        if len(words) < 2:
            continue

        # Create abbreviation from first letters
        abbrev = "".join(w[0].upper() for w in words)

        # Skip if abbreviation is too short or already defined in text
        if len(abbrev) < 2:
            continue
        if f"({abbrev})" in text:
            # Already has an abbreviation defined, just ensure subsequent uses are short
            pattern = re.compile(r"\b" + re.escape(phrase) + r"\b")
            matches = list(pattern.finditer(text))
            if len(matches) > 1:
                # Replace all but the first occurrence
                for match in reversed(matches[1:]):
                    text = text[:match.start()] + abbrev + text[match.end():]
            continue

        # Define abbreviation at first occurrence, replace rest
        pattern = re.compile(r"\b" + re.escape(phrase) + r"\b")
        matches = list(pattern.finditer(text))
        if len(matches) >= 3:
            # Replace all but first with abbreviation
            for match in reversed(matches[1:]):
                text = text[:match.start()] + abbrev + text[match.end():]
            # Add abbreviation definition at first occurrence
            first = matches[0]
            text = text[:first.end()] + f" ({abbrev})" + text[first.end():]

    return text


def remove_meta_instructions(text: str) -> str:
    """
    Remove meta-instructions that tell the model how to format rather than what to produce.
    These are style directives that consume tokens but don't change output quality.
    e.g., 'Be extremely clear and structured' or 'Use diagrams where useful'
    """
    # Remove entire 'Style Requirements' / 'Formatting' sections
    sections = _parse_sections(text)
    filtered = []
    skip_titles = {"style requirements", "formatting guidelines", "formatting",
                   "output format", "format requirements", "style guide",
                   "style", "formatting instructions"}

    for sec in sections:
        if sec["title"].lower().strip().rstrip(":") in skip_titles:
            continue
        filtered.append(sec)

    return _rebuild_from_sections(filtered)


def collapse_goal_sections(text: str) -> str:
    """
    Collapse 'Goal' / 'Objective' sections into a single-line directive at the top.
    Goal sections are often verbose restatements of what the prompt already asks.
    """
    sections = _parse_sections(text)
    goal_titles = {"goal", "goals", "objective", "objectives", "purpose",
                   "desired output", "expected output", "final output"}

    goal_parts = []
    non_goal = []

    for sec in sections:
        if sec["title"].lower().strip().rstrip(":") in goal_titles:
            # Extract the core goal text, stripping formatting
            body = re.sub(r"[\*\#\>]+", "", sec["body"]).strip()
            body = re.sub(r"\s+", " ", body)
            if body:
                goal_parts.append(body)
        else:
            non_goal.append(sec)

    if goal_parts and non_goal:
        # Prepend as a compact directive
        goal_line = "**Goal**: " + "; ".join(goal_parts)
        if non_goal[0]["level"] == 0:
            non_goal[0]["body"] = goal_line + "\n\n" + non_goal[0]["body"]
        else:
            non_goal.insert(0, {"level": 0, "title": "", "body": goal_line, "raw_header": "", "start": 0})

    return _rebuild_from_sections(non_goal) if goal_parts else text


def inline_single_child_sections(text: str) -> str:
    """
    When a parent section has only one child section, merge the child into the parent.
    '## Foo\\n### Bar\\nbody' -> '## Foo: Bar\\nbody'
    This removes a level of nesting and saves the child header tokens.
    """
    sections = _parse_sections(text)
    if len(sections) < 2:
        return text

    result = []
    skip = set()

    for i, sec in enumerate(sections):
        if i in skip:
            continue

        # Check if this section has exactly one child
        if sec["level"] > 0 and i + 1 < len(sections):
            child = sections[i + 1]
            if child["level"] == sec["level"] + 1:
                # Check there's no second child at that level
                has_second_child = False
                for j in range(i + 2, len(sections)):
                    if sections[j]["level"] <= sec["level"]:
                        break
                    if sections[j]["level"] == child["level"]:
                        has_second_child = True
                        break

                if not has_second_child:
                    # Merge child into parent
                    sec["title"] = sec["title"] + ": " + child["title"]
                    combined_body = sec["body"]
                    if combined_body and child["body"]:
                        combined_body += "\n" + child["body"]
                    elif child["body"]:
                        combined_body = child["body"]
                    sec["body"] = combined_body
                    skip.add(i + 1)

        result.append(sec)

    return _rebuild_from_sections(result)


def restructure_prompt(text: str, options: dict | None = None) -> str:
    """
    Apply structural redesign pipeline to reshape the prompt for fewer tokens.

    Pipeline:
    1. Flatten deep nesting (#### -> bold labels)
    2. Inline single-child sections
    3. Merge thin/near-empty sections
    4. Consolidate overlapping section titles
    5. Compress repeated structural patterns
    6. Extract abbreviation table for repeated entities
    7. Convert sparse bullet lists to inline
    8. Remove meta/style instruction sections
    9. Collapse goal sections into top directive
    """
    if options is None:
        options = {}

    steps = [
        ("flatten_nesting", flatten_deep_nesting),
        ("inline_single_child", inline_single_child_sections),
        ("merge_thin", merge_thin_sections),
        ("consolidate_overlap", consolidate_overlapping_sections),
        ("compress_patterns", compress_repeated_patterns),
        ("abbreviations", extract_abbreviation_table),
        ("sparse_to_inline", convert_sparse_bullets_to_inline),
        ("remove_meta", remove_meta_instructions),
        ("collapse_goals", collapse_goal_sections),
    ]

    for name, fn in steps:
        if options.get(name, True):
            text = fn(text)

    return text


# --- Phase 3: Semantic Compression Engine ---

# Articles/determiners that can be dropped in prompt context
_DROPPABLE_ARTICLES = re.compile(
    r"\b(?:the|a|an)\s+(?=[a-z])", re.IGNORECASE
)

# Copula + participle patterns: "is used to" -> "used to", "are managed by" -> "managed by"
_COPULA_PATTERNS = [
    (re.compile(r"\b(?:is|are|was|were)\s+(used|managed|controlled|handled|stored|defined|configured|driven|based|built|tracked|created|maintained|provided|designed|organized|structured|performed|executed|processed|retrieved|constructed|supported)\b", re.IGNORECASE), r"\1"),
    # "it is X" / "this is X" -> "X" (when X is a descriptor)
    (re.compile(r"\b(?:it|this)\s+is\s+(?:a|an|the)\s+", re.IGNORECASE), ""),
    # "there is/are" existential
    (re.compile(r"\bthere\s+(?:is|are)\s+", re.IGNORECASE), ""),
]

# Passive to compact: "data is fetched by X" patterns
_PASSIVE_REDUCTIONS = [
    (re.compile(r"\b(\w+)\s+(?:is|are)\s+(\w+ed)\s+by\s+(\w+)", re.IGNORECASE), r"\3 \2 \1"),
    # "is responsible for" -> "handles"
    (re.compile(r"\b(?:is|are)\s+responsible\s+for\b", re.IGNORECASE), "handles"),
    # "is in charge of" -> "manages"
    (re.compile(r"\b(?:is|are)\s+in\s+charge\s+of\b", re.IGNORECASE), "manages"),
]

# Flow notation: "X sends data to Y" -> "X→Y"
_FLOW_PATTERNS = [
    (re.compile(r"\b(\w+)\s+sends?\s+(?:data\s+)?to\s+(\w+)\b"), r"\1→\2"),
    (re.compile(r"\b(\w+)\s+pushes?\s+(?:data\s+)?to\s+(\w+)\b"), r"\1→\2"),
    (re.compile(r"\b(\w+)\s+posts?\s+(?:data\s+)?to\s+(\w+)\b"), r"\1→\2"),
    (re.compile(r"\b(\w+)\s+forwards?\s+(?:data\s+)?to\s+(\w+)\b"), r"\1→\2"),
    (re.compile(r"\b(\w+)\s+syncs?\s+(?:data\s+)?(?:to|with)\s+(\w+)\b"), r"\1↔\2"),
    (re.compile(r"\bfrom\s+(\w+)\s+to\s+(\w+)\b"), r"\1→\2"),
]

# Redundant qualifiers that add no meaning in technical context
_REDUNDANT_QUALIFIERS = [
    (re.compile(r"\b(?:specific|particular|individual|given|certain)\s+", re.IGNORECASE), ""),
    (re.compile(r"\b(?:appropriate|relevant|corresponding|respective|associated)\s+", re.IGNORECASE), ""),
    (re.compile(r"\b(?:entire|whole|complete|full)\s+(?=system|pipeline|flow|process)", re.IGNORECASE), ""),
    (re.compile(r"\b(?:properly|correctly|successfully|effectively|efficiently)\s+", re.IGNORECASE), ""),
    (re.compile(r"\b(?:different|various|multiple)\s+(?=types?|kinds?|forms?|ways?)\b", re.IGNORECASE), ""),
]

# Verbose connector phrases between clauses
_VERBOSE_CONNECTORS = [
    (re.compile(r",\s*which\s+(?:is|are|was|were)\s+(?:used\s+)?(?:to|for)\s+", re.IGNORECASE), " → "),
    (re.compile(r",\s*which\s+(?:allows?|enables?|permits?)\s+", re.IGNORECASE), " enabling "),
    (re.compile(r"\s+in\s+order\s+to\s+(?:be\s+able\s+to\s+)?", re.IGNORECASE), " to "),
    (re.compile(r"\s+so\s+that\s+(?:it|they|we|you)\s+can\s+", re.IGNORECASE), " to "),
]


def strip_articles(text: str) -> str:
    """
    Remove articles (the/a/an) before common nouns in prompt text.
    Preserves them in quoted strings and code blocks.
    """
    lines = text.split("\n")
    result = []
    in_code_block = False
    for line in lines:
        if line.strip().startswith("```"):
            in_code_block = not in_code_block
        if in_code_block or line.strip().startswith("`"):
            result.append(line)
            continue
        # Don't strip from quoted text
        parts = re.split(r'(".*?")', line)
        processed = []
        for i, part in enumerate(parts):
            if i % 2 == 0:  # Not inside quotes
                part = _DROPPABLE_ARTICLES.sub("", part)
            processed.append(part)
        result.append("".join(processed))
    return "\n".join(result)


def reduce_copulas(text: str) -> str:
    """Remove unnecessary copula verbs (is/are/was/were + participle)."""
    for pattern, repl in _COPULA_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def reduce_passive_voice(text: str) -> str:
    """Convert passive constructions to active/compact form."""
    for pattern, repl in _PASSIVE_REDUCTIONS:
        text = pattern.sub(repl, text)
    return text


def apply_flow_notation(text: str) -> str:
    """Convert verbose data flow descriptions to arrow notation."""
    for pattern, repl in _FLOW_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def strip_redundant_qualifiers(text: str) -> str:
    """Remove adjectives/adverbs that add no information in technical context."""
    for pattern, repl in _REDUNDANT_QUALIFIERS:
        text = pattern.sub(repl, text)
    return text


def compress_connectors(text: str) -> str:
    """Replace verbose clause connectors with compact equivalents."""
    for pattern, repl in _VERBOSE_CONNECTORS:
        text = pattern.sub(repl, text)
    return text


def compress_header_body_restatement(text: str) -> str:
    """
    Remove sentences in a section body that simply restate the section header.
    e.g., '## Error Handling\\nThis section covers error handling.' -> '## Error Handling'
    """
    sections = _parse_sections(text)
    for sec in sections:
        if not sec["title"] or not sec["body"]:
            continue
        title_words = set(re.findall(r"\w{3,}", sec["title"].lower()))
        if len(title_words) < 2:
            continue

        lines = sec["body"].split("\n")
        filtered = []
        for line in lines:
            stripped = line.strip()
            if not stripped:
                filtered.append(line)
                continue
            # Check if this line is just restating the header
            line_words = set(re.findall(r"\w{3,}", stripped.lower()))
            if line_words and len(title_words) >= 2:
                overlap = title_words & line_words
                # If >60% of the line's content words match the title, it's a restatement
                if len(line_words) > 0 and len(overlap) / len(line_words) > 0.6:
                    # Also check it's not a bullet point with useful sub-items
                    if not re.match(r"^\s*[\*\-]", stripped):
                        continue  # Skip this restatement line
            filtered.append(line)
        sec["body"] = "\n".join(filtered).strip()

    return _rebuild_from_sections(sections)


def compress_parallel_structures(text: str) -> str:
    """
    Detect parallel 'X for Y' / 'X via Y' / 'X using Y' patterns in bullet lists
    and compress into tabular shorthand.
    e.g.:
      '* Fetch data via Tanium API'
      '* Fetch data via Argos API'
    -> '* Fetch data via: Tanium API, Argos API'
    """
    lines = text.split("\n")
    result = []
    bullet_buffer = []

    def flush():
        if len(bullet_buffer) < 2:
            result.extend(bullet_buffer)
            bullet_buffer.clear()
            return

        # Extract bullet content
        contents = []
        indent = ""
        for b in bullet_buffer:
            m = re.match(r"^(\s*[\*\-]\s*)(.*)", b)
            if m:
                indent = m.group(1)
                contents.append(m.group(2).strip())

        if len(contents) < 2:
            result.extend(bullet_buffer)
            bullet_buffer.clear()
            return

        # Find common prefix among bullet contents
        # Split each content into words and find longest common prefix
        word_lists = [c.split() for c in contents]
        min_len = min(len(wl) for wl in word_lists)

        common_prefix_len = 0
        for i in range(min_len):
            if all(wl[i].lower() == word_lists[0][i].lower() for wl in word_lists):
                common_prefix_len = i + 1
            else:
                break

        # Need at least 2 common prefix words and varying suffixes
        if common_prefix_len >= 2:
            prefix = " ".join(word_lists[0][:common_prefix_len])
            suffixes = []
            for wl in word_lists:
                suffix = " ".join(wl[common_prefix_len:]).strip()
                if suffix:
                    suffixes.append(suffix)

            if suffixes and all(len(s) < 40 for s in suffixes):
                result.append(f"{indent}{prefix}: {', '.join(suffixes)}")
                bullet_buffer.clear()
                return

        result.extend(bullet_buffer)
        bullet_buffer.clear()

    for line in lines:
        if re.match(r"^\s*[\*\-]\s+\S", line):
            bullet_buffer.append(line)
        else:
            flush()
            result.append(line)
    flush()
    return "\n".join(result)


def deduplicate_semantic_content(text: str) -> str:
    """
    Find bullet points or short paragraphs that express the same concept
    (high word overlap) across different sections and remove duplicates.
    Keeps the first occurrence.
    """
    lines = text.split("\n")
    seen_concepts = []
    result = []

    def _concept_fingerprint(line: str) -> set[str] | None:
        """Extract content words as a set for similarity comparison."""
        stripped = re.sub(r"^\s*[\*\-#]+\s*", "", line).strip()
        if len(stripped) < 15:
            return None
        words = set(re.findall(r"\w{3,}", stripped.lower()))
        if len(words) < 3:
            return None
        return words

    for line in lines:
        fp = _concept_fingerprint(line)
        if fp is None:
            result.append(line)
            continue

        # Check against seen concepts
        is_dup = False
        for seen_fp in seen_concepts:
            overlap = fp & seen_fp
            min_size = min(len(fp), len(seen_fp))
            if min_size > 0 and len(overlap) / min_size >= 0.75:
                is_dup = True
                break

        if is_dup:
            continue  # Skip duplicate concept
        seen_concepts.append(fp)
        result.append(line)

    return "\n".join(result)


def telegraphic_compress(text: str) -> str:
    """
    Convert sentences into telegraphic style by removing grammatical glue
    that's inferrable from context. Applied only to bullet points and short lines.
    - 'The system uses chunking to process large datasets' -> 'System uses chunking for large datasets'
    - 'This handles the authentication flow' -> 'Handles authentication flow'
    """
    lines = text.split("\n")
    result = []

    for line in lines:
        stripped = line.strip()
        # Only apply to bullets and short descriptive lines
        is_bullet = bool(re.match(r"^\s*[\*\-]\s+", stripped))
        is_short = len(stripped) < 120

        if not (is_bullet or is_short) or stripped.startswith("#") or stripped.startswith("```"):
            result.append(line)
            continue

        # Remove leading "This/The/It" subjects when the context makes them clear
        line = re.sub(r"^(\s*[\*\-]\s+)(?:This|It|The system|The framework|The tool)\s+", r"\1", line, flags=re.IGNORECASE)

        # "in order to X" -> "to X" (catch any remaining)
        line = re.sub(r"\s+in\s+order\s+to\s+", " to ", line, flags=re.IGNORECASE)

        # "is/are used to" -> "for"
        line = re.sub(r"\s+(?:is|are)\s+used\s+to\s+", " for ", line, flags=re.IGNORECASE)

        # "is/are responsible for" -> ":"
        line = re.sub(r"\s+(?:is|are)\s+responsible\s+for\s+", ": ", line, flags=re.IGNORECASE)

        # Remove "that" as a conjunction when between verb and clause
        line = re.sub(r"\b(ensure|verify|check|note|show|indicate|confirm|mean|suggest)\s+that\s+", r"\1 ", line, flags=re.IGNORECASE)

        # "of the" -> "of" when followed by a noun
        line = re.sub(r"\bof\s+the\s+", "of ", line, flags=re.IGNORECASE)

        # "on the" -> "on" (contextually safe in bullets)
        line = re.sub(r"\bon\s+the\s+(?=\w)", "on ", line, flags=re.IGNORECASE)

        result.append(line)

    return "\n".join(result)


def compress_semantically(text: str, options: dict | None = None) -> str:
    """
    Apply semantic compression pipeline (Phase 3).

    Transforms content into denser forms while preserving meaning:
    1. Strip articles (the/a/an)
    2. Reduce copula verbs (is/are + participle)
    3. Reduce passive voice to active
    4. Apply flow notation (→/↔)
    5. Strip redundant qualifiers
    6. Compress verbose connectors
    7. Remove header-body restatements
    8. Compress parallel structures
    9. Deduplicate semantic content across sections
    10. Telegraphic compression on bullets/short lines
    """
    if options is None:
        options = {}

    steps = [
        ("strip_articles", strip_articles),
        ("reduce_copulas", reduce_copulas),
        ("reduce_passive", reduce_passive_voice),
        ("flow_notation", apply_flow_notation),
        ("strip_qualifiers", strip_redundant_qualifiers),
        ("compress_connectors", compress_connectors),
        ("header_restatement", compress_header_body_restatement),
        ("parallel_compress", compress_parallel_structures),
        ("semantic_dedup", deduplicate_semantic_content),
        ("telegraphic", telegraphic_compress),
    ]

    for name, fn in steps:
        if options.get(name, True):
            text = fn(text)

    return text


def remove_filler_words(text: str) -> str:
    """Remove standalone filler/hedge words that add no semantic value."""
    for filler in sorted(FILLER_WORDS, key=len, reverse=True):
        pattern = r"\b" + re.escape(filler) + r"\b\s*"
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)
    return text


def simplify_markdown_headers(text: str) -> str:
    """Reduce header verbosity: collapse multi-level numbering, remove excess '#'."""
    # Convert "# 1. Title" -> "## Title" (keep one level of heading)
    text = re.sub(r"^(#{1,2})\s*\d+\.\d*\s*", r"\1 ", text, flags=re.MULTILINE)
    # Remove excessive heading depth markers when content is short
    text = re.sub(r"^#{4,6}\s+", "### ", text, flags=re.MULTILINE)
    return text


def collapse_blank_lines(text: str) -> str:
    """Reduce multiple consecutive blank lines to one."""
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def remove_horizontal_rules(text: str) -> str:
    """Remove standalone --- horizontal rules (pure formatting, no semantic value)."""
    text = re.sub(r"^\s*---\s*$", "", text, flags=re.MULTILINE)
    return text


def compact_bullet_lists(text: str) -> str:
    """Merge single-word bullet items on the same topic into comma-separated lists."""
    lines = text.split("\n")
    result = []
    bullet_buffer = []

    def flush_bullets():
        if not bullet_buffer:
            return
        # Only compact if all items are short (< 40 chars after bullet marker)
        contents = []
        for b in bullet_buffer:
            match = re.match(r"^\s*[\*\-]\s*(.*)", b)
            if match:
                contents.append(match.group(1).strip())
        if len(contents) >= 3 and all(len(c) < 40 for c in contents):
            result.append("* " + ", ".join(contents))
        else:
            result.extend(bullet_buffer)
        bullet_buffer.clear()

    for line in lines:
        if re.match(r"^\s*[\*\-]\s+\S", line):
            bullet_buffer.append(line)
        else:
            flush_bullets()
            result.append(line)

    flush_bullets()
    return "\n".join(result)


def deduplicate_lines(text: str) -> str:
    """Remove exact duplicate lines (keeping first occurrence), preserving order."""
    seen = set()
    lines = text.split("\n")
    result = []
    for line in lines:
        stripped = line.strip()
        if stripped == "" or stripped not in seen:
            seen.add(stripped)
            result.append(line)
    return "\n".join(result)


def strip_redundant_instruction_verbs(text: str) -> str:
    """Remove redundant 'Explain', 'Describe' prefixes from bullet points."""
    for pattern in REDUNDANT_INSTRUCTION_PREFIXES:
        text = re.sub(pattern, r"\1", text, flags=re.MULTILINE | re.IGNORECASE)
    return text


def remove_emoji(text: str) -> str:
    """Remove emoji characters that waste tokens."""
    emoji_pattern = re.compile(
        "["
        "\U0001F600-\U0001F64F"  # emoticons
        "\U0001F300-\U0001F5FF"  # symbols & pictographs
        "\U0001F680-\U0001F6FF"  # transport & map symbols
        "\U0001F1E0-\U0001F1FF"  # flags
        "\U00002702-\U000027B0"
        "\U000024C2-\U0001F251"
        "\U0001f926-\U0001f937"
        "\U00010000-\U0010ffff"
        "\u200d"
        "\u2640-\u2642"
        "\ufe0f"
        "]+",
        flags=re.UNICODE,
    )
    return emoji_pattern.sub("", text)


def normalize_whitespace(text: str) -> str:
    """Collapse multiple spaces within lines to single space."""
    text = re.sub(r"[ \t]{2,}", " ", text)
    # Remove trailing whitespace per line
    text = re.sub(r"[ \t]+$", "", text, flags=re.MULTILINE)
    # Remove leading blank lines
    text = text.lstrip("\n")
    return text


def shorten_repeated_structures(text: str) -> str:
    """Detect and collapse near-duplicate paragraph patterns."""
    lines = text.split("\n")
    result = []
    prev_structure = None
    for line in lines:
        # Create a structural fingerprint (lowercase, no punctuation, trimmed)
        fingerprint = re.sub(r"[^\w\s]", "", line.lower()).strip()
        if fingerprint and fingerprint == prev_structure:
            continue  # Skip structurally identical consecutive line
        prev_structure = fingerprint if fingerprint else prev_structure
        result.append(line)
    return "\n".join(result)


def semantic_prune(text: str, options: dict | None = None) -> str:
    """
    Apply semantic pruning + structural redesign pipeline.

    Phase 1 — Semantic pruning (word/phrase level):
      Phrase compression, filler removal, instruction verb stripping,
      markdown simplification, HR removal, bullet compaction,
      deduplication, repeated structure collapse, emoji removal,
      whitespace normalization, blank line collapse.

    Phase 2 — Structural redesign (section/document level):
      Deep nesting flattening, single-child inlining, thin section merging,
      overlapping section consolidation, repeated pattern compression,
      abbreviation extraction, sparse-to-inline bullets, meta-instruction
      removal, goal section collapse.
    """
    if options is None:
        options = {}

    # Phase 1: word/phrase-level pruning
    prune_steps = [
        ("compress_phrases", compress_phrases),
        ("remove_filler", remove_filler_words),
        ("strip_instructions", strip_redundant_instruction_verbs),
        ("simplify_headers", simplify_markdown_headers),
        ("remove_hr", remove_horizontal_rules),
        ("compact_bullets", compact_bullet_lists),
        ("deduplicate", deduplicate_lines),
        ("collapse_repeats", shorten_repeated_structures),
        ("remove_emoji", remove_emoji),
        ("normalize_ws", normalize_whitespace),
        ("collapse_blanks", collapse_blank_lines),
    ]

    for name, fn in prune_steps:
        if options.get(name, True):
            text = fn(text)

    # Phase 2: structural redesign (enabled by default)
    if options.get("structural_redesign", True):
        text = restructure_prompt(text, options)
        text = normalize_whitespace(text)
        text = collapse_blank_lines(text)

    # Phase 3: semantic compression (enabled by default)
    if options.get("semantic_compression", True):
        text = compress_semantically(text, options)
        text = normalize_whitespace(text)
        text = collapse_blank_lines(text)

    return text


def estimate_tokens(text: str) -> int:
    """
    Better no-dependency token estimate.

    Approximates GPT-style tokenization by counting:
    - common words
    - dense consonant strings
    - numbers
    - punctuation / symbols
    - markdown/code markers
    """
    if not text.strip():
        return 0

    # Split into words, numbers, punctuation, symbols
    pieces = re.findall(
        r"[A-Za-z]+|\d+|[^\w\s]",
        text,
        flags=re.UNICODE
    )

    tokens = 0

    for p in pieces:
        if re.fullmatch(r"[A-Za-z]+", p):
            length = len(p)

            # Natural words tokenize better
            vowel_count = len(re.findall(r"[aeiouAEIOU]", p))
            vowel_ratio = vowel_count / max(1, length)

            if length <= 4:
                tokens += 1
            elif vowel_ratio < 0.22:
                # compressed strings like Cntrllrlyr, rchtctr
                tokens += max(1, round(length / 3))
            elif length <= 8:
                tokens += 1
            elif length <= 14:
                tokens += 2
            else:
                tokens += max(2, round(length / 6))

        elif p.isdigit():
            tokens += max(1, round(len(p) / 3))

        else:
            # punctuation, markdown, arrows, emoji fragments, symbols
            tokens += 1

    return max(1, tokens)


# --- GUI ---

def _get_options() -> dict:
    """Read GUI toggle states into options dict."""
    return {
        "structural_redesign": restructure_var.get(),
        "semantic_compression": compression_var.get(),
    }


def _run_pruning(content: str):
    """Run the pruning pipeline and update the GUI."""
    options = _get_options()
    original_tokens = estimate_tokens(content)

    # Run phase 1 only first for comparison
    phase1_only = semantic_prune(content, {**options, "structural_redesign": False})
    phase1_tokens = estimate_tokens(phase1_only)

    result = semantic_prune(content, options)
    pruned_tokens = estimate_tokens(result)
    reduction = ((original_tokens - pruned_tokens) / original_tokens) * 100 if original_tokens else 0

    output_text.delete("1.0", tk.END)
    output_text.insert(tk.END, result)

    # Also measure after phase 2 only (no phase 3)
    phase2_only = semantic_prune(content, {**options, "semantic_compression": False})
    phase2_tokens = estimate_tokens(phase2_only)

    parts = [f"Original: ~{original_tokens} tok"]
    parts.append(f"Phase1 (prune): ~{phase1_tokens} tok")
    if options.get("structural_redesign"):
        parts.append(f"Phase2 (restructure): ~{phase2_tokens} tok")
    if options.get("semantic_compression"):
        parts.append(f"Phase3 (compress): ~{pruned_tokens} tok")
    parts.append(f"Saved: {reduction:.1f}%")
    stats_label.config(text=" | ".join(parts))


def load_file():
    path = filedialog.askopenfilename(
        filetypes=[("Text files", "*.txt"), ("Markdown", "*.md"), ("All files", "*.*")]
    )
    if not path:
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    _run_pruning(content)


def paste_and_prune():
    try:
        content = root.clipboard_get()
    except tk.TclError:
        messagebox.showinfo("Info", "Clipboard is empty.")
        return
    _run_pruning(content)


def copy_to_clipboard():
    content = output_text.get("1.0", tk.END).strip()
    if not content:
        messagebox.showinfo("Info", "Nothing to copy.")
        return
    root.clipboard_clear()
    root.clipboard_append(content)
    messagebox.showinfo("Copied", "Pruned text copied to clipboard.")


def save_file():
    content = output_text.get("1.0", tk.END).strip()
    if not content:
        messagebox.showinfo("Info", "Nothing to save.")
        return
    path = filedialog.asksaveasfilename(
        defaultextension=".txt",
        filetypes=[("Text files", "*.txt"), ("Markdown", "*.md"), ("All files", "*.*")],
    )
    if not path:
        return
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    messagebox.showinfo("Saved", f"Saved to {path}")


root = tk.Tk()
root.title("Semantic Prompt Pruner")
root.geometry("800x550")

stats_label = tk.Label(root, text="Load a file or paste from clipboard to begin.", anchor=tk.W)
stats_label.pack(fill=tk.X, padx=10, pady=(10, 0))

options_frame = tk.Frame(root)
options_frame.pack(fill=tk.X, padx=10, pady=(5, 0))

restructure_var = tk.BooleanVar(value=True)
restructure_cb = tk.Checkbutton(
    options_frame, text="Phase 2: Structural redesign (section merging, abbreviations, nesting reduction)",
    variable=restructure_var,
)
restructure_cb.pack(anchor=tk.W)

compression_var = tk.BooleanVar(value=True)
compression_cb = tk.Checkbutton(
    options_frame, text="Phase 3: Semantic compression (articles, copulas, flow notation, dedup)",
    variable=compression_var,
)
compression_cb.pack(anchor=tk.W)

btn_frame = tk.Frame(root)
btn_frame.pack(pady=10)

load_btn = tk.Button(btn_frame, text="Load File", command=load_file, width=15)
load_btn.pack(side=tk.LEFT, padx=5)

paste_btn = tk.Button(btn_frame, text="Paste & Prune", command=paste_and_prune, width=15)
paste_btn.pack(side=tk.LEFT, padx=5)

copy_btn = tk.Button(btn_frame, text="Copy Result", command=copy_to_clipboard, width=15)
copy_btn.pack(side=tk.LEFT, padx=5)

save_btn = tk.Button(btn_frame, text="Save As...", command=save_file, width=15)
save_btn.pack(side=tk.LEFT, padx=5)

output_text = tk.Text(root, wrap=tk.WORD)
output_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

root.mainloop()
