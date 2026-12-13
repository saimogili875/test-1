import re
from typing import Optional

_ROMAN_VALUES = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100, 'D': 500, 'M': 1000}
_CANONICAL_ROMAN_RE = re.compile(
    r'^(?=[MDCLXVI])M*(C[MD]|D?C{0,3})(X[CL]|L?X{0,3})(I[XV]|V?I{0,3})$'
)
_CLASS_STD_PREFIX_RE = re.compile(r'\b(?:class|std\.?)\s+([ivxlcdm]+|\d+)(?:st|nd|rd|th)?\b', re.IGNORECASE)
_DISALLOWED_NUM_PREFIX_RE = re.compile(r'\b(?:part|vol\.?|volume|phase|paper|set|edition|plan|section|level|book)\s+$', re.IGNORECASE)
_ARABIC_RE = re.compile(r'\b(\d+)(?:st|nd|rd|th)?\b', re.IGNORECASE)
_ROMAN_TOKEN_RE = re.compile(r'\b([IVXLCDM]+)\b')


def roman_to_int(token: str) -> Optional[int]:
    """Generic subtractive Roman numeral parser (no hardcoded lookup table)."""
    upper = (token or '').strip().upper()
    if not upper or not _CANONICAL_ROMAN_RE.match(upper):
        return None
    total = 0
    prev = 0
    for ch in reversed(upper):
        val = _ROMAN_VALUES[ch]
        if val < prev:
            total -= val
        else:
            total += val
            prev = val
    return total if total > 0 else None


def extract_class_number(text: str, *, allow_bare_roman: bool = True) -> Optional[int]:
    """
    Extracts an academic class number (Arabic or Roman) from text.
    - Explicit 'Class <N>' / 'Std <N>' is preferred.
    - Bare Roman numerals are only accepted when standalone and not preceded by
      words like Plan/Section/Part/Vol./Level/Set/Phase/Paper/Book.
    - 4-digit years (e.g. 2025) and numbers preceded by Part/Vol./etc. are ignored.
    """
    if not text:
        return None

    m_prefix = _CLASS_STD_PREFIX_RE.search(text)
    if m_prefix:
        raw = m_prefix.group(1)
        if raw.isdigit():
            val = int(raw)
            return val if val > 0 else None
        roman_val = roman_to_int(raw)
        if roman_val is not None:
            return roman_val

    for m_arabic in _ARABIC_RE.finditer(text):
        raw_num = m_arabic.group(1)
        if len(raw_num) >= 4:
            continue
        before = text[:m_arabic.start()]
        if _DISALLOWED_NUM_PREFIX_RE.search(before):
            continue
        val = int(raw_num)
        if val > 0:
            return val

    if allow_bare_roman:
        for m_roman in _ROMAN_TOKEN_RE.finditer(text):
            token = m_roman.group(1)
            if token == 'I':
                continue
            before = text[:m_roman.start()]
            if _DISALLOWED_NUM_PREFIX_RE.search(before):
                continue
            roman_val = roman_to_int(token)
            if roman_val is not None:
                return roman_val

    return None


def _academic_class_number(cls) -> Optional[int]:
    num = extract_class_number(cls.name or '', allow_bare_roman=True)
    if num is None:
        num = extract_class_number((cls.slug or '').replace('-', ' '), allow_bare_roman=False)
    return num


def match_academic_class_for_book(title: str, class_label: str, academic_classes_qs):
    """
    Parses class number from title (then class_label) and ONLY returns a match
    if an existing AcademicClass in academic_classes_qs has that exact number.
    """
    class_by_num = {}
    for cls in academic_classes_qs:
        cls_num = _academic_class_number(cls)
        if cls_num is not None and cls_num not in class_by_num:
            class_by_num[cls_num] = cls

    for source in (title or '', class_label or ''):
        num = extract_class_number(source, allow_bare_roman=True)
        if num is not None and num in class_by_num:
            return class_by_num[num]
    return None
