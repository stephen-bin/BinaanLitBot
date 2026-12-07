import json
import os

TODAYS_PAPERS = "todays_papers.json"
HISTORY_FILE = "paper_history.json"


def load_json(path):
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return {"papers": []}
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def normalise(title):
    # Same rule as file_fetching.py, so "A  Title" and "a title" count as one paper.
    return " ".join((title or "").lower().split())


todays_json = load_json(TODAYS_PAPERS)
history_json = load_json(HISTORY_FILE)

existing_titles = {normalise(paper["title"]) for paper in history_json["papers"]}

new_papers = []
for paper in todays_json["papers"]:
    key = normalise(paper["title"])
    if key and key not in existing_titles:
        existing_titles.add(key)
        new_papers.append(paper)

history_json["papers"].extend(new_papers)

with open(HISTORY_FILE, "w", encoding="utf-8") as file:
    json.dump(history_json, file, indent=4)

print(f"Added {len(new_papers)} papers to {HISTORY_FILE}.")
