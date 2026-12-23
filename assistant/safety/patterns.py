"""Finds private values with a recognizable format: emails, coordinates, phone numbers and street addresses.

Repetitions are limited or possessive (`++`) wherever a text could otherwise make a pattern slow.
"""

import re
from collections.abc import Iterator

from assistant.safety.phrases import Span, default_brands, key

_EMAIL = re.compile(
    r"""(?<![\w.+-])[\w.+-]++(?:
        [ ]?@[ ]?(?=[\w.-]*?\.[^\W\d_]{2})[\w.-]*\w                      # jane@example.com
      | \s{0,3}[\[({]\s?at\s?[\])}]\s{0,3}[\w-]++(?:\s{0,3}(?:\.|[\[({]\s?dot\s?[\])}]|\sdot\s)\s{0,3}[\w-]++)++
      | \s{1,3}at\s{1,3}[\w-]++(?:\s{1,3}dot\s{1,3}[\w-]++)++                 # jane at example dot com
    )""",
    re.I | re.X,
)

_SEP = r"[ \u00a0.-]?"
# A plain run of digits is never a phone number without a cue: customer and order IDs look the same.
_PHONE = re.compile(
    rf"""(?<![\w.,+-])(?:
        \+[1-9]\d{{0,2}}+{_SEP}(?:\(\d{{1,4}}\){_SEP})?\d(?:{_SEP}\d){{4,13}}+  # +381 64 123 4567
      | (?:1[ .-]?)?\(\d{{3}}\)[ .-]?\d{{3}}[ .-]?\d{{4}}                       # (555) 123-4567
      | \(0\d{{1,4}}\)[ .-]?\d{{3,4}}[ .-]?\d{{3,4}}                            # (020) 7946 0958
      | \(\d{{2}}\)[ ]?9?\d{{4}}-\d{{4}}                                        # (11) 91234-5678
      | (?:1[.-])?\d{{3}}([.-])\d{{3}}\1\d{{4}}                                 # 555-123-4567
      | [2-9]\d{{2}}[ ]\d{{3}}[ ](?!\d\d00)\d{{4}}                              # 555 123 4567
      | 0\d{{1,4}}[ /-]\d{{3,4}}[ -]?\d{{4}}                                    # 064/123-4567
    )(?!\w|[.,-]\d)""",
    re.X | re.I,
)
_CUED_PHONE = re.compile(
    r"""\b(?:
        (?:(?:tele)?phone|tel|whatsapp|(?:mobile|cell|contact|my|his|her|their)\s(?:number|no|phone|mobile|cell))\b
      | (?:call|text|ring|reach|phone)\s(?:(?:me|him|her|them|us|back)\s){1,2}(?:on|at)\b
      | (?<!order)['’]s\s(?:phone\s)?number\b
    )(?:\s(?:number|no))?\.?(?:\sis)?[ :]{1,3}(\d(?:[ .-]?\d){6,14}+)(?![\w,]|[.-]\d)""",
    re.I | re.X,
)
_NOT_PHONE = re.compile(
    r"\d{4}-\d\d-\d\d"  # a date
    r"|\d\.\d{1,9} \d{1,9}\.\d"  # several decimals
    r"|(?:19|20)\d\d(?:[ -](?:19|20)\d\d)+$"  # years
)

_DEGREES = r"""\d{1,3}(?:\.\d{1,12})?\s?°[\d\s.'’′"”″]{0,20}[NSEWO]\b"""
_LABELLED_LOCATION = re.compile(
    rf"{_DEGREES}[\s,;/]{{0,5}}{_DEGREES}"
    r"""|\blat(?:itude)?\b\W{0,5}\d{1,2}\.\d{1,12}\W{1,5}(?:and\s)?(?:lon|lng|long|longitude)\b\W{0,5}\d{1,3}\.\d+""",
    re.I,
)
# Four decimals each and exactly two values: averages and lists of figures stay.
_LOCATION = re.compile(
    r"(?<![\w.,-])(?<!\d[,;] )(?<!\d )(-?\d{1,3}\.\d{4,}+)(?:\s{0,3}[,;/]\s{0,3}|\s{1,3})(-?\d{1,3}\.\d{4,}+)"
    r"(?![\w%]|\.\d|\s{0,3}[,;/]?\s{0,3}-?\d)"
)

_CAP = r"(?-i:[^\W\d_a-z][\w.'’-]*)"
_ADDRESS = re.compile(
    rf"""(?<![\w.,-])(?:
        \d{{1,5}}[a-z]?,?\ (?P<street>
            # Clear street words in any case, others only when capitalised and not part of a longer phrase
            (?:(?!(?:in|on|at|for|from|of|the|to|by|with|and|or|per|vs)\ )[\w.'’-]++\ ){{1,4}}?
                (?:street|avenue|road|boulevard|blvd|lane|parkway|highway)
          | (?:{_CAP}\ ){{1,4}}?
                (?-i:St|Ave|Rd|Ln|Dr|Drive|Ct|Court|Pl|Place|Sq|Square|Way|Terrace|Circle|Hwy|Pkwy)
                (?=\.|[,;)"'\]]|\s?$|\ (?:in|and|on|near|apt|suite|unit)\b|\n)
          | (?:rue|avenue|boulevard|place|quai)\ (?:de|du|des|la|le)\b(?:\ (?:la|le|l['’])\b)?(?:\ ?{_CAP}){{1,3}}
        )\b
      | (?P<street2>(?-i:Rue|Rua|Calle|Avenida|Carrer|Plaza|Ulica|ul\.)\ (?:(?:de|da|do|la|las|los|del)\ ){{0,2}}
            {_CAP}(?:\ {_CAP}){{0,3}}),?\ \d{{1,5}}
      | [^\W\d_]+(?:straße|strasse|str\.|straat|gasse)\ \d{{1,4}}[a-z]?\b
      | p\.?\ ?o\.?\ box\ \d+
    )
    (?:\.?,?\ (?:apt|apartment|suite|unit|flat)\.?\ \#?\w+)?
    (?:,?\ [^\W\d_][^\W\d_ .'’-]*(?:\ [^\W\d_]+){{0,2}},?\ (?-i:[A-Z]{{2}})\ \d{{5}}(?:-\d{{4}})?|,\ \d{{5}}\b)?""",
    re.I | re.X,
)


def _find_emails(text: str) -> Iterator[Span]:
    for match in _EMAIL.finditer(text):
        yield match.span()


def _find_locations(text: str) -> Iterator[Span]:
    for match in _LABELLED_LOCATION.finditer(text):
        yield match.span()
    for match in _LOCATION.finditer(text):
        small, large = sorted(abs(float(value)) for value in match.groups())
        if small <= 90 and 1 < large <= 180:  # two values below 1 are ratios
            yield match.span()


def _find_phones(text: str) -> Iterator[Span]:
    for match in _PHONE.finditer(text):
        digits = sum(char.isdigit() for char in match[0])
        if match[0].startswith("+") and not 9 <= digits <= 15:
            continue
        if not _NOT_PHONE.search(match[0]):
            yield match.span()
    for match in _CUED_PHONE.finditer(text):
        if not _NOT_PHONE.search(match[1]):
            yield match.span(1)


def _find_addresses(text: str) -> Iterator[Span]:
    for match in _ADDRESS.finditer(text):
        # "12 Sesame Street shirts": a brand, not an address
        street = key(match["street"] or match["street2"] or "")
        if not any(words == street for _, words in default_brands().find(" ".join(street))):
            yield match.span()


# In this order, because an email can contain a phone number and coordinates look like one
FINDERS = (
    ("EMAIL", _find_emails),
    ("LOCATION", _find_locations),
    ("PHONE", _find_phones),
    ("ADDRESS", _find_addresses),
)
