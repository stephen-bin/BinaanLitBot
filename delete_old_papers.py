import datetime
import json
import os

MAX_AGE_DAYS = 180  # about six months
history_file = "paper_history.json"

if os.path.exists(history_file):
    with open(history_file, "r") as file:
        history_json = json.load(file)
else:
    history_json = {"papers": []}

cutoff = datetime.datetime.today() - datetime.timedelta(days=MAX_AGE_DAYS)


def is_recent(paper):
    try:
        fetched = datetime.datetime.strptime(paper["date_fetched"], "%Y-%m-%d %H:%M:%S")
    except (KeyError, TypeError, ValueError):
        return True  # keep anything with an unreadable date rather than lose it
    return fetched >= cutoff


kept = [paper for paper in history_json["papers"] if is_recent(paper)]
papers_deleted = len(history_json["papers"]) - len(kept)

if papers_deleted > 0:
    history_json["papers"] = kept
    with open(history_file, "w") as file:
        json.dump(history_json, file, indent=4)

print(f"Deleted {papers_deleted} papers older than {MAX_AGE_DAYS} days.")
