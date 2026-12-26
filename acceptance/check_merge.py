"""Offline contract checks. No production files, network, Codex session or model required."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

def git_reference(case):
    """Limited textual reference only. Semantic checks below use a synthetic enum."""
    b, l, u = (case[k] for k in ("base", "local", "upstream"))
    if l == u or u == b:
        result = l
    elif l == b:
        result = u
    elif None in (b, l, u):
        return "conflict", None
    else:
        with tempfile.TemporaryDirectory(prefix="skillevo-") as folder:
            paths = [Path(folder) / s for s in ("local", "base", "upstream")]
            for path, content in zip(paths, (l,b,u)):
                path.write_bytes(content.encode("utf-8"))
            proc = subprocess.run(
                ["git", "merge-file", "-p", *map(str, paths)],
                capture_output=True, timeout=15, cwd=folder, check=False)
            if 1 <= proc.returncode <= 127:
                return "conflict", None
            if proc.returncode:
                raise RuntimeError(proc.stderr.decode("utf-8", errors="replace"))
            result = proc.stdout.decode("utf-8")
    # Fixture vocabulary only. A production policy must evaluate other rule types too.
    if result and "round=down" in result.splitlines() and "round=up" in case["rules"]:
        return "semantic_conflict", None
    return "clean", result

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--candidate", nargs=argparse.REMAINDER,
                   help="Last argument group, e.g. --candidate python adapter.py")
    args = p.parse_args()
    cases = json.loads(Path(__file__).with_name("merge-cases.json").read_text(encoding="utf-8"))
    failures = 0
    seen = set()
    if not cases:
        raise ValueError("no cases")
    for row in cases:
        key = row["id"]
        if key in seen:
            raise ValueError("duplicate id")
        seen.add(key)
        expected = row["expected"]
        case = {k:row[k] for k in ("base","local","upstream","rules")}
        try:
            if args.candidate is None:
                status, merged = git_reference(case)
            else:
                result = subprocess.run(args.candidate,
                    input=json.dumps(case,ensure_ascii=False).encode("utf-8"),
                    capture_output=True,timeout=30,check=True)
                output = json.loads(result.stdout.decode("utf-8"))
                status, merged = output["status"],output["merged"]
            if (status, merged) != (expected["status"],expected["merged"]):
                raise ValueError(repr((status,merged))+" != "+repr(expected))
            print("PASS", key, status)
        except Exception as exc:
            failures += 1
            print("FAIL", key, str(exc))
    print("candidate" if args.candidate is not None else "reference only",
          len(cases)-failures, "/", len(cases), "passed")
    raise SystemExit(1 if failures else 0)

if __name__ == "__main__":
    main()
