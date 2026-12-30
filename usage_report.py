"""Read-only T3 cache adapter. No transcript content or API calls."""
import argparse
import collections
import datetime
import json
import pathlib
import sqlite3

DATA = pathlib.Path.home()/".t3/userdata"


def connection():
    return sqlite3.connect((DATA/"statev2.sqlite").as_uri()+"?mode=ro", uri=True, timeout=1)


def context_tokens(thread_id):
    try:
        with connection() as db:
            row = db.execute("""SELECT json_extract(payload_json, '$.contextUsage.usedTokens')
                FROM orchestration_v2_projection_provider_threads WHERE thread_id=?
                ORDER BY updated_at DESC LIMIT 1""", (thread_id,)).fetchone()
            return int(row[0]) if row and row[0] is not None else None
    except (sqlite3.Error, TypeError, ValueError):
        return None


def records():
    codex = json.loads((DATA/"usage-scan-cache-v23.json").read_text())
    for file in codex["files"].values():
        if file.get("p") == "codex":
            for r in file.get("r", []):
                if not r[8]:
                    continue
                _, native, response = json.loads(r[8])
                yield native, response, codex["models"][r[1]], r
    agy = json.loads((DATA/"usage-antigravity-cache-v1.json").read_text())
    for file in agy["databases"].values():
        models = dict(file["m"])
        for r in file["c"]:
            if r[11] == 2:
                yield agy["strings"][r[2]], r[8], agy["strings"][models.get(r[9], r[1])], r


def aggregate(rows, ids, start, end):
    seen = set()
    out = collections.defaultdict(collections.Counter)
    for native, response, model, row in rows:
        if not start <= row[0]/1000 < end or (native, response) in seen:
            continue
        seen.add((native, response))
        scope = "t3" if native in ids else "other_or_unmatched"
        out[f"{scope}/{model}/{native}"].update(requests=1, uncached=row[3], cached=row[4], output=row[6])
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", type=datetime.datetime.fromisoformat, required=True)
    parser.add_argument("--until", type=datetime.datetime.fromisoformat, default=datetime.datetime.now())
    args = parser.parse_args()
    with connection() as db:
        ids = {r[0] for r in db.execute("""SELECT json_extract(payload_json,'$.nativeThreadRef.nativeId')
            FROM orchestration_v2_projection_provider_threads""") if r[0]}
    print(json.dumps(aggregate(records(), ids, args.since.timestamp(), args.until.timestamp()), indent=2))
