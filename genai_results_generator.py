"""Score fetched papers with a language model and add them to todays_papers.json.

Uses the OpenAI SDK pointed at the University of Edinburgh ELM gateway. The key is read
from OPENAI_API_KEY (a local .env file, or a GitHub Actions secret).
"""

import json
import os
import re
import time

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
# A 3 minute timeout per call, so a stuck request fails and is retried instead of hanging.
client = OpenAI(
    base_url=os.environ.get("LITBOT_BASE_URL", "https://elm.edina.ac.uk/api/v1"),
    timeout=180,
    max_retries=1,
)
MODEL = os.environ.get("LITBOT_MODEL", "gpt-5.5")

FETCHED_FILE = "todays_fetched_papers.txt"
TODAYS_PAPERS = "todays_papers.json"
SEPARATOR = "-" * 75

# Papers are sent to the model in batches, so one long reply cannot be cut off
# and break the whole run.
BATCH_SIZE = 25

# Papers scoring below this are moved to "Filtered out" on the dashboard.
# Decided here in code, not by the model, so the threshold is always applied.
SCORE_THRESHOLD = 5

VALID_ARCS = {"Arc 1", "Arc 2", "Arc 3", "Arc 4"}
VALID_THEMES = {"R1", "R2", "R3", "R4", "R5"}  # only used for Arc 4 (BioTimeLab)


PROMPT_HEADER = """
You are screening new papers for a PhD researcher in the UKRI CDT in AI for Biomedical Innovation (University of Edinburgh). The PhD, "Finding the Rhythm", develops computational methods for high-resolution, time-resolved metabolomics, to find circadian and other metabolic patterns linked to severe mental illness, especially bipolar disorder. The data are untargeted LC-IM-MS (Agilent 6560 IM-QTOF, positive and negative mode, processed in MZmine and Skyline), sampled every 20 minutes for 24 hours per participant with a U-RHYTHM ambulatory sampling device, in a small cohort that will compare bipolar disorder with healthy controls. Alongside the PhD, the researcher's BioTimeLab project builds skills in machine learning for longitudinal biomedical time series, with a focus on correct evaluation in small, repeated-measures cohorts.

Classify every paper into exactly one Arc. If a paper fits more than one, choose the most specific.

Arc 1, rhythms in omics: computational or statistical methods for detecting, comparing or modelling daily (circadian or diurnal) rhythms in metabolomics, lipidomics or other omics time series, and studies that apply such methods to human or mammalian omics time courses. Includes JTK_CYCLE, RAIN, MetaCycle, cosinor and harmonic regression, differential rhythmicity (CircaCompare, LimoRhyde, dryR), periodograms, and guidance on rhythm analysis.

Arc 2, circadian biology of mood disorders: molecular, metabolic, hormonal or clock-related work on bipolar disorder, depression or severe mental illness, for example clock genes, lithium and the clock, melatonin or cortisol rhythms, metabolite or lipid biomarkers, actigraphy combined with biological measurements. Questionnaire-only sleep or mood studies do not count.

Arc 3, time-course metabolomics processing: data processing and quality control for LC-MS or LC-IM-MS metabolomics, particularly in time-course or longitudinal designs. Includes signal drift and batch correction, QC sample strategies, peak and feature alignment, missing value handling, annotation (including CCS and ion mobility), and MZmine or Skyline workflows.

Arc 4, BioTimeLab (machine learning for longitudinal biomedical time series): also give a "theme":
  R1 validation: participant level, grouped, leave one subject out or nested cross validation; data leakage; selection bias; cross validation for time series or structured data.
  R2 baselines: strong conventional baselines (tree models, penalised regression) versus deep learning on tabular or small data; metrics for imbalanced classes (MCC, balanced accuracy); uncertainty for small samples.
  R3 temporal deep learning: 1D CNN, TCN, LSTM or GRU and attention or Transformer models for time series, and benchmarks comparing them with simple baselines.
  R4 foundation models: pretrained time series foundation models (for example Chronos, MOMENT) and transfer learning, especially when tested on short, sparse or small datasets.
  R5 circadian and metabolomics ML: supervised prediction of circadian phase or state from omics data (ZeitZeiger, TimeSignature type methods), human circadian metabolome studies used for modelling, reporting guidance such as TRIPOD+AI, and analysis of U-RHYTHM, microdialysis or other frequently sampled within-person biomedical data.
  A rhythm DETECTION method belongs in Arc 1; a method that PREDICTS phase or classifies state with machine learning belongs in Arc 4 R5.

None: everything else.

Hard exclusions, always score 0 and Arc None:
Evaluating or benchmarking cognitive abilities of AI models, LLMs or generative systems; language model reasoning, prompting or agents.
Image or video generation.
Forecasting in finance, energy, traffic, weather or retail, unless the paper is a general benchmark of time series methods (then Arc 4 R3, at most 6).

Scoring, 0 to 10:
9 to 10: directly usable for the PhD or BioTimeLab. Examples: a new rhythm analysis method for metabolomics time series; circadian metabolomics in bipolar disorder; drift correction for time-course LC-MS; subject level validation or leakage in repeated measures biomedical data; temporal ML on dense within-person omics data; ML prediction of circadian state from omics; U-RHYTHM data analysed with a real method.
7 to 8: clearly in an Arc but one step removed. Examples: rhythm methods shown on transcriptomics only; circadian clock genes in mood disorders without metabolomics; general LC-MS processing not specific to time courses; benchmarks of temporal architectures; foundation models tested on small datasets; evaluation methods for small, high dimensional data.
5 to 6: useful background. Examples: animal circadian metabolomics; general time series ML with a biomedical example; baseline or metric papers outside biomedicine.
3 to 4: topic overlaps but no usable method or data (for example questionnaire-only sleep studies in bipolar disorder, EHR outcome prediction from static features).
1 to 2: passing link only.
0: hard exclusions and unrelated papers.

Calibration rules:
Judge from the abstract. If the abstract is missing, judge from the title and score conservatively.
Plant, insect or microbial circadian papers score at most 4 unless the method clearly transfers to human omics time series.
Reviews score at most 7 unless they are method guidelines central to an Arc.
Most papers on a normal day should score below 5. Do not inflate scores.
Papers like these define the top of the scale: Saeb et al. 2017 (record-wise vs subject-wise validation), Kapoor and Narayanan 2023 (leakage), Bai et al. 2018 (TCN vs RNN), Zeng et al. 2023 (Transformers vs linear forecasters), Chronos and MOMENT, ZeitZeiger, TimeSignature, Hughes et al. 2017 (rhythm analysis guidelines), Dallmann et al. 2012 and Skene et al. 2018 (human circadian metabolome).

Return valid JSON only, no preamble, no markdown fences, in exactly this structure:

{
  "papers": [
    {
      "title": "exact title from the input",
      "link": "exact link from the input",
      "relevance_score": 0,
      "matched_arc": "Arc 1" or "Arc 2" or "Arc 3" or "Arc 4" or "None",
      "theme": "R1" to "R5" for Arc 4, otherwise "",
      "reason": "one sentence, specific, saying what method, data or finding makes it relevant, or what it lacks",
      "date_fetched": "the DateAdded value from the input"
    }
  ]
}

Return one entry for every paper in the input, in the same order.

Papers to evaluate:

"""


def split_papers(text):
    """Split the fetched text file into one block per paper."""
    blocks = [b.strip() for b in text.split(SEPARATOR)]
    return [b for b in blocks if b.startswith("Title:")]


def parse_json(text):
    """Parse the model's reply, tolerating markdown fences or stray text around the JSON."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise


def score_batch(blocks):
    prompt = PROMPT_HEADER + ("\n" + SEPARATOR + "\n").join(blocks)
    for attempt in range(2):
        try:
            response = client.responses.create(model=MODEL, input=prompt)
            return parse_json(response.output_text).get("papers", [])
        except Exception as exc:  # network error, bad JSON, rate limit
            print(f"Batch failed (attempt {attempt + 1}): {exc!r}", flush=True)
            time.sleep(10)
    print("Skipping this batch; these papers will be fetched again on the next run.")
    return []


def clean_paper(paper):
    """Make every paper match what the dashboard expects, whatever the model returned."""
    try:
        score = int(round(float(paper.get("relevance_score", 0))))
    except (TypeError, ValueError):
        score = 0
    score = max(0, min(10, score))

    arc = str(paper.get("matched_arc") or paper.get("matched_area") or "None").strip()
    arc = " ".join(arc.lower().replace("area", "arc").split()).title()
    if arc not in VALID_ARCS:
        arc = "None"

    theme = str(paper.get("theme") or "").strip().upper()[:2]
    if arc != "Arc 4" or theme not in VALID_THEMES:
        theme = ""

    return {
        "title": str(paper.get("title", "")).strip(),
        "link": str(paper.get("link", "")).strip(),
        "relevance_score": score,
        "matched_arc": arc,
        "theme": theme,
        "filtered": score < SCORE_THRESHOLD or arc == "None",
        "reason": str(paper.get("reason", "")).strip(),
        "date_fetched": str(paper.get("date_fetched", "")),
    }


def normalise(title):
    # Lower case, letters and digits only, so the same paper from two sources
    # ("A title." vs "A title") counts once.
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())


def block_title(block):
    return normalise(block.split("\n", 1)[0].replace("Title:", "", 1))


def main():
    if os.path.exists(FETCHED_FILE):
        with open(FETCHED_FILE, "r", encoding="utf-8") as file:
            blocks = split_papers(file.read())
    else:
        blocks = []

    if not os.path.exists(TODAYS_PAPERS) or os.path.getsize(TODAYS_PAPERS) == 0:
        data = {"papers": []}
    else:
        with open(TODAYS_PAPERS, "r", encoding="utf-8") as file:
            data = json.load(file)

    # Skip papers already scored, so an interrupted run can be restarted without paying twice.
    done = {normalise(p.get("title")) for p in data["papers"]}
    blocks = [b for b in blocks if block_title(b) not in done]

    new_papers = []
    for i in range(0, len(blocks), BATCH_SIZE):
        batch = blocks[i:i + BATCH_SIZE]
        print(f"Scoring papers {i + 1} to {i + len(batch)} of {len(blocks)}", flush=True)
        started = time.time()
        scored = [clean_paper(p) for p in score_batch(batch) if p.get("title")]
        new_papers.extend(scored)
        data["papers"].extend(scored)

        # Save after every batch, so progress is never lost.
        with open(TODAYS_PAPERS, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4)
        print(f"  {len(scored)} scored in {time.time() - started:.0f}s", flush=True)

    kept = sum(not p["filtered"] for p in new_papers)
    print(f"Scored {len(new_papers)} papers, {kept} passed the filter.")


if __name__ == "__main__":
    main()
