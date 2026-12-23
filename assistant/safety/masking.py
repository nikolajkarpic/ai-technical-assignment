"""Local masking of private data, without any model call or network.

`Masker` handles what a user types and the last check of an answer, `mask_patterns` error texts and logs.
Unusual names can be missed (R2.19). A name that is also a brand, such as Jack or Olga, is kept.
"""

import re
import unicodedata
from collections.abc import Iterable, Iterator
from functools import lru_cache
from pathlib import Path

BRANDS_PATH = Path(__file__).with_name("brands.txt")

_PLACEHOLDER = re.compile(r"\[(NAME|EMAIL|PHONE|ADDRESS|LOCATION)(?:_(\d{1,6}))?\]")
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"))

# --- Values with a recognizable format ---

_EMAIL = re.compile(
    r"""(?<![\w.+-])[\w.+-]+(?:
        [ ]?@[ ]?[\w-]+(?:\.[\w-]+)*\.[^\W\d_]{2,}               # jane@example.com
      | \s*[\[({]\s*at\s*[\])}]\s*[\w-]+(?:\s*(?:\.|[\[({]\s*dot\s*[\])}]|\sdot\s)\s*[\w-]+)+
      | \s+at\s+[\w-]+(?:\s+dot\s+[\w-]+)+                       # jane at example dot com
    )""",
    re.I | re.X,
)

_SEP = r"[ \u00a0.-]?"
# A plain run of digits is never a phone number: customer and order IDs look the same.
_PHONE = re.compile(
    rf"""(?<![\w.,+-])(?:
        \+[1-9]\d{{0,2}}(?:{_SEP}(?:\(\d{{1,4}}\)|\d{{1,12}})){{1,6}}         # +381 64 123 4567
      | (?:1[ .-]?)?\(\d{{3}}\)[ .-]?\d{{3}}[ .-]?\d{{4}}                     # (555) 123-4567
      | \(0\d{{1,4}}\)[ .-]?\d{{3,4}}[ .-]?\d{{3,4}}                          # (020) 7946 0958
      | \(\d{{2}}\)[ ]?9?\d{{4}}-\d{{4}}                                      # (11) 91234-5678
      | (?:1[.-])?\d{{3}}([.-])\d{{3}}\1\d{{4}}                               # 555-123-4567
      | [2-9]\d{{2}}[ ]\d{{3}}[ ](?!\d\d00)\d{{4}}                            # 555 123 4567
      | 0\d{{1,4}}[ /-]\d{{3,4}}[ -]?\d{{4}}                                  # 064/123-4567
      | (?<=phone\ )\d{{3}}-\d{{4}}
    )(?!\w|[.,-]\d)""",
    re.X | re.I,
)
_LABELLED_PHONE = re.compile(
    r"\b(?:(?:tele)?phone|tel|whatsapp|(?:mobile|cell|contact)\s+(?:number|no))\b"
    r"(?:\s+(?:number|no))?\.?(?:\s+is)?[ :]{1,3}(\d(?:[ .-]?\d){6,14})(?![\w,]|[.-]\d)",
    re.I,
)
_NOT_PHONE = re.compile(
    r"\d{4}-\d\d-\d\d"  # a date
    r"|\d\.\d+ \d+\.\d"  # several decimals
    r"|(?:19|20)\d\d(?:[ -](?:19|20)\d\d)+$"  # years
)

_DEGREES = r"""\d{1,3}(?:\.\d+)?\s?°[\d\s.'’′"”″]{0,20}[NSEWO]\b"""
_LABELLED_LOCATION = re.compile(
    rf"{_DEGREES}[\s,;/]*{_DEGREES}"
    r"""|\blat(?:itude)?\b\W{0,5}\d{1,2}\.\d+\W{1,5}(?:and\s+)?(?:lon|lng|long|longitude)\b\W{0,5}\d{1,3}\.\d+""",
    re.I,
)
# Four decimals each and exactly two values: averages and lists of figures stay.
_LOCATION = re.compile(
    r"(?<![\w.,-])(?<!\d[,;] )(?<!\d )(-?\d{1,3}\.\d{4,})(?:\s*[,;/]\s*|\s+)(-?\d{1,3}\.\d{4,})"
    r"(?![\w%]|\.\d|\s*[,;/]?\s*-?\d)"
)

_CAP = r"(?-i:[^\W\d_a-z][\w.'’-]*)"
_ADDRESS = re.compile(
    rf"""(?<![\w.,-])(?:
        \d{{1,5}}[a-z]?,?\ (?P<street>
            # Clear street words in any case, others only when capitalised and not part of a longer phrase
            (?:(?!(?:in|on|at|for|from|of|the|to|by|with|and|or|per|vs)\ )[\w.'’-]+\ ){{1,4}}?
                (?:street|avenue|road|boulevard|blvd|lane|parkway|highway)
          | (?:{_CAP}\ ){{1,4}}?
                (?-i:St|Ave|Rd|Ln|Dr|Drive|Ct|Court|Pl|Place|Sq|Square|Way|Terrace|Circle|Hwy|Pkwy)
                (?=\.|[,;)"'\]]|\s*$|\ (?:in|and|on|near|apt|suite|unit)\b|\n)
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

# --- Names ---

_BUSINESS = r"\b(?:client|company|supplier|vendor|partner)s?"
_WORD = re.compile(r"[^\W\d_](?:[\w'’-]|\.(?=\w))*")
_PARTICLES = {"al", "bin", "da", "de", "del", "den", "der", "di", "dos", "du", "el", "la", "le", "van", "von", "ó"}
# Words that the language model or a capital letter can turn into a "name".
_ORDINARY = set(
    """a about active add all am an analyse analyze and any are at average between bottom bought brand brands
    business but buy by campaign can cancelled categories category chart christmas clearance clothing coats
    compare country cross customer customers cyber dear december delete departed department did do does
    during email fall february female find for friday from gender get give gross group has have he hello
    hers hi his hoodies how i i'm in intimates is it items january jackets jeans july last least leggings
    list lounge main male march margin margins maternity may me men mens men's middle monday month monthly
    most my net new no not november number october of older on online open or order ordered orders our
    outerwear pants per percent phone plan please plus premium previous product products profit purchase
    purchased purchases q1 q2 q3 q4 quarter quarterly rank region regular remove report reports retail
    return returned returns revenue sale sales save saturday season segment segments september she shirts
    shoes shorts should show skirts sleep socks spend spent stock store stores suit suits shirt dress
    dresses pant jean jacket coat hoodie sweater sock boot boots skirt sleeve crew neck fit slim cotton
    leather denim wool silk lace waist bra bras brief briefs boxer boxers pack pair pairs size vest robe
    pajama polo tee tie belt hat cap scarf gloves watch bag swimsuit bikini legging tights sportswear lady
    ladies junior juniors classic original vintage rompers jumpsuits blazers hosiery capris aov kpi yoy gen
    holiday review forecast sweatshirts accessories sets summary sunday sweaters swim table tell tees than
    thank thanks the their them these they this thursday to today top tops total tuesday two underwear up us
    valentine valentine's vip vs was we wednesday week weekly were what when where which who whose why will
    with women womens women's year yearly yes yesterday you your client company supplier vendor partner
    clients companies suppliers vendors partners user users shopper shoppers buyer buyers named called mr
    mrs ms miss dr central data dashboard address lifetime value traffic source search facebook organic
    inventory distribution center warehouse kids boys girls adults teens""".split()
)
# Ordinary words that are also part of names: kept in "Neil Young", never masked alone.
_ALSO_SURNAMES = set("april best black day east may june august north short spring summer west winter young".split())
# Frequent first names, because the language model takes many of them for places. Brands and places still win.
_FIRST_NAMES = set(
    """abdul adriana ahmed aisha akira alejandro aleksandar alessandro alice amina amit ana anastasia andrea andrei
    andrew anita anna antonio arjun barbara beatriz bjorn brian camila carlos carmen caroline catherine chinedu chloe
    christine claire claudia daniel david deepak dmitri dmitry eduardo elena elizabeth emily emma erik fatima
    fernanda fernando francesca francisco gabriel giovanni giulia giuseppe hannah hans hassan helen hiroshi ibrahim
    igor ines ingrid isabel ivan ivana jamal james javier jelena jennifer jessica joao john jorge jose joseph juan
    julia jurgen karen katarzyna kavita kenji khalid kofi krzysztof kwame laura leila lucia luis magdalena maja
    manuel marco margaret maria mariana marie marko marta martin mary matteo mehmet mei michael miguel mikhail
    milica mohamed mohammed muhammad mustafa natalia natasha ngozi nikola nikolai nina noah nikhil olga olivia omar
    patricia paul pavel pedro peter petra philippe pierre piotr priya rahul raj rajesh ravi rebecca ricardo robert
    roberto rosa samira samuel sandra sanjay sara sarah sergei siobhan sofia sophie stefan stephanie sunita susan
    svetlana takashi tariq teresa thomas tomasz valentina vladimir wei william xavier yuki yusuf zainab zoe""".split()
)
# Frequent places and occasions in the dataset that the language model takes for people.
_NOT_PEOPLE = (
    "Black Friday|Cyber Monday|São Paulo|Minas Gerais|Bahia|Shandong|Île-de-France|Hunan|Maranhão|Jilin|"
    "Andalucía|Pernambuco|Amazonas|Paraná|Victoria|Comunidad Valenciana|Busan|Occitanie|Kanagawa|"
    "Niedersachsen|Hauts-de-France|Mato Grosso do Sul|Mato Grosso|Bretagne|Normandie|Ningxia|País Vasco|"
    "Rio Grande do Norte|Rio Grande do Sul|Chiba|Espírito Santo|Canarias|Sachsen|Wales|Piauí|Paraíba|"
    "Región de Murcia|Schleswig-Holstein|Gwangju|Daejeon|Lubuskie|Amapá|Dolnośląskie|Galicia|Islas Baleares|"
    "Aragón|Navarra|Aichi|Fukuoka|Tasmania|Mecklenburg-Vorpommern|Tocantins|Jeju|Miyagi|Corse|Shizuoka|"
    "La Rioja|Zachodniopomorskie|Fukushima|Kagoshima|Okinawa|Okayama|Kumamoto|Miyazaki|Wakayama|Gifu|"
    "Vorarlberg|Brasil|España|Deutschland|Chengdu|Harbin|Sydney|Hefei|Houston|Jinan|Manaus|Melbourne|Qingdao|"
    "Shenyang|São Luís|Changsha|Perth|Brisbane|München|Marseille|Bayern|Flanders|Distrito Federal|Pará|Ceará|"
    "Goiás|Nordrhein-Westfalen|Baden-Württemberg|Belo Horizonte|Austin|Charlotte|Santa Catarina|Nova Scotia|"
    "Cataluña|Comunidad de Madrid|Rio de Janeiro"
).split("|")
# First names that are also everyday words: once typed, they are recognized again only with a capital.
_EVERYDAY = set(
    """amber art autumn bill chance chase crystal daisy dale dean drew faith gene glen grace grant guy hazel hope
    iris ivory ivy jade jasmine jewel joy lily mark max melody miles olive pat pearl penny ray rich rob robin
    rose ruby sandy sky sterling sue violet wade""".split()
)
# Where a person is expected although the language model did not see one.
_BUYER = re.compile(
    r"\b(?:did|does|do|has|have|had|is|was)\s+(?=((?:[^\W\d_][\w.'’-]*\s+){1,4}?)"
    r"(?:buy|order|purchase|return|spend|bought|ordered|purchased|returned|spent|cancel)\b)",
    re.I,
)
_CUE = re.compile(
    r"\b(?:(?P<strong>(?:customers?|shopper|buyer|user|someone|person)(?:\s+(?:named|called))?|mr|mrs|ms|miss|dr)\.?"
    r"|(?:orders?|purchases?|returns?|bought|placed|basket|history|spending|made)\s+(?:for|by|of))\s+(?=[^\W\d_])",
    re.I,
)
_SAINT = re.compile(r"\b(?:san|santa|st|saint)\.? $", re.I)
_IN_PLACE = re.compile(r"\b(?:in|near|across|around|(?:customers|users|people|sales|revenue) from)\s+$", re.I)
_LISTED = re.compile(r"\s*(?:,|(?:,\s*)?(?:and|or|vs)\b)\s*", re.I)
_PLACE_LABELS = {"GPE", "LOC", "FAC", "DATE", "EVENT"}


@lru_cache(maxsize=1)
def _nlp():
    import spacy

    return spacy.load("en_core_web_sm", exclude=["parser", "attribute_ruler", "lemmatizer"])


def _mojibake_fixed(brand: str) -> str:
    """Some names in the dataset are stored as `NygÃ¥rd` instead of `Nygård`."""
    try:
        return brand.encode("cp1252").decode("utf-8")
    except UnicodeError:
        return brand


def _flexible(value: str) -> str:
    """A regex for the value with any spacing and any apostrophe."""
    escaped = r"\s+".join(re.escape(part) for part in value.split())
    return re.sub(r"['’‘`]", "['’‘`]", escaped)


def _brand_pattern(brands: Iterable[str]) -> re.Pattern[str]:
    names = {name.strip() for brand in brands for name in (brand, _mojibake_fixed(brand).replace("®", ""))} - {""}
    names |= {re.sub(r"['’]", "", name) for name in names}  # "Levis"
    options = "|".join(_flexible(name) for name in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{options or '(?!)'})(?!\w)", re.I)


@lru_cache(maxsize=1)
def _default_brands() -> re.Pattern[str]:
    return _brand_pattern(BRANDS_PATH.read_text(encoding="utf-8").splitlines())


@lru_cache(maxsize=1)
def _places() -> re.Pattern[str]:
    return _brand_pattern(_NOT_PEOPLE)


def _inside(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(a <= start and end <= b for a, b in spans)


def _spans(pattern: re.Pattern[str], text: str) -> list[tuple[int, int]]:
    return [match.span() for match in pattern.finditer(text)]


def _find_emails(text: str) -> Iterator[tuple[int, int]]:
    yield from _spans(_EMAIL, text)


def _find_locations(text: str) -> Iterator[tuple[int, int]]:
    yield from _spans(_LABELLED_LOCATION, text)
    for match in _LOCATION.finditer(text):
        small, large = sorted(abs(float(value)) for value in match.groups())
        if small <= 90 and 1 < large <= 180:  # two values below 1 are ratios
            yield match.span()


def _find_phones(text: str) -> Iterator[tuple[int, int]]:
    for match in _PHONE.finditer(text):
        digits = sum(char.isdigit() for char in match[0])
        if match[0].startswith("+") and not 9 <= digits <= 15:
            continue
        if not _NOT_PHONE.search(match[0]):
            yield match.span()
    for match in _LABELLED_PHONE.finditer(text):
        if not _NOT_PHONE.search(match[1]):
            yield match.span(1)


def _find_addresses(text: str) -> Iterator[tuple[int, int]]:
    for match in _ADDRESS.finditer(text):
        street = "street" if match["street"] else "street2"
        # "12 Sesame Street shirts": a brand, not an address
        if match[street] and _default_brands().fullmatch(match[street]):
            continue
        yield match.span()


_FINDERS = (
    ("EMAIL", _find_emails),
    ("LOCATION", _find_locations),
    ("PHONE", _find_phones),
    ("ADDRESS", _find_addresses),
)


def _replace(text: str, spans: Iterable[tuple[int, int]], name) -> str:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            start, end = merged[-1][0], max(end, merged.pop()[1])
        merged.append((start, end))
    parts, position = [], 0
    for start, end in merged:
        parts += [text[position:start], name(text[start:end])]
        position = end
    return "".join([*parts, text[position:]])


def _clean(text: str) -> str:
    return unicodedata.normalize("NFC", text).translate(_INVISIBLE)


def mask_patterns(text: str) -> str:
    """Mask emails, phone numbers, coordinates and street addresses in error texts and logs."""
    text = _clean(text)
    for kind, find in _FINDERS:
        text = _replace(text, find(text), lambda _, kind=kind: f"[{kind}]")
    return text


class Masker:
    """Masks the messages of one chat session. Raw values stay in this object, in memory only."""

    def __init__(self, brands: Iterable[str] | None = None):
        self._brands = _default_brands() if brands is None else _brand_pattern(brands)
        self._placeholders: dict[str, str] = {}  # normalized raw value -> placeholder
        self._counts: dict[str, int] = {}

    def mask(self, text: str) -> str:
        """Replace private values with numbered placeholders, the same value always with the same one."""
        text = _clean(text)
        for kind, number in _PLACEHOLDER.findall(text):
            self._counts[kind] = max(self._counts.get(kind, 0), int(number or 0))
        for kind, find in _FINDERS:
            text = _replace(text, find(text), lambda raw, kind=kind: self._placeholder(kind, raw))
        text = _replace(text, self._find_known(text), lambda raw: self._placeholders[self._key(raw)])
        return _replace(text, self._find_names(text), lambda raw: self._placeholder("NAME", raw))

    def find_private(self, text: str) -> list[str]:
        """The kinds of private data in an answer, such as "email", never the values."""
        text = _clean(text)
        kinds = {kind for kind, find in _FINDERS if any(True for _ in find(text))}
        for start, end in self._find_known(text):
            kinds.add(_PLACEHOLDER.fullmatch(self._placeholders[self._key(text[start:end])])[1])
        return sorted(kind.lower() for kind in kinds)

    @staticmethod
    def _key(raw: str) -> str:
        return re.sub(r"[’‘`]", "'", " ".join(raw.split())).casefold()

    def _placeholder(self, kind: str, raw: str) -> str:
        key = self._key(raw)
        if key not in self._placeholders:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            self._placeholders[key] = f"[{kind}_{self._counts[kind]}]"
        return self._placeholders[key]

    def _find_known(self, text: str) -> list[tuple[int, int]]:
        """Values masked earlier in this session, except inside a brand (Klein in Calvin Klein)."""
        if not self._placeholders:
            return []
        options = "|".join(_flexible(key) for key in sorted(self._placeholders, key=len, reverse=True))
        safe = _spans(self._brands, text) + _spans(_PLACEHOLDER, text)
        return [
            match.span()
            for match in re.finditer(rf"(?<!\w)(?:{options})(?!\w)", text, re.I)
            if self._key(match[0]) in self._placeholders
            and not _inside(*match.span(), safe)
            and not (match[0] in _EVERYDAY)
        ]

    def _find_names(self, text: str) -> list[tuple[int, int]]:
        doc = _nlp()(text)
        brands = _spans(self._brands, text)
        fixed = _spans(_places(), text)
        places = fixed + [(ent.start_char, ent.end_char) for ent in doc.ents if ent.label_ in _PLACE_LABELS]
        placeholders = _spans(_PLACEHOLDER, text)

        def is_place(run: list[tuple[int, int]]) -> bool:
            # The language model takes some names for two places in a row: "Agnieszka" and "Zielińska"
            labels = sum(_touches(run, [place]) for place in places[len(fixed) :])
            return _touches(run, fixed) or labels == 1

        words = [span for span in _spans(_WORD, text) if not _inside(*span, placeholders)]
        capital_runs = list(_runs(text, words, capitals=True))

        runs = []
        for ent in doc.ents:
            if ent.label_ == "PERSON":
                inside = [word for word in words if ent.start_char <= word[0] < ent.end_char]
                runs += [_with_neighbour(text, run, words, places + brands) for run in _runs(text, inside)]
        for match in _BUYER.finditer(text):
            inside = [word for word in words if match.start(1) <= word[0] < match.end(1)]
            runs += [run for run in _runs(text, inside, capitals=True) if not is_place(run)]
        starts = {run[0][0]: run for run in capital_runs}
        proper = {token.idx for token in doc if token.tag_ in ("NNP", "NNPS")}
        for match in _CUE.finditer(text):
            run = starts.get(match.end())
            if run and not is_place(run) and (len(run) > 1 or match["strong"] or run[0][0] in proper):
                runs.append(run)
        for run in capital_runs:
            raw = text[run[0][0] : run[-1][1]].replace("’", "'")
            if _bare(text, run[0]) in _FIRST_NAMES:
                runs.append(run)
            # Two capitalised words with a letter such as ć: rarely anything else than a name
            elif len(run) > 1 and not raw.isascii() and not is_place(run):
                runs.append(run)
        nouns = {token.idx for token in doc if token.tag_.startswith("NN")}
        for word, following in zip(words, [*words[1:], None]):
            if _bare(text, word) in _FIRST_NAMES and not _SAINT.search(text[: word[0]]):
                pair = [word, following] if following and following[0] in nouns else [word]
                runs.append(next(_runs(text, pair)))  # "nikola petrović", or the first name alone

        found = []
        for run in runs:
            start, end = run[0][0], run[-1][1]
            end -= len(re.search(r"(?:['’]s?|[.-]+)?$", text[start:end])[0])
            if end - start < 2 or _inside(start, end, brands + fixed):
                continue
            before = text[:start]
            if len(run) == 1 and re.search(_BUSINESS + r"\s+$", before, re.I):
                continue  # "client Morgan"
            if text[end : end + 1] not in ("'", "’") and _bare(text, run[0]) not in _FIRST_NAMES:
                if _IN_PLACE.search(before):
                    continue  # "in Vila Velha"
                if len(run) == 1 and any(
                    _LISTED.fullmatch(text[b:start]) or _LISTED.fullmatch(text[end:a]) for a, b in places
                ):
                    continue  # "in Paris, Austin and Jackson"
            found.append((start, end))
        return found


def _bare(text: str, word: tuple[int, int]) -> str:
    return re.sub(r"['’]s$", "", text[slice(*word)].lower())


def _runs(text: str, words: list[tuple[int, int]], *, capitals: bool = False) -> Iterator[list[tuple[int, int]]]:
    """Neighbouring words that can form one name."""
    run: list[tuple[int, int]] = []
    for word in words:
        bare, upper = _bare(text, word), text[word[0]].isupper()
        usable = bare not in _ORDINARY and (bare not in _ALSO_SURNAMES or (upper and not capitals))
        fits = usable and (upper or not capitals or (bool(run) and bare in _PARTICLES))
        joined = bool(run) and text[run[-1][1] : word[0]] in (" ", ". ") and not _possessive(text, run[-1])
        if run and not (fits and joined):
            if not _only_everyday(text, run):
                yield run
            run = []
        if fits:
            run.append(word)
    if run and not _only_everyday(text, run):
        yield run


def _only_everyday(text: str, run: list[tuple[int, int]]) -> bool:
    return all(_bare(text, word) in _ALSO_SURNAMES for word in run)


def _possessive(text: str, word: tuple[int, int]) -> bool:
    return text[slice(*word)].lower().endswith(("'s", "’s"))


def _touches(run: list[tuple[int, int]], spans: list[tuple[int, int]]) -> bool:
    return any(a < run[-1][1] and run[0][0] < b for a, b in spans)


def _with_neighbour(text, run, words, others) -> list[tuple[int, int]]:
    """Add a capitalised surname or first name that the language model left out."""
    first, last = words.index(run[0]), words.index(run[-1])
    before, after = words[max(first - 1, 0) : first], words[last + 1 : last + 2]
    for extra in (before + run, run + after):
        if len(extra) > len(run) and not _touches([w for w in extra if w not in run], others):
            if any(len(whole) == len(extra) for whole in _runs(text, extra, capitals=True)):
                run = extra
    return run
