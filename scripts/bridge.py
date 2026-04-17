import json
import subprocess
from pathlib import Path

BRIDGE_SCRIPT_PATH = Path(__file__).with_name("notes_bridge.js")


def run_bridge(
    mode,
    subprocess_run=None,
    output=None,
    account=None,
    folder=None,
    count_notes=False,
    summaries=None,
    include_plaintext=False,
    note_id=None,
    note_ids=None,
    profile=False,
):
    subprocess_run = subprocess_run or subprocess.run
    argv = ["osascript", "-l", "JavaScript", str(BRIDGE_SCRIPT_PATH), mode]
    if count_notes:
        argv.append("--count-notes")
    if profile:
        argv.append("--profile")
    if include_plaintext:
        argv.append("--include-plaintext")
    if summaries:
        argv.extend(["--summaries-json", json.dumps(summaries, ensure_ascii=False)])
    if account:
        argv.extend(["--account", account])
    if folder:
        argv.extend(["--folder", folder])
    if note_id:
        argv.extend(["--note-id", note_id])
    for batch_note_id in note_ids or []:
        argv.extend(["--note-id", batch_note_id])
    result = subprocess_run(argv, capture_output=True, text=True)
    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        stdout = (result.stdout or "").strip()
        details = stderr or stdout or f"osascript exited with status {result.returncode}"
        if "Connection invalid" in details or "(-1701)" in details:
            raise RuntimeError(
                "Apple Events automation is unavailable in this execution environment. "
                "Run this tool from a normal macOS login session, grant automation access "
                "to your terminal or agent host, then retry.\n"
                f"Original error:\n{details}"
            )
        raise RuntimeError(f"Notes bridge failed: {details}")
    payload = json.loads(result.stdout)
    if "accounts" not in payload and "notes" not in payload and "note" not in payload:
        raise ValueError("Bridge payload missing expected top-level keys")
    return payload
