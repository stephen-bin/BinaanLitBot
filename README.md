# LitBot

<img src="litbot.png" alt="LitBot logo" width="400">

LitBot is an automated literature screening pipeline. Twice a day it searches arXiv, Semantic Scholar and Europe PMC, scores each new paper for relevance with a language model, keeps a six-month history, and publishes two dashboards on GitHub Pages: today's results and a searchable archive.

This copy is configured for a PhD on circadian rhythms in time-resolved metabolomics and bipolar disorder ("Finding the Rhythm"), and for BioTimeLab, a project on machine learning for longitudinal biomedical time series. It is adapted from [Farhad Aghayev's LitBot](https://github.com/farhadfreestyle/Litbot).

## What it looks for

Every paper is put into one of four Arcs (or None):

| Arc | Dashboard name | Covers |
|---|---|---|
| Arc 1 | Rhythms in omics | Methods to detect, compare or model daily rhythms in metabolomics and other omics time series |
| Arc 2 | Circadian & bipolar | Clock, melatonin, cortisol and metabolite work in bipolar disorder and other mood disorders |
| Arc 3 | Time-course metabolomics | LC-(IM)-MS processing for time-course designs: drift and batch correction, alignment, annotation, MZmine, Skyline |
| Arc 4 | BioTimeLab | Machine learning for longitudinal biomedical time series, tagged with a reading theme |

BioTimeLab papers also get a theme that matches the Personal Development Plan's reading list:

| Theme | Activity | Covers |
|---|---|---|
| R1 Validation | A1 | Grouped, leave-one-subject-out and nested cross-validation; leakage; selection bias |
| R2 Baselines | A2 | Tree models vs deep learning; metrics for imbalanced classes; small-sample uncertainty |
| R3 Temporal DL | A3 | 1D CNN, TCN, LSTM/GRU, attention models and their benchmarks |
| R4 Foundation models | A3 | Chronos, MOMENT and other pretrained time-series models |
| R5 Circadian ML | A4 | Predicting circadian state from omics, circadian metabolome studies, TRIPOD+AI, U-RHYTHM data |

Papers scoring under 5, or with no Arc, are moved to the "Filtered out" section.

## How it works

1. **Fetch.** `file_fetching.py` runs several keyword streams against arXiv, Semantic Scholar and Europe PMC (which covers PubMed, PMC, bioRxiv and medRxiv), limited to roughly the last 60 days. It also asks Semantic Scholar for papers similar to the seed papers in `seed_papers.json`. Papers already seen are skipped. New ones go to `todays_fetched_papers.txt`.
2. **Score.** `genai_results_generator.py` sends the papers to the model in batches of 25 and writes the score, Arc, theme and reason for each one to `todays_papers.json`.
3. **Store.** `json_database.py` adds today's papers to `paper_history.json`.
4. **Clean.** `daily_cleaner.py` empties the day's files every night. `delete_old_papers.py` removes history entries older than 180 days once a month.

`dashboard.html` shows `todays_papers.json` and `archive.html` shows `paper_history.json`. Both are plain HTML that load the JSON in the browser, so GitHub Pages can host them without a build step. `index.html` redirects to the dashboard.

## Changing what it fetches

- **Search terms:** edit the term lists and the `STREAMS` quotas at the top of `file_fetching.py`. A paper must match one term from `constructs` AND one from `methods`. Write terms without hyphens at the start of a word ("24 hour", not "24-hour"), because Semantic Scholar reads a leading hyphen as NOT.
- **Seed papers:** add or remove entries in `seed_papers.json`. Use `DOI:...`, `ARXIV:...` or `PMID:...` as the id, plus a title as a fallback. Set `"use": false` to switch a seed off.
- **Scoring rules:** edit `PROMPT_HEADER` in `genai_results_generator.py`. Keep the JSON field names (`title`, `link`, `relevance_score`, `matched_arc`, `theme`, `reason`, `date_fetched`), since the dashboards rely on them.
- **Model:** the scorer uses the University of Edinburgh ELM gateway and `gpt-5.5`. Set the `LITBOT_MODEL` or `LITBOT_BASE_URL` environment variables to change them.

## Setup

1. Install Python 3.11 or later, then `pip install -r requirements.txt`.
2. Create a `.env` file in the project folder containing your ELM API key. It is gitignored and must never be committed:
   ```
   OPENAI_API_KEY=your-api-key-here
   ```
3. Optional: get a free Semantic Scholar API key for higher rate limits and add `S2_API_KEY=...` to `.env`.

### Running locally

```
python file_fetching.py
python genai_results_generator.py
python json_database.py
python -m http.server 8000
```

Then open `http://localhost:8000/`. Opening the HTML files by double-clicking does not work, because browsers block local file reads.

## Automation and hosting on GitHub

The workflows in `.github/workflows/` run on GitHub's servers, so your computer does not need to be on:

- `litbot-pipeline.yml`: fetch, score and store at 03:00 and 11:00 UTC.
- `litbot-daily-cleaner.yml`: empties the day's files at 22:50 UTC.
- `litbot-cleanup.yml`: prunes the history on the 1st of each month.

To set it up:

1. Create a new **public** repository on GitHub (Pages is free only for public repos), then push this folder to it.
2. In Settings → Secrets and variables → Actions, add `OPENAI_API_KEY` (your ELM key) and, optionally, `S2_API_KEY`.
3. In Settings → Pages, choose "Deploy from a branch", branch `main`, folder `/ (root)`.
4. In the Actions tab, open "LitBot pipeline" and click **Run workflow** to test it.

The dashboards are then at `https://<your-username>.github.io/<repository>/`. Because the repository is public, the search terms and paper lists are public too.

Cron times are in UTC and GitHub may start scheduled runs several minutes late.

## Security

Never commit `.env`. If a key is ever committed, even briefly, treat it as leaked and replace it: deleting it in a later commit does not remove it from the history.

## Files

| File | Purpose |
|---|---|
| `file_fetching.py` | Searches arXiv, Semantic Scholar and Europe PMC, plus seed-paper recommendations |
| `seed_papers.json` | Seed papers for the "papers like these" stream |
| `genai_results_generator.py` | Scores papers in batches with the language model |
| `json_database.py` | Adds scored papers to the history |
| `daily_cleaner.py` | Empties the day's files |
| `delete_old_papers.py` | Removes history entries older than 180 days |
| `todays_papers.json` | The latest run's scored papers |
| `paper_history.json` | Every paper screened in the last six months |
| `index.html`, `dashboard.html`, `archive.html` | The web pages |
| `requirements.txt` | Python dependencies |
| `.github/workflows/` | GitHub Actions schedules |
