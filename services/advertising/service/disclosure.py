"""Creative text rules that protect the server-applied disclosure (DR-AD-62; AD-R-023 text; AC-AD-023).

The "Sponsored" label and the advertiser's name are applied by the server at delivery. Creative text must not imitate
them or any other term the owner reserves. A plain word comparison is not enough: invisible characters, look-alike
letters from another script and separators inside a word would let text read as a reserved term without matching it.
So creative text is checked in three steps:

1. Invisible and layout characters are refused outright: Unicode format characters (category Cf, such as the zero-width
   space, the soft hyphen and bidirectional controls), private-use and unassigned code points, line and paragraph
   separators, every space other than U+0020, and the blank letters and symbols listed in INVISIBLE.
2. Script: every letter must belong to a script the reviewed policy accepts (`creative_text_scripts`, for example
   `latin`; no default, so a missing value fails closed), each word must use one script only (so a Cyrillic or Greek
   look-alike cannot be mixed into a Latin word), and digits must be ASCII after NFKC normalisation.
3. Reserved terms (`creative_reserved_terms`) are compared on a skeleton: NFKC, combining marks removed, case-folded,
   split into words on anything that is not a letter or digit. A term matches any run of adjacent words whose letters,
   joined, spell it. `_` in a term is a word boundary, so `paid_partnership` matches "Paid partnership",
   "paid-partnership" and "PaidPartnership", and `sponsored` matches "Spon sored" and "S.P.O.N.S.O.R.E.D".

Residual risk, stated rather than hidden: a term spelled with look-alike digits ("sp0nsored") or entirely in another
accepted script's look-alike letters is not caught here. Every creative version is still read by a reviewer before it
can serve.
"""
import unicodedata

from . import policy
from .errors import conflict, invalid

REFUSED_CATEGORIES = {"Cf", "Co", "Cn", "Cs", "Zl", "Zp"}
# Letters and symbols that render as blank space.
INVISIBLE = {0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800, 0x180E, 0x17B4, 0x17B5}
NEWLINES = {"\n", "\r", "\t"}  # validation.clean_text admits these in multi-line fields only


def _script(char):
    """The script a letter belongs to, from its Unicode name (`LATIN SMALL LETTER A` -> `latin`)."""
    try:
        return unicodedata.name(char).split(" ", 1)[0].lower()
    except ValueError:
        return None


def _refuse_invisible(text):
    for char in text:
        category = unicodedata.category(char)
        if (category in REFUSED_CATEGORIES or ord(char) in INVISIBLE
                or (category == "Zs" and char != " ") or (category == "Cc" and char not in NEWLINES)):
            raise invalid()


def _words(text):
    """Runs of letters and digits, in order."""
    return "".join(char if char.isalnum() else " " for char in text).split()


def _refuse_scripts(text):
    accepted = policy.vocabulary("creative_text_scripts")
    for word in _words(text):
        scripts = set()
        for char in word:
            category = unicodedata.category(char)
            if category.startswith("N"):
                if not ("0" <= char <= "9"):
                    raise conflict("script_not_accepted", "Creative text uses characters that are not accepted")
                continue
            scripts.add(_script(char))
        if len(scripts) > 1 or not scripts <= accepted:
            raise conflict("script_not_accepted", "Creative text uses characters that are not accepted")


def skeleton(text):
    """The words reserved terms are compared on: NFKC, combining marks removed, case-folded."""
    decomposed = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text))
    stripped = "".join(char for char in decomposed if not unicodedata.combining(char))
    return _words(unicodedata.normalize("NFKC", stripped).casefold())


def reserved_match(words, terms):
    """True when a run of adjacent words, joined, spells a reserved term (its `_` parts joined)."""
    targets = {term.replace("_", "") for term in terms}
    longest = max(len(target) for target in targets)
    for start in range(len(words)):
        joined = ""
        for word in words[start:]:
            joined += word
            if len(joined) > longest:
                break
            if joined in targets:
                return True
    return False


def check(text):
    """Refuse text that hides characters, mixes scripts or spells a reserved term. `text` is already clean_text'd."""
    _refuse_invisible(text)
    normalised = unicodedata.normalize("NFKC", text)
    _refuse_invisible(normalised)
    _refuse_scripts(normalised)
    if reserved_match(skeleton(normalised), policy.vocabulary("creative_reserved_terms")):
        raise conflict("reserved_term", "Creative text cannot use a reserved term such as the sponsored label")
