"""Find server errors that are new since a baseline snapshot of the sandbox's Error Log (stdlib only).

    python tests/smoke/observe.py snapshot > factory-runs/errorlog-baseline.json
    python tests/smoke/observe.py new --baseline factory-runs/errorlog-baseline.json

Compares Error Log names, not timestamps: Frappe stores naive local datetimes, and entries
written before the setup wizard set the timezone use Frappe's fallback zone (Asia/Kolkata),
so a time filter gives false positives. Prints JSON and exits 0; the factory decides what an
incident is.
"""

import os
import sys

# Python puts this script's folder first on sys.path, and agents write the files next to it: a json.py there would run
# as you in place of the standard library. So the folder leaves sys.path before any other import, and run.py loads by
# its path. site has loaded os and sys before this script starts.
_HERE = os.path.dirname(os.path.realpath(__file__))
sys.path[:] = [p for p in sys.path if os.path.realpath(p or os.curdir) != _HERE]

import argparse  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402

_spec = importlib.util.spec_from_file_location("run", os.path.join(_HERE, "run.py"))
_run = sys.modules["run"] = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_run)
Session, load_env = _run.Session, _run.load_env


def _session() -> Session:
	env = load_env()
	return Session(f"http://localhost:{env.get('HTTP_PORT', '8088')}").login(
		"Administrator", env["ADMIN_PASSWORD"]
	)


def error_log(limit: int = 500) -> list[dict]:
	status, body = _session().call(
		"GET",
		"/api/resource/Error Log",
		query={
			"fields": json.dumps(["name", "creation", "method", "error"]),
			"order_by": "creation desc",
			"limit_page_length": limit,
		},
	)
	if status != 200:
		raise SystemExit(f"Error Log query failed: {status} {str(body)[:200]}")
	rows = []
	for row in body.get("data", []):
		lines = [ln for ln in (row.get("error") or "").strip().splitlines() if ln.strip()]
		rows.append(
			{
				"name": row["name"],
				"creation": row["creation"],
				"method": row.get("method"),
				"error_head": lines[-1][:300] if lines else "",
			}
		)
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
