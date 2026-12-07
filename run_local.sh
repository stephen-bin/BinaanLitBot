#!/bin/bash
# Test run of the LitBot pipeline on this computer.
# Usage (in Terminal):  cd /path/to/Litbot && bash run_local.sh
#                       bash run_local.sh score   # skip fetching, score what is already fetched
# Output is also saved to litbot_run.log.
set -e
cd "$(dirname "$0")"
{
  echo "=== LitBot local run: $(date) ==="
  if [ ! -d .venv ]; then
    echo "Creating virtual environment .venv"
    python3 -m venv .venv
  fi
  source .venv/bin/activate
  pip install -q --upgrade pip
  pip install -q -r requirements.txt

  if [ "$1" != "score" ]; then
    echo; echo "--- 1. Fetch ---";  python -u file_fetching.py
  fi
  echo; echo "--- 2. Score ---";  python -u genai_results_generator.py
  echo; echo "--- 3. Store ---";  python -u json_database.py
  echo; echo "=== Finished: $(date) ==="
} 2>&1 | tee -a litbot_run.log

echo
echo "Dashboard: http://localhost:8000/  (press Ctrl+C to stop the server)"
( sleep 1 && open "http://localhost:8000/" ) &
python3 -m http.server 8000
