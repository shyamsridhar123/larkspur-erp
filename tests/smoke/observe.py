"""Find server errors that are new since a baseline snapshot of the sandbox's Error Log (stdlib only).

    python tests/smoke/observe.py snapshot > factory-runs/errorlog-baseline.json
    python tests/smoke/observe.py new --baseline factory-runs/errorlog-baseline.json

Compares Error Log names, not timestamps: Frappe stores naive local datetimes, and entries
written before the setup wizard set the timezone use Frappe's fallback zone (Asia/Kolkata),
so a time filter gives false positives. Prints JSON and exits 0; the factory decides what an
incident is.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import Session, load_env  # noqa: E402


def _session() -> Session:
    env = load_env()
    return Session(f"http://localhost:{env.get('HTTP_PORT', '8088')}").login("Administrator", env["ADMIN_PASSWORD"])


def error_log(limit: int = 500) -> list[dict]:
    status, body = _session().call("GET", "/api/resource/Error Log", query={
        "fields": json.dumps(["name", "creation", "method", "error"]),
        "order_by": "creation desc",
        "limit_page_length": limit,
    })
    if status != 200:
        raise SystemExit(f"Error Log query failed: {status} {str(body)[:200]}")
    rows = []
    for row in body.get("data", []):
        lines = [ln for ln in (row.get("error") or "").strip().splitlines() if ln.strip()]
        rows.append({"name": row["name"], "creation": row["creation"], "method": row.get("method"),
                     "error_head": lines[-1][:300] if lines else ""})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("snapshot")
    new = sub.add_parser("new")
    new.add_argument("--baseline", required=True)
    args = ap.parse_args()
    rows = error_log()
    if args.cmd == "snapshot":
        print(json.dumps(sorted(r["name"] for r in rows)))
        return 0
    known = set(json.loads(Path(args.baseline).read_text(encoding="utf-8")))
    print(json.dumps([r for r in rows if r["name"] not in known], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
