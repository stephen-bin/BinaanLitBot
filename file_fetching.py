"""Fetch new candidate papers for LitBot.

Papers come from four sources:
  * arXiv                       (good for machine learning methods)
  * Semantic Scholar bulk search (all fields)
  * Europe PMC                  (PubMed, PMC, bioRxiv, medRxiv; best for biology)
  * Semantic Scholar recommendations seeded from seed_papers.json ("papers like these")

Keyword searches run in separate streams, each with its own quota, so a busy topic
cannot fill every slot and push out a rare one. A paper must match at least one term
from "constructs" AND at least one term from "methods".

The stream names say which Arc they are mainly meant to feed, but the Arc is always
decided later by the scorer, from the abstract.

Write terms without hyphens ("24 hour", not "24-hour"): in Semantic Scholar's syntax a
leading hyphen means NOT.
"""

import json
import os
import re
import time
from datetime import datetime, timedelta

import requests
import xmltodict


# ---------------------------------------------------------------------------
# Search terms
# ---------------------------------------------------------------------------

# Arc 1, rhythms in omics
CIRCADIAN = [
    "circadian", "diurnal", "daily rhythm", "24 hour rhythm", "time of day",
    "clock gene", "molecular clock", "chronobiology", "rhythmicity", "biological clock",
]
OMICS = [
    "metabolomics", "metabolome", "metabolite", "lipidomics", "proteomics",
    "transcriptomics", "multi omics", "mass spectrometry", "ion mobility", "LC MS",
]
RHYTHM_METHODS = [
    "JTK_CYCLE", "RAIN", "MetaCycle", "cosinor", "harmonic regression",
    "differential rhythmicity", "CircaCompare", "LimoRhyde", "dryR", "rhythm detection",
    "phase estimation", "molecular timetelling", "CYCLOPS", "Lomb Scargle", "periodogram",
]

# Arc 2, circadian biology of mood disorders
MOOD = [
    "bipolar disorder", "bipolar", "mood disorder", "major depressive disorder",
    "lithium", "severe mental illness",
]
MOOD_LINKS = [
    "circadian", "clock gene", "melatonin", "cortisol", "sleep wake", "chronotype",
    "metabolomics", "metabolite", "biomarker", "actigraphy", "lipidomics",
]

# Arc 3, time-course metabolomics processing
TIMECOURSE = [
    "time course", "time series", "time resolved", "longitudinal", "serial samples",
    "repeated sampling", "circadian", "temporal",
]
MS_PROCESSING = [
    "untargeted metabolomics", "LC MS", "ion mobility", "drift correction",
    "batch correction", "batch effect", "signal drift", "peak alignment",
    "feature alignment", "MZmine", "Skyline", "quality control samples",
    "metabolite annotation", "collision cross section", "missing value imputation",
]

# Arc 4, BioTimeLab: ML for longitudinal biomedical time series (PDP themes R1 to R5)
BTL_VALIDATION_DATA = [
    "repeated measures", "longitudinal", "participant level", "subject wise",
    "clustered data", "small sample", "high dimensional", "biomedical", "clinical prediction",
]
BTL_VALIDATION_METHODS = [
    "cross validation", "data leakage", "nested cross validation", "leave one subject out",
    "selection bias", "model evaluation", "reproducibility", "overfitting",
]
BTL_TEMPORAL_DATA = [
    "biomedical time series", "physiological time series", "clinical time series",
    "multivariate time series classification", "metabolomics", "omics", "circadian",
]
BTL_TEMPORAL_METHODS = [
    "temporal convolutional network", "LSTM", "GRU", "transformer", "1D CNN",
    "InceptionTime", "foundation model", "Chronos", "MOMENT", "Gaussian process",
    "neural ODE", "state space model",
]
BTL_SAMPLING = [
    "U-RHYTHM", "microdialysis", "ambulatory sampling", "automated sampling",
    "high frequency sampling", "frequent sampling", "serial sampling", "interstitial fluid",
    "ultradian", "pulsatile", "intensive longitudinal", "time course metabolomics",
    "metabolomics time series", "dense time series",
]
BTL_ML = [
    "time series", "machine learning", "deep learning", "Gaussian process",
    "functional data analysis", "state space model", "mixed effects", "irregularly sampled",
    "missing data imputation", "dynamic time warping", "time series clustering",
    "representation learning", "forecasting", "change point",
]

# Quotas per source. arXiv is only worth asking for machine learning topics.
STREAMS = {
    # Arc 1
    "rhythm_omics":    {"constructs": CIRCADIAN,           "methods": OMICS,                  "arxiv_max": 5,  "s2_max": 50, "epmc_max": 70},
    "rhythm_methods":  {"constructs": CIRCADIAN,           "methods": RHYTHM_METHODS,         "arxiv_max": 15, "s2_max": 30, "epmc_max": 40},
    # Arc 2
    "bipolar_clock":   {"constructs": MOOD,                "methods": MOOD_LINKS,             "arxiv_max": 0,  "s2_max": 40, "epmc_max": 60},
    # Arc 3
    "timecourse_ms":   {"constructs": TIMECOURSE,          "methods": MS_PROCESSING,          "arxiv_max": 0,  "s2_max": 30, "epmc_max": 40},
    # Arc 4, BioTimeLab
    "btl_validation":  {"constructs": BTL_VALIDATION_DATA, "methods": BTL_VALIDATION_METHODS, "arxiv_max": 30, "s2_max": 30, "epmc_max": 20},
    "btl_temporal":    {"constructs": BTL_TEMPORAL_DATA,   "methods": BTL_TEMPORAL_METHODS,   "arxiv_max": 40, "s2_max": 30, "epmc_max": 20},
    "btl_sampling":    {"constructs": BTL_SAMPLING,        "methods": BTL_ML,                 "arxiv_max": 5,  "s2_max": 30, "epmc_max": 40},
}

# "Papers like these": Semantic Scholar recommendations from seed_papers.json.
SEED_FILE = "seed_papers.json"
SEED_RECOMMENDATIONS_MAX = 60

# Only look at papers published in roughly the last two months, so the first run
# does not pull in decades of back catalogue.
LOOKBACK_DAYS = 60

HISTORY_FILE = "paper_history.json"
TODAYS_PAPERS = "todays_papers.json"
OUTPUT_FILE = "todays_fetched_papers.txt"

ARXIV_HEADERS = {"User-Agent": "Litbot/1.0"}

S2_HEADERS = {}
if os.environ.get("S2_API_KEY"):
    S2_HEADERS["x-api-key"] = os.environ["S2_API_KEY"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def normalise(title):
    # Lower case, letters and digits only, so the same paper from two sources
    # ("A title." vs "A title") counts once.
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())


def clean_text(text):
    """Strip HTML tags (Europe PMC titles contain <i> etc.) and collapse whitespace."""
    text = re.sub(r"<[^>]+>", " ", text or "")
    return " ".join(text.split())


def load_json(path):
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return {"papers": []}
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


# ---------------------------------------------------------------------------
# arXiv
# ---------------------------------------------------------------------------

def arxiv_query(constructs, methods):
    return (
        "("
        + " OR ".join(f'abs:"{t}"' for t in constructs)
        + ") AND ("
        + " OR ".join(f'abs:"{t}"' for t in methods)
        + ")"
    )


def fetch_arxiv(query, max_results):
    """Return a list of papers, or None if arXiv failed so the caller can stop
    querying arXiv for the rest of this run instead of hammering it."""
    parameters = {
        "search_query": query,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": max_results,
    }

    try:
        response = requests.get(
            "https://export.arxiv.org/api/query",
            params=parameters,
            headers=ARXIV_HEADERS,
            timeout=30,
        )
    except requests.exceptions.RequestException as exc:
        print(f"arXiv request raised {exc!r}")
        return None

    text = response.text.strip()
    if response.status_code != 200 or not text.startswith("<?xml"):
        print(f"arXiv did not return XML: {text[:200]!r}")
        return None

    dict_answer = xmltodict.parse(text)
    entries = dict_answer.get("feed", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]

    papers = []
    for paper in entries:
        title = clean_text(paper.get("title"))
        link_field = paper.get("link")
        if isinstance(link_field, list):
            link = link_field[0]["@href"]
        elif isinstance(link_field, dict):
            link = link_field["@href"]
        else:
            link = ""
        summary = (paper.get("summary") or "").strip()
        if title:
            papers.append([title, link, summary])
    return papers


# ---------------------------------------------------------------------------
# Semantic Scholar
# ---------------------------------------------------------------------------

def s2_query(constructs, methods):
    # Semantic Scholar bulk syntax: | is OR, whitespace is AND, quotes are phrases.
    return (
        "(" + " | ".join(f'"{t}"' for t in constructs) + ") "
        "(" + " | ".join(f'"{t}"' for t in methods) + ")"
    )


def s2_request(method, url, attempts=3, **kwargs):
    """GET or POST with a short backoff on 429, since the keyless pool is shared and busy."""
    for attempt in range(attempts):
        try:
            response = requests.request(method, url, headers=S2_HEADERS, timeout=30, **kwargs)
        except requests.exceptions.RequestException as exc:
            print(f"Semantic Scholar request raised {exc!r}")
            return None
        if response.status_code == 429:
            wait = 5 * (attempt + 1)
            print(f"Semantic Scholar rate limited, waiting {wait}s")
            time.sleep(wait)
            continue
        return response
    return None


def s2_paper_to_row(paper):
    title = clean_text(paper.get("title"))
    if not title:
        return None
    ids = paper.get("externalIds") or {}
    link = f"https://doi.org/{ids['DOI']}" if ids.get("DOI") else (paper.get("url") or "")
    summary = (paper.get("abstract") or "").strip()
    return [title, link, summary]


def fetch_semantic_scholar(query, max_results):
    url = "https://api.semanticscholar.org/graph/v1/paper/search/bulk"
    since = (datetime.today() - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    params = {
        "query": query,
        "fields": "title,abstract,url,externalIds",
        "sort": "publicationDate:desc",
        "publicationDateOrYear": f"{since}:",
    }

    papers = []
    token = None

    while len(papers) < max_results:
        if token:
            params["token"] = token

        response = s2_request("GET", url, params=params)
        if response is None or response.status_code != 200:
            if response is not None:
                print(f"Semantic Scholar request failed: {response.status_code} {response.text[:200]!r}")
            break

        data = response.json()
        for paper in data.get("data", []):
            row = s2_paper_to_row(paper)
            if row:
                papers.append(row)

        token = data.get("token")
        if not token:
            break

        time.sleep(1)
    return papers[:max_results]


def resolve_seed_ids(seeds):
    """Turn seed entries (DOI:..., ARXIV:..., or a title) into Semantic Scholar paper ids."""
    resolved = []

    with_ids = [s for s in seeds if s.get("id")]
    if with_ids:
        response = s2_request(
            "POST",
            "https://api.semanticscholar.org/graph/v1/paper/batch",
            params={"fields": "paperId,title"},
            json={"ids": [s["id"] for s in with_ids]},
        )
        results = response.json() if response is not None and response.status_code == 200 else [None] * len(with_ids)
        for seed, found in zip(with_ids, results):
            if found and found.get("paperId"):
                resolved.append(found["paperId"])
            elif seed.get("title"):
                seed["_fallback"] = True
            else:
                print(f"Seed not found: {seed['id']}")
        time.sleep(1)

    for seed in seeds:
        if seed.get("id") and not seed.get("_fallback"):
            continue
        response = s2_request(
            "GET",
            "https://api.semanticscholar.org/graph/v1/paper/search/match",
            params={"query": seed["title"], "fields": "paperId"},
        )
        if response is not None and response.status_code == 200:
            matches = response.json().get("data") or []
            if matches:
                resolved.append(matches[0]["paperId"])
                time.sleep(1)
                continue
        print(f"Seed not found: {seed.get('title')}")
        time.sleep(1)

    return resolved


def fetch_seed_recommendations(max_results):
    if not os.path.exists(SEED_FILE):
        return []
    with open(SEED_FILE, "r", encoding="utf-8") as file:
        seeds = [s for s in json.load(file).get("seeds", []) if s.get("use", True)]
    if not seeds:
        return []

    paper_ids = resolve_seed_ids(seeds)
    print(f"[seeds] resolved {len(paper_ids)} of {len(seeds)} seed papers")
    if not paper_ids:
        return []

    response = s2_request(
        "POST",
        "https://api.semanticscholar.org/recommendations/v1/papers",
        params={"fields": "title,abstract,url,externalIds", "limit": max_results},
        json={"positivePaperIds": paper_ids, "negativePaperIds": []},
    )
    if response is None or response.status_code != 200:
        if response is not None:
            print(f"Recommendations request failed: {response.status_code} {response.text[:200]!r}")
        return []

    papers = []
    for paper in response.json().get("recommendedPapers", []):
        row = s2_paper_to_row(paper)
        if row:
            papers.append(row)
    return papers[:max_results]


# ---------------------------------------------------------------------------
# Europe PMC
# ---------------------------------------------------------------------------

def epmc_query(constructs, methods):
    since = (datetime.today() - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    today = datetime.today().strftime("%Y-%m-%d")
    return (
        "(" + " OR ".join(f'TITLE_ABS:"{t}"' for t in constructs) + ") AND "
        "(" + " OR ".join(f'TITLE_ABS:"{t}"' for t in methods) + ") AND "
        f"FIRST_PDATE:[{since} TO {today}]"
    )


def fetch_europe_pmc(query, max_results):
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
    params = {
        "query": query,
        "format": "json",
        "resultType": "core",  # "core" includes abstracts
        "pageSize": min(max_results, 100),
        "sort": "P_PDATE_D desc",
        "cursorMark": "*",
    }

    papers = []
    while len(papers) < max_results:
        try:
            response = requests.get(url, params=params, timeout=30)
        except requests.exceptions.RequestException as exc:
            print(f"Europe PMC request raised {exc!r}")
            break
        if response.status_code != 200:
            print(f"Europe PMC request failed: {response.status_code} {response.text[:200]!r}")
            break

        data = response.json()
        results = data.get("resultList", {}).get("result", [])
        for paper in results:
            title = clean_text(paper.get("title")).rstrip(".")
            if not title:
                continue
            if paper.get("doi"):
                link = f"https://doi.org/{paper['doi']}"
            else:
                link = f"https://europepmc.org/article/{paper.get('source', 'MED')}/{paper.get('id', '')}"
            summary = clean_text(paper.get("abstractText"))
            papers.append([title, link, summary])

        next_cursor = data.get("nextCursorMark")
        if not results or not next_cursor or next_cursor == params["cursorMark"]:
            break
        params["cursorMark"] = next_cursor
        time.sleep(0.5)

    return papers[:max_results]


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    history_json = load_json(HISTORY_FILE)
    todays_json = load_json(TODAYS_PAPERS)

    already_seen = {normalise(p["title"]) for p in history_json["papers"]}
    already_seen |= {normalise(p["title"]) for p in todays_json["papers"]}

    all_papers = []
    arxiv_ok = True

    for name, stream in STREAMS.items():
        constructs, methods = stream["constructs"], stream["methods"]

        arxiv_papers = []
        if arxiv_ok and stream["arxiv_max"] > 0:
            arxiv_papers = fetch_arxiv(arxiv_query(constructs, methods), stream["arxiv_max"])
            if arxiv_papers is None:
                arxiv_ok = False
                arxiv_papers = []
                print("Skipping arXiv for the rest of this run")
            time.sleep(3)  # arXiv asks for at least 3 seconds between calls

        s2_papers = fetch_semantic_scholar(s2_query(constructs, methods), stream["s2_max"])
        epmc_papers = fetch_europe_pmc(epmc_query(constructs, methods), stream["epmc_max"])

        print(f"[{name}] arXiv: {len(arxiv_papers)}  Semantic Scholar: {len(s2_papers)}  Europe PMC: {len(epmc_papers)}")
        all_papers.extend(arxiv_papers + s2_papers + epmc_papers)

    seed_papers = fetch_seed_recommendations(SEED_RECOMMENDATIONS_MAX)
    print(f"[seeds] recommendations: {len(seed_papers)}")
    all_papers.extend(seed_papers)

    seen_this_run = set()
    written = 0
    now = datetime.today().strftime("%Y-%m-%d %H:%M:%S")

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for title, link, summary in all_papers:
            key = normalise(title)
            if key in already_seen or key in seen_this_run:
                continue
            seen_this_run.add(key)
            written += 1

            f.write(f"Title: {title}\n")
            f.write(f"Link: {link}\n")
            f.write(f"Summary: {summary}\n")
            f.write(f"DateAdded: {now}\n")
            f.write("---------------------------------------------------------------------------\n")

    print(f"New papers written: {written}")


if __name__ == "__main__":
    main()
