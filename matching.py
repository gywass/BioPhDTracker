"""Decide whether two differently written university/program names mean the same thing."""
import re
import unicodedata

UNI_ALIASES = {
    "ucla": "uc los angeles", "ucsd": "uc san diego", "ucsf": "uc san francisco",
    "ucsb": "uc santa barbara", "ucsc": "uc santa cruz", "ucr": "uc riverside",
    "uci": "uc irvine", "ucd": "uc davis", "ucb": "uc berkeley", "berkeley": "uc berkeley",
    "mit": "massachusetts institute of technology", "caltech": "california institute of technology",
    "uchicago": "university of chicago", "upenn": "university of pennsylvania",
    "penn": "university of pennsylvania", "washu": "washington university st louis",
    "wustl": "washington university st louis", "washington university": "washington university st louis",
    "uiuc": "university of illinois urbana champaign", "nyu": "new york university",
    "jhu": "johns hopkins university", "penn state": "pennsylvania state university",
    "umich": "university of michigan", "university of michigan ann arbor": "university of michigan",
    "unc": "university of north carolina chapel hill",
    "university of north carolina": "university of north carolina chapel hill",
    "unc chapel hill": "university of north carolina chapel hill",
    "uw madison": "university of wisconsin madison", "university of wisconsin": "university of wisconsin madison",
    "ut austin": "university of texas austin", "cu boulder": "university of colorado boulder",
    "uw": "university of washington", "university of washington seattle": "university of washington",
    "university of minnesota twin cities": "university of minnesota",
    "umass amherst": "university of massachusetts amherst", "uconn": "university of connecticut",
    "uva": "university of virginia", "georgia tech": "georgia institute of technology",
    "uga": "university of georgia", "usc": "university of southern california",
    "stony brook": "stony brook university", "suny stony brook": "stony brook university",
    "indiana university bloomington": "indiana university", "ohio state": "ohio state university",
    "columbia university new york": "columbia university",
    "university of maryland college park": "university of maryland",
}

# Word beginnings that stand for one idea ("evolution", "evolutionary").
STEMS = ["evolut", "organism", "biolog", "ecolog", "geophys", "genet", "genom", "neurosci", "neurobiol",
         "molec", "cell", "comput", "bioinform", "immun", "microbi", "biochem", "biophys", "physiol",
         "pharmac", "integrat", "epidemi", "toxicol", "statist", "biomed", "biotech", "behavio", "behavior",
         "conserv", "develop", "environment", "quantit", "struct", "system", "chemi", "pathol", "virol"]
STOP = set("phd ph d doctoral program programme programs graduate group department dept committee on in of and the "
           "for at a an science sciences bioscience biosciences interdepartmental field school track umbrella direct".split())


def norm(text):
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text.replace("&", " and ").replace("'", "")).strip()


def _split_parens(text):
    inner = re.findall(r"\(([^)]*)\)", text or "")
    return re.sub(r"\([^)]*\)", " ", text or ""), [p for chunk in inner for p in re.split(r"[;/]", chunk)]


def uni_keys(name):
    outer, inner = _split_parens(name)
    keys = set()
    for part in [outer] + inner:
        k = re.sub(r"^the ", "", norm(part))
        k = re.sub(r"\b(at|in)\b ?", "", k).strip()
        k = re.sub(r"^university of california\b", "uc", k).strip()
        k = UNI_ALIASES.get(k, k)
        if not k or k in ("uc", "university"):
            continue  # "University of California" alone does not say which campus
        keys.add(k)
        m = re.fullmatch(r"(.+) university", k)
        if m:
            keys.add(m.group(1))
    return keys


def same_university(a, b):
    return bool(uni_keys(a) & uni_keys(b))


def _stem(word):
    for s in STEMS:
        if word.startswith(s):
            return "behavior" if s.startswith("behavio") else s
    return word[:-1] if len(word) > 4 and word.endswith("s") else word


def program_tokens(name):
    return {_stem(w) for w in norm(name).split() if w not in STOP}


def acronyms(name):
    outer, inner = _split_parens(name)
    found = {norm(p).replace(" ", "") for p in inner if re.fullmatch(r"\s*[A-Z][A-Za-z&]{2,6}\s*", p)}
    if re.fullmatch(r"\s*[A-Z][A-Z&]{2,6}\s*", outer):
        found.add(norm(outer).replace(" ", ""))
    words = [w for w in norm(outer).split() if w not in {"phd", "in", "of", "and", "the", "on", "for", "program", "committee", "department"}]
    if len(words) >= 3:
        found.add("".join(w[0] for w in words))
    return {a for a in found if len(a) >= 3}


def program_score(a, b):
    """0 to 1; 1 means the same program."""
    best = 0.0
    if acronyms(a) & acronyms(b):
        best = 0.9
    oa, ob = _split_parens(a)[0], _split_parens(b)[0]
    for x, y in ((oa, ob), (a, b)):
        ta, tb = program_tokens(x), program_tokens(y)
        if ta and tb:
            best = max(best, len(ta & tb) / len(ta | tb))
    return best


def same_program(wanted_names, candidate, threshold=0.75):
    return max((program_score(w, candidate) for w in wanted_names if w), default=0) >= threshold
