"""Deterministic, explainable Phase 5 Text & Context Notes forensic engine.

Performs read-only structural, Unicode, statistical, pattern, and provenance analysis
on bounded UTF-8 plain text without shell execution, network requests, or claims
of authorship, deception, fabrication, or AI generation.
"""

from __future__ import annotations

import datetime
import math
import re
import time
import unicodedata
import uuid
from collections import Counter
from typing import Any
from urllib.parse import urlsplit

from app.models.schemas import (
    ControlAndWhitespaceAnalysis,
    ExtractedTimestampPattern,
    ExtractedUrlPattern,
    LanguageIdentificationStatus,
    RepeatedPhraseItem,
    ScriptDistributionItem,
    StructuralConsistencyAnalysis,
    TextAnalyzeResponse,
    TextForensicAssessment,
    TextMethodologyEntry,
    TextProvenance,
    TextServerProcessingMetadata,
    TextStatistics,
    TextUserSuppliedMetadata,
    TimestampExtractionAnalysis,
    UnicodeAnalysis,
    UnicodeFindingItem,
    UrlDomainExtractionAnalysis,
)
from app.services.hashing import compute_sha256
from app.services.text_validation import ValidatedTextInput

MAX_FINDINGS = 50
MAX_MATCHES = 50

ZERO_WIDTH_CODEPOINTS: dict[int, str] = {
    0x200B: "ZERO WIDTH SPACE",
    0x200C: "ZERO WIDTH NON-JOINER",
    0x200D: "ZERO WIDTH JOINER",
    0x2060: "WORD JOINER",
    0xFEFF: "ZERO WIDTH NO-BREAK SPACE (MID-TEXT BOM)",
    0x034F: "COMBINING GRAPHEME JOINER",
    0x00AD: "SOFT HYPHEN",
    0x180E: "MONGOLIAN VOWEL SEPARATOR",
    0x061C: "ARABIC LETTER MARK",
}

BIDI_CONTROL_CODEPOINTS: set[int] = {
    0x200E,
    0x200F,
    0x202A,
    0x202B,
    0x202C,
    0x202D,
    0x202E,
    0x2066,
    0x2067,
    0x2068,
    0x2069,
}

NON_STANDARD_SPACES: set[int] = {
    0x00A0,
    0x1680,
    0x2000,
    0x2001,
    0x2002,
    0x2003,
    0x2004,
    0x2005,
    0x2006,
    0x2007,
    0x2008,
    0x2009,
    0x200A,
    0x202F,
    0x205F,
    0x3000,
}

UNICODE_LINE_SEPARATORS: set[str] = {"\u2028", "\u2029", "\u0085"}

WORD_RE = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*", re.UNICODE)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

ISO8601_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"
)
WRITTEN_DATE_RE = re.compile(
    r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2}(?:,\s*\d{4})?\b|\b\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{4}\b",
    re.IGNORECASE,
)
NUMERIC_DATE_RE = re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b")
TIME_OF_DAY_RE = re.compile(r"\b(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?(?:\s?(?:AM|PM))?\b", re.IGNORECASE)
TZ_TOKEN_RE = re.compile(r"\b(?:UTC|GMT|EST|EDT|CST|CDT|MST|MDT|PST|PDT|IST|CET|CEST|BST|JST)\b")

URL_RE = re.compile(r"\bhttps?://[^\s<>'\"()\[\]{}]+", re.IGNORECASE)
DOMAIN_RE = re.compile(
    r"\b(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:com|org|net|edu|gov|io|co|uk|de|fr|in|jp|au|ca|info|biz|me|ai|app|dev|xyz|onion|xn--[a-z0-9]{2,59})\b",
    re.IGNORECASE,
)

SCRIPT_PREFIXES = (
    "LATIN",
    "CYRILLIC",
    "GREEK",
    "ARABIC",
    "HEBREW",
    "DEVANAGARI",
    "HAN",
    "CJK",
    "HIRAGANA",
    "KATAKANA",
    "HANGUL",
    "THAI",
    "BENGALI",
    "TAMIL",
)


def _safe_excerpt(text: str, offset: int, radius: int = 16) -> str:
    start = max(0, offset - radius)
    end = min(len(text), offset + radius + 1)
    snippet = text[start:end].replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return snippet


def _char_script(ch: str) -> str | None:
    if not ch.isalpha():
        return None
    name = unicodedata.name(ch, "")
    for prefix in SCRIPT_PREFIXES:
        if name.startswith(prefix):
            return "CJK" if prefix in {"HAN", "CJK"} else prefix.title()
    return name.split(" ", 1)[0].title() if name else "Unknown"


def compute_text_statistics(text: str, normalized_nfc: str) -> TextStatistics:
    """Compute deterministic character, word, sentence, and paragraph counts."""
    words = WORD_RE.findall(text)
    word_count = len(words)
    lowered_words = [w.lower() for w in words]
    unique_word_count = len(set(lowered_words))

    non_ws_chars = sum(1 for c in text if not c.isspace())
    sentences = [s for s in SENTENCE_SPLIT_RE.split(text.strip()) if s.strip()]
    sentence_count = len(sentences)
    paragraphs = [p for p in re.split(r"\n\s*\n+", text.strip()) if p.strip()]
    paragraph_count = len(paragraphs)
    lines = text.splitlines() if text else []
    line_count = max(1, len(lines)) if text else 0

    avg_word_len = round(sum(len(w) for w in words) / word_count, 2) if word_count else 0.0
    avg_words_sent = round(word_count / sentence_count, 2) if sentence_count else 0.0
    ttr = round(unique_word_count / word_count, 4) if word_count else 0.0

    return TextStatistics(
        character_count=len(text),
        character_count_no_whitespace=non_ws_chars,
        normalized_character_count=len(normalized_nfc),
        word_count=word_count,
        unique_word_count=unique_word_count,
        sentence_count=sentence_count,
        paragraph_count=paragraph_count,
        line_count=line_count,
        average_word_length=avg_word_len,
        average_words_per_sentence=avg_words_sent,
        lexical_diversity_ttr=ttr,
    )


def analyze_unicode_characteristics(text: str) -> tuple[UnicodeAnalysis, str]:
    """Inspect normalization state, invisible/BiDi chars, mixed scripts, and script share."""
    nfc_text = unicodedata.normalize("NFC", text)
    nfkc_text = unicodedata.normalize("NFKC", text)

    is_nfc = text == nfc_text
    is_nfkc = text == nfkc_text
    nfc_delta = abs(len(text) - len(nfc_text)) + sum(1 for a, b in zip(text, nfc_text) if a != b)
    nfkc_delta = abs(len(text) - len(nfkc_text)) + sum(1 for a, b in zip(text, nfkc_text) if a != b)

    findings: list[UnicodeFindingItem] = []
    invisible_count = 0
    bidi_count = 0
    script_counter: Counter[str] = Counter()

    for idx, ch in enumerate(text):
        cp = ord(ch)
        cat = unicodedata.category(ch)
        uname = unicodedata.name(ch, f"UNNAMED U+{cp:04X}")

        script = _char_script(ch)
        if script:
            script_counter[script] += 1

        if cp in BIDI_CONTROL_CODEPOINTS:
            bidi_count += 1
            if len(findings) < MAX_FINDINGS:
                findings.append(
                    UnicodeFindingItem(
                        category="bidi_control",
                        codepoint=f"U+{cp:04X}",
                        unicode_name=uname,
                        offset=idx,
                        excerpt=_safe_excerpt(text, idx),
                        explanation="Bidirectional control character alters visual text ordering relative to logical byte order.",
                    )
                )
        elif cp in ZERO_WIDTH_CODEPOINTS or (0xE0000 <= cp <= 0xE007F):
            invisible_count += 1
            if len(findings) < MAX_FINDINGS:
                findings.append(
                    UnicodeFindingItem(
                        category="zero_width",
                        codepoint=f"U+{cp:04X}",
                        unicode_name=ZERO_WIDTH_CODEPOINTS.get(cp, uname),
                        offset=idx,
                        excerpt=_safe_excerpt(text, idx),
                        explanation="Zero-width or tag codepoint occupies no visible width while modifying string bytes and hashes.",
                    )
                )
        elif cat == "Cf":
            invisible_count += 1
            if len(findings) < MAX_FINDINGS:
                findings.append(
                    UnicodeFindingItem(
                        category="format_char",
                        codepoint=f"U+{cp:04X}",
                        unicode_name=uname,
                        offset=idx,
                        excerpt=_safe_excerpt(text, idx),
                        explanation="Unicode Format (Cf) codepoint affects layout or invisible behavior without direct glyph rendering.",
                    )
                )
        elif unicodedata.normalize("NFKC", ch) != ch:
            if len(findings) < MAX_FINDINGS:
                findings.append(
                    UnicodeFindingItem(
                        category="nfkc_compatibility_variant",
                        codepoint=f"U+{cp:04X}",
                        unicode_name=uname,
                        offset=idx,
                        excerpt=_safe_excerpt(text, idx),
                        explanation="Compatibility Unicode glyph (e.g., fullwidth, styled, or ligature) differs from canonical ASCII/NFKC form.",
                    )
                )

    mixed_script_count = 0
    for match in WORD_RE.finditer(text):
        token = match.group(0)
        scripts_in_token = {_char_script(c) for c in token if c.isalpha()} - {None}
        if len(scripts_in_token) > 1:
            mixed_script_count += 1
            if len(findings) < MAX_FINDINGS:
                findings.append(
                    UnicodeFindingItem(
                        category="mixed_script_token",
                        codepoint="MULTI",
                        unicode_name=", ".join(sorted(scripts_in_token)),
                        offset=match.start(),
                        excerpt=token[:32],
                        explanation=f"Single token combines distinct Unicode scripts ({', '.join(sorted(scripts_in_token))}), a possible homoglyph indicator.",
                    )
                )

    total_alpha = sum(script_counter.values())
    script_dist = [
        ScriptDistributionItem(
            script=script,
            character_count=count,
            percentage=round((count / total_alpha) * 100.0, 2) if total_alpha else 0.0,
        )
        for script, count in script_counter.most_common()
    ]

    total_findings = invisible_count + bidi_count + mixed_script_count + (0 if is_nfkc else 1)

    analysis = UnicodeAnalysis(
        is_nfc_normalized=is_nfc,
        is_nfkc_normalized=is_nfkc,
        nfc_delta_chars=nfc_delta,
        nfkc_delta_chars=nfkc_delta,
        invisible_char_count=invisible_count,
        bidi_control_count=bidi_count,
        mixed_script_token_count=mixed_script_count,
        total_suspicious_findings=total_findings,
        findings=findings,
        findings_truncated=len(findings) >= MAX_FINDINGS,
        script_distribution=script_dist,
        method=(
            "Deterministic codepoint inspection using Python unicodedata categories (Cf/Cc), "
            "NFC/NFKC normalization comparison, BiDi/zero-width ranges, and per-token Unicode script-name prefix comparison."
        ),
        limitations=[
            "Zero-width joiners (ZWJ/ZWNJ) occur legitimately in emoji sequences and scripts such as Arabic or Devanagari.",
            "Mixed-script or NFKC findings flag visual/encoding differences only and do not establish malicious intent.",
            "Script distribution counts alphabetic Unicode codepoints and is not spoken/written language identification.",
        ],
    )
    return analysis, nfc_text


def analyze_controls_and_whitespace(text: str) -> ControlAndWhitespaceAnalysis:
    """Detect ASCII/Unicode control chars, line endings, and whitespace irregularities."""
    control_samples: list[dict[str, Any]] = []
    control_count = 0
    non_standard_spaces = 0

    for idx, ch in enumerate(text):
        cp = ord(ch)
        if unicodedata.category(ch) == "Cc" and ch not in {"\n", "\r", "\t"}:
            control_count += 1
            if len(control_samples) < 25:
                control_samples.append(
                    {
                        "codepoint": f"U+{cp:04X}",
                        "name": unicodedata.name(ch, f"CONTROL U+{cp:04X}"),
                        "offset": idx,
                    }
                )
        elif cp in NON_STANDARD_SPACES:
            non_standard_spaces += 1

    crlf_count = text.count("\r\n")
    text_no_crlf = text.replace("\r\n", "")
    lf_count = text_no_crlf.count("\n")
    cr_count = text_no_crlf.count("\r")
    unicode_sep_count = sum(text.count(sep) for sep in UNICODE_LINE_SEPARATORS)

    active_styles = sum(1 for c in (crlf_count, lf_count, cr_count, unicode_sep_count) if c > 0)
    if active_styles == 0:
        line_ending_style = "NONE"
    elif active_styles > 1:
        line_ending_style = "MIXED"
    elif crlf_count > 0:
        line_ending_style = "CRLF"
    elif lf_count > 0:
        line_ending_style = "LF"
    elif cr_count > 0:
        line_ending_style = "CR"
    else:
        line_ending_style = "UNICODE_SEPARATOR"

    lines = text.splitlines()
    trailing_ws_lines = sum(1 for ln in lines if ln != ln.rstrip(" \t"))
    mixed_indent_lines = sum(
        1 for ln in lines if ln.startswith((" ", "\t")) and (" " in ln[: len(ln) - len(ln.lstrip(" \t"))]) and ("\t" in ln[: len(ln) - len(ln.lstrip(" \t"))])
    )
    multi_space_runs = len(re.findall(r" {2,}", text))

    anomalies: list[str] = []
    if control_count > 0:
        anomalies.append(f"{control_count} non-whitespace control character(s) detected.")
    if line_ending_style == "MIXED":
        anomalies.append("Mixed line-ending conventions detected (e.g., LF combined with CRLF/CR).")
    if unicode_sep_count > 0:
        anomalies.append(f"{unicode_sep_count} non-ASCII Unicode line/paragraph separator(s) detected.")
    if non_standard_spaces > 0:
        anomalies.append(f"{non_standard_spaces} non-standard Unicode whitespace codepoint(s) (e.g., NBSP) detected.")
    if mixed_indent_lines > 0:
        anomalies.append(f"{mixed_indent_lines} line(s) mix leading spaces and tabs.")

    return ControlAndWhitespaceAnalysis(
        control_char_count=control_count,
        control_char_samples=control_samples,
        line_ending_style=line_ending_style,  # type: ignore[arg-type]
        lf_count=lf_count,
        crlf_count=crlf_count,
        cr_count=cr_count,
        unicode_line_separator_count=unicode_sep_count,
        trailing_whitespace_lines=trailing_ws_lines,
        consecutive_multi_space_runs=multi_space_runs,
        non_standard_space_count=non_standard_spaces,
        mixed_indentation_lines=mixed_indent_lines,
        anomalies=anomalies,
        method=(
            "Line-by-line newline token scan (CRLF vs LF vs CR vs U+2028/U+2029/U+0085), "
            "Unicode Cc control-category scan, and non-ASCII space codepoint counting."
        ),
        limitations=[
            "Mixed line endings or trailing spaces commonly occur during normal copy-paste across editors or operating systems.",
            "Whitespace patterns alone cannot distinguish accidental formatting from intentional tampering.",
        ],
    )


def analyze_structural_consistency(text: str) -> StructuralConsistencyAnalysis:
    """Detect repeated phrases, duplicate lines, quote/dash mixing, and passive markup."""
    words = [w.lower() for w in WORD_RE.findall(text)]
    repeated_phrases: list[RepeatedPhraseItem] = []

    seen_phrases: set[str] = set()
    for n in (5, 4, 3):
        if len(words) < n:
            continue
        ngrams = Counter(" ".join(words[i : i + n]) for i in range(len(words) - n + 1))
        for phrase, count in ngrams.most_common(10):
            if count >= 3 and phrase not in seen_phrases:
                seen_phrases.add(phrase)
                repeated_phrases.append(
                    RepeatedPhraseItem(phrase=phrase, ngram_size=n, occurrences=count)
                )
        if len(repeated_phrases) >= 12:
            break

    non_empty_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    line_counts = Counter(non_empty_lines)
    duplicate_samples = [ln[:100] for ln, cnt in line_counts.items() if cnt >= 2][:10]
    duplicate_line_count = sum(cnt - 1 for cnt in line_counts.values() if cnt >= 2)

    has_straight_quote = '"' in text or "'" in text
    has_curly_quote = any(c in text for c in ("“", "”", "‘", "’"))
    if has_straight_quote and has_curly_quote:
        quote_style = "MIXED"
    elif has_straight_quote:
        quote_style = "STRAIGHT_ONLY"
    elif has_curly_quote:
        quote_style = "TYPOGRAPHIC_ONLY"
    else:
        quote_style = "NONE"

    has_ascii_hyphen = "-" in text
    has_unicode_dash = any(c in text for c in ("–", "—", "−"))
    if has_ascii_hyphen and has_unicode_dash:
        dash_style = "MIXED"
    elif has_ascii_hyphen:
        dash_style = "ASCII_HYPHEN_ONLY"
    elif has_unicode_dash:
        dash_style = "UNICODE_DASH_ONLY"
    else:
        dash_style = "NONE"

    line_lengths = [len(ln) for ln in text.splitlines()] if text else [0]
    mean_len = round(sum(line_lengths) / len(line_lengths), 2)
    variance = sum((x - mean_len) ** 2 for x in line_lengths) / len(line_lengths)
    std_len = round(math.sqrt(variance), 2)

    irregularities: list[str] = []
    if quote_style == "MIXED":
        irregularities.append("Mixed straight ASCII quotes and typographic curly quotes observed.")
    if dash_style == "MIXED":
        irregularities.append("Mixed ASCII hyphens and typographic en/em dashes observed.")
    if duplicate_line_count > 0:
        irregularities.append(f"{duplicate_line_count} repeated non-empty line(s) observed.")
    if repeated_phrases:
        irregularities.append(f"{len(repeated_phrases)} repeated multi-word n-gram phrase(s) (>=3 occurrences).")

    # Passively note literal markup/script tags without executing or rendering HTML.
    markup_patterns: list[str] = []
    if re.search(r"<\s*script\b", text, re.IGNORECASE):
        markup_patterns.append("Literal <script> tag pattern detected (inert text only; never executed).")
    elif re.search(r"<[a-zA-Z][^>]*>", text):
        markup_patterns.append("Literal HTML/XML markup pattern detected (inert text only; never rendered as HTML).")

    return StructuralConsistencyAnalysis(
        repeated_phrases=repeated_phrases[:12],
        duplicate_line_count=duplicate_line_count,
        duplicate_lines_sample=duplicate_samples,
        formatting_irregularities=irregularities,
        markup_or_code_patterns_detected=markup_patterns,
        quote_style=quote_style,  # type: ignore[arg-type]
        dash_style=dash_style,  # type: ignore[arg-type]
        line_length_mean=mean_len,
        line_length_std=std_len,
        method=(
            "Deterministic 3-to-5 word n-gram frequency counting, exact normalized line deduplication, "
            "punctuation/dash class comparison, and passive regex detection of literal markup patterns."
        ),
        limitations=[
            "Mixed quotes or repeated boilerplate phrases are common in templates, transcripts, legal notes, and pasted excerpts.",
            "Structural metrics do not measure truthfulness, authorship, or AI involvement.",
        ],
    )


def extract_timestamp_patterns(text: str) -> TimestampExtractionAnalysis:
    """Passively extract date, time, and timezone tokens as unverified textual claims."""
    raw_matches: list[tuple[int, str, str]] = []
    seen_spans: set[tuple[int, int]] = set()

    for ptype, pattern in (
        ("iso8601", ISO8601_RE),
        ("written_date", WRITTEN_DATE_RE),
        ("numeric_date", NUMERIC_DATE_RE),
        ("time_of_day", TIME_OF_DAY_RE),
        ("timezone_token", TZ_TOKEN_RE),
    ):
        for m in pattern.finditer(text):
            span = (m.start(), m.end())
            if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_spans):
                continue
            seen_spans.add(span)
            raw_matches.append((m.start(), ptype, m.group(0)))

    raw_matches.sort(key=lambda item: item[0])
    extracted: list[ExtractedTimestampPattern] = []
    for offset, ptype, val in raw_matches[:MAX_MATCHES]:
        tz_indicator: str | None = None
        tz_status: str = "NO_TIMEZONE"
        if val.endswith("Z") and ptype == "iso8601":
            tz_indicator = "Z"
            tz_status = "EXPLICIT_UTC_OR_OFFSET"
        elif re.search(r"[+-]\d{2}:?\d{2}$", val):
            m_off = re.search(r"([+-]\d{2}:?\d{2})$", val)
            tz_indicator = m_off.group(1) if m_off else None
            tz_status = "EXPLICIT_UTC_OR_OFFSET"
        else:
            tz_ab = TZ_TOKEN_RE.search(val)
            if tz_ab:
                tz_indicator = tz_ab.group(0).upper()
                tz_status = (
                    "EXPLICIT_UTC_OR_OFFSET"
                    if tz_indicator in {"UTC", "GMT"}
                    else "NAMED_ABBREVIATION_AMBIGUOUS"
                )

        extracted.append(
            ExtractedTimestampPattern(
                raw_text=val,
                pattern_type=ptype,  # type: ignore[arg-type]
                offset=offset,
                timezone_indicator=tz_indicator,
                timezone_status=tz_status,  # type: ignore[arg-type]
            )
        )

    return TimestampExtractionAnalysis(
        total_matches=len(raw_matches),
        matches=extracted,
        matches_truncated=len(raw_matches) > MAX_MATCHES,
        method="Deterministic regular-expression matching for ISO-8601, written dates, numeric dates, times, and timezone abbreviations.",
        limitations=[
            "Timestamps extracted from text body represent unverified textual claims, not authenticated capture or creation provenance.",
            "Numeric dates such as 03/04/2026 are inherently ambiguous between MM/DD and DD/MM conventions.",
            "Named timezone abbreviations (e.g., CST, IST) can be ambiguous across regions.",
        ],
    )


def extract_urls_and_domains(text: str) -> UrlDomainExtractionAnalysis:
    """Passively parse URLs and domains from text without any DNS or HTTP lookup."""
    items: list[ExtractedUrlPattern] = []
    seen_spans: set[tuple[int, int]] = set()
    unique_domains: list[str] = []
    seen_domains: set[str] = set()

    for m in URL_RE.finditer(text):
        raw = m.group(0).rstrip(".,;:!?")
        span = (m.start(), m.start() + len(raw))
        seen_spans.add(span)
        parsed = urlsplit(raw)
        host = (parsed.hostname or "").lower()
        if not host:
            continue
        is_puny = "xn--" in host
        has_non_ascii = any(ord(c) > 127 for c in host)
        if host not in seen_domains:
            seen_domains.add(host)
            unique_domains.append(host)
        items.append(
            ExtractedUrlPattern(
                raw_text=raw,
                kind="url",
                scheme=parsed.scheme.lower() or None,
                domain=host,
                path=parsed.path or None,
                is_punycode=is_puny,
                has_non_ascii_domain=has_non_ascii,
                offset=m.start(),
            )
        )

    for m in DOMAIN_RE.finditer(text):
        span = (m.start(), m.end())
        if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_spans):
            continue
        host = m.group(0).lower()
        if host not in seen_domains:
            seen_domains.add(host)
            unique_domains.append(host)
        items.append(
            ExtractedUrlPattern(
                raw_text=m.group(0),
                kind="domain",
                scheme=None,
                domain=host,
                path=None,
                is_punycode="xn--" in host,
                has_non_ascii_domain=any(ord(c) > 127 for c in host),
                offset=m.start(),
            )
        )

    items.sort(key=lambda item: item.offset)
    return UrlDomainExtractionAnalysis(
        total_matches=len(items),
        unique_domains=unique_domains[:MAX_MATCHES],
        matches=items[:MAX_MATCHES],
        matches_truncated=len(items) > MAX_MATCHES,
        network_requests_performed=False,
        method="Passive regex extraction and urllib.parse.urlsplit parsing without DNS resolution, WHOIS, or HTTP requests.",
        limitations=[
            "No network requests or live domain checks were performed; domain reachability, ownership, and safety are unverified.",
            "Regex extraction matches common URLs and TLDs and may omit defanged links or uncommon country/new gTLDs.",
        ],
    )


def analyze_text_forensics(
    validated: ValidatedTextInput,
    *,
    client_sha256: str | None = None,
    source_label: str | None = None,
    claimed_timestamp: str | None = None,
    claimed_context: str | None = None,
) -> TextAnalyzeResponse:
    """Run complete deterministic forensic analysis on validated UTF-8 plain text."""
    start = time.perf_counter()
    text = validated.extracted_text

    original_sha256 = compute_sha256(validated.raw_bytes)
    unicode_analysis, nfc_text = analyze_unicode_characteristics(text)
    normalized_bytes = nfc_text.encode("utf-8")
    normalized_sha256 = compute_sha256(normalized_bytes)

    cleaned_client_hash = client_sha256.strip().lower() if client_sha256 and client_sha256.strip() else None
    if cleaned_client_hash:
        matches_client = cleaned_client_hash == original_sha256
        integrity_status = "VERIFIED" if matches_client else "MISMATCH"
        integrity_stmt = (
            "Client-supplied SHA-256 matches server-computed original-byte SHA-256."
            if matches_client
            else "WARNING: Client-supplied SHA-256 does NOT match original-byte SHA-256 computed by the server."
        )
    else:
        matches_client = None
        integrity_status = "UNVERIFIED"
        integrity_stmt = (
            "Server computed original-byte SHA-256 digest; no client-side SHA-256 was provided for bilateral verification."
        )

    statistics = compute_text_statistics(text, nfc_text)
    whitespace_controls = analyze_controls_and_whitespace(text)
    structural = analyze_structural_consistency(text)
    timestamps = extract_timestamp_patterns(text)
    urls = extract_urls_and_domains(text)

    language_status = LanguageIdentificationStatus(
        status="UNAVAILABLE",
        detected_language=None,
        confidence=None,
        method="Not performed",
        reason=(
            "No dedicated language-identification dependency is installed in the TruthLens backend environment. "
            "Unicode script distribution is reported separately and must not be equated with language."
        ),
        limitations=[
            "Automated language identification was withheld rather than relying on fragile stopword guessing.",
        ],
    )

    review_triggers: list[str] = []
    if integrity_status == "MISMATCH":
        review_triggers.append("Client and server original-byte SHA-256 hashes do not match.")
    if unicode_analysis.bidi_control_count > 0:
        review_triggers.append(
            f"{unicode_analysis.bidi_control_count} Unicode bidirectional control character(s) detected."
        )
    if unicode_analysis.invisible_char_count > 0:
        review_triggers.append(
            f"{unicode_analysis.invisible_char_count} zero-width or format (Cf) Unicode character(s) detected."
        )
    if unicode_analysis.mixed_script_token_count > 0:
        review_triggers.append(
            f"{unicode_analysis.mixed_script_token_count} mixed-script token(s) detected (possible homoglyphs)."
        )
    if whitespace_controls.control_char_count > 0:
        review_triggers.append(
            f"{whitespace_controls.control_char_count} non-whitespace control character(s) detected."
        )
    if structural.markup_or_code_patterns_detected:
        review_triggers.append("Literal HTML/script markup patterns present in plain text.")
    if any(u.is_punycode or u.has_non_ascii_domain for u in urls.matches):
        review_triggers.append("Punycode (xn--) or non-ASCII internationalized domain detected.")

    key_observations = [
        f"Decoded {statistics.character_count:,} characters ({statistics.word_count:,} words, {statistics.sentence_count} sentences) as {validated.encoding_detected.upper()}.",
        f"Original-byte SHA-256: {original_sha256[:16]}... ({integrity_status}).",
    ]
    if not unicode_analysis.is_nfc_normalized:
        key_observations.append(
            f"Input differs from NFC canonical form ({unicode_analysis.nfc_delta_chars} char delta); normalized analysis hash differs from original-byte hash."
        )
    if timestamps.total_matches > 0:
        key_observations.append(
            f"Extracted {timestamps.total_matches} textual date/time pattern(s) (unverified text claims)."
        )
    if urls.total_matches > 0:
        key_observations.append(
            f"Passively extracted {urls.total_matches} URL/domain string(s) across {len(urls.unique_domains)} unique host(s) with no network requests."
        )

    assessment = TextForensicAssessment(
        status="REQUIRES_REVIEW" if review_triggers else "COMPLETE",
        summary=(
            f"Deterministic text forensics flagged {len(review_triggers)} observation(s) requiring investigator review."
            if review_triggers
            else "Deterministic text forensics completed with no invisible Unicode, BiDi, or hash mismatch review triggers."
        ),
        key_observations=key_observations,
        review_triggers=review_triggers,
        limitations=[
            "TruthLens text forensics evaluates byte integrity, encoding, Unicode structure, and surface patterns only.",
            "Results do NOT prove authorship, factual accuracy, deception, fabrication, or AI generation.",
            "User-supplied source labels, timestamps, and context notes are unverified claims, not authenticated provenance.",
        ],
    )

    duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
    processed_at_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    provenance = TextProvenance(
        input_mode=validated.input_mode,
        encoding_detected=validated.encoding_detected,
        bom_present=validated.bom_present,
        original_byte_length=len(validated.raw_bytes),
        original_bytes_sha256=original_sha256,
        normalized_representation_form="NFC",
        normalized_byte_length=len(normalized_bytes),
        normalized_representation_sha256=normalized_sha256,
        client_sha256=cleaned_client_hash,
        matches_client_hash=matches_client,
        hash_integrity_status=integrity_status,  # type: ignore[arg-type]
        integrity_statement=integrity_stmt,
        user_supplied_metadata=TextUserSuppliedMetadata(
            source_label=source_label.strip() if source_label and source_label.strip() else None,
            claimed_timestamp=claimed_timestamp.strip() if claimed_timestamp and claimed_timestamp.strip() else None,
            claimed_context=claimed_context.strip() if claimed_context and claimed_context.strip() else None,
            original_filename=validated.original_filename,
            statement=(
                "User-supplied source labels, claimed timestamps, filenames, and context notes are unverified inputs provided by the submitter and are NOT authenticated provenance."
            ),
        ),
        server_processing_metadata=TextServerProcessingMetadata(
            processed_at_utc=processed_at_utc,
            processing_duration_ms=duration_ms,
            statement="Server processing timestamp and digest reflect when TruthLens ingested and analyzed the submitted bytes, not when the text was originally authored.",
        ),
    )

    methodology = [
        TextMethodologyEntry(
            domain="Cryptographic Hashing & Provenance",
            method="SHA-256 computed over exact raw UTF-8/BOM bytes separately from NFC-normalized UTF-8 bytes.",
            limitations=[
                "SHA-256 verifies byte identity at ingest only; it cannot verify authorship or prior editing history.",
            ],
        ),
        TextMethodologyEntry(
            domain="Unicode & Invisible Character Inspection",
            method=unicode_analysis.method,
            limitations=unicode_analysis.limitations,
        ),
        TextMethodologyEntry(
            domain="Control Characters & Whitespace",
            method=whitespace_controls.method,
            limitations=whitespace_controls.limitations,
        ),
        TextMethodologyEntry(
            domain="Structural Consistency & Repeated Phrases",
            method=structural.method,
            limitations=structural.limitations,
        ),
        TextMethodologyEntry(
            domain="Date, Time & Timezone Extraction",
            method=timestamps.method,
            limitations=timestamps.limitations,
        ),
        TextMethodologyEntry(
            domain="Passive URL & Domain Extraction",
            method=urls.method,
            limitations=urls.limitations,
        ),
        TextMethodologyEntry(
            domain="Language Identification",
            method=language_status.method,
            limitations=[language_status.reason, *language_status.limitations],
        ),
    ]

    disclosures = [
        "TruthLens processes plain text strictly as inert UTF-8 data; HTML, scripts, and embedded instructions are never executed.",
        "No external URLs, DNS lookups, or third-party AI/NLP APIs are called during analysis.",
        "Detected anomalies (such as invisible Unicode characters, mixed quotes, or repeated phrases) indicate encoding or formatting traits only and never constitute proof of authorship, deception, fabrication, or AI generation.",
        "User-supplied metadata and textual timestamps remain unverified claims unless independently corroborated.",
    ]

    return TextAnalyzeResponse(
        analysis_id=f"txt_{uuid.uuid4().hex[:12]}",
        provenance=provenance,
        statistics=statistics,
        unicode_analysis=unicode_analysis,
        whitespace_and_controls=whitespace_controls,
        structural_analysis=structural,
        timestamp_extraction=timestamps,
        url_domain_extraction=urls,
        language_identification=language_status,
        methodology=methodology,
        assessment=assessment,
        disclosures=disclosures,
    )
