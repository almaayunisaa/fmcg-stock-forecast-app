"""Answer the example questions once with the real LLM and save them to data/demo_answers.json.

The API serves these instantly (no LLM call, no quota, no cold-start wait for the model). Run it after copying new
tables and before building the image; only answers whose figures all match the data are kept.

    python scripts/build_demo_answers.py            # uses the LLM keys in .env
    python scripts/build_demo_answers.py --sleep 8  # slower, for tight free-tier per-minute limits
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import agent, data  # noqa: E402
from app.config import settings  # noqa: E402
from app.llm import ChatClient, LLMError, providers_from_env  # noqa: E402
from app.main import example_questions  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sleep", type=float, default=5.0, help="seconds between questions")
    ap.add_argument("--tries", type=int, default=2, help="attempts per question if an answer fails the check")
    a = ap.parse_args()

    store = data.load(settings.data_dir)
    client = ChatClient(providers_from_env(), timeout_s=settings.llm_timeout_s)
    if not client.configured:
        sys.exit("No LLM configured: put GROQ_API_KEY or GEMINI_API_KEY in .env (or set LLM_CHAIN=ollama).")

    out_path = settings.data_dir / "demo_answers.json"
    answers, failed = {}, []
    for i, q in enumerate(example_questions(store)):
        for attempt in range(a.tries):
            if i or attempt:
                time.sleep(a.sleep)
            try:
                r = agent.run(store, client, [{"role": "user", "content": q}])
            except LLMError as e:
                print(f"  LLM error: {e}")
                continue
            if r["grounded"] and r["answer"] and r["tool_calls"]:
                answers[q] = r
                print(f"OK    {q}\n      {r['answer'][:140].replace(chr(10), ' ')}...")
                break
            print(f"retry {q} (grounded={r['grounded']}, tools={len(r['tool_calls'])})")
        else:
            failed.append(q)

    if not answers:
        sys.exit("No answer passed the check; demo_answers.json was not changed.")
    out_path.write_text(json.dumps({
        "as_of_week": store.as_of,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "answers": answers,
    }, indent=2, default=str), encoding="utf-8")
    print(f"\nSaved {len(answers)} answers to {out_path}")
    if failed:
        print("Not saved (they will use the live LLM instead):\n  " + "\n  ".join(failed))


if __name__ == "__main__":
    main()
