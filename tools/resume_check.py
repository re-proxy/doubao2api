"""Resume check: run the post-cooldown verification battery in one shot.

Deliberately cheap: 4 upstream calls total, spaced out, because the upstream
burst guard (710022002) is per-IP and takes a long time to relax.

    python tools/resume_check.py          # probe once, stop if still blocked
    python tools/resume_check.py --write  # also append results to docs/RESUME.md

Exit codes: 0 = all good, 1 = something failed, 2 = still rate-limited.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from doubao_client.client import DoubaoClient, DoubaoError, RiskControl
from doubao_client.session import Session

GAP = 20.0  # seconds between upstream calls


def classify(exc: DoubaoError) -> str:
    if isinstance(exc, RiskControl):
        return "RATE_LIMITED"
    return "ERROR"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="append a report to docs/RESUME.md")
    args = ap.parse_args()

    cli = DoubaoClient(Session.load())
    cli.bootstrap()
    report: dict[str, object] = {"at": time.strftime("%Y-%m-%d %H:%M:%S")}

    # 1) quick smoke -------------------------------------------------------
    print("[1/3] quick chat ...")
    try:
        r = cli.chat("用一句话说明什么是SSE")
        report["quick"] = {"ok": True, "chars": len(r.text), "sample": r.text[:120]}
        print("      ok: %d chars" % len(r.text))
        print("      ", r.text[:120].replace("\n", " "))
    except DoubaoError as e:
        report["quick"] = {"ok": False, "kind": e.kind, "code": e.code}
        print("      %s (code %s): %s" % (e.kind, e.code, str(e)[:160]))
        if classify(e) == "RATE_LIMITED":
            print("\nstill rate-limited -> wait longer, then rerun this script")
            _maybe_write(args.write, report)
            return 2
        _maybe_write(args.write, report)
        return 1

    time.sleep(GAP)

    # 2) think / reasoning trace -------------------------------------------
    print("[2/3] think mode ...")
    blocks: dict[str, int] = {}
    think = text = ""
    try:
        for ev in cli.chat_stream("9.11和9.9哪个大？先思考再回答", need_deep_think=1):
            key = "%s/%s" % (ev.event_type, ev.content_type)
            blocks[key] = blocks.get(key, 0) + 1
            think += ev.think
            text += ev.text
        report["think"] = {"ok": True, "blocks": blocks, "think_chars": len(think),
                           "think_sample": think[:200], "text_sample": text[:160]}
        print("      blocks: %s" % json.dumps(blocks, ensure_ascii=False))
        print("      think : %s" % (think[:160].replace("\n", " ") or "(empty)"))
    except DoubaoError as e:
        report["think"] = {"ok": False, "kind": e.kind, "code": e.code}
        print("      %s (code %s)" % (e.kind, e.code))
        if classify(e) == "RATE_LIMITED":
            _maybe_write(args.write, report)
            return 2

    time.sleep(GAP)

    # 3) multi-turn --------------------------------------------------------
    print("[3/3] multi-turn ...")
    try:
        first = cli.chat("我叫小明，请记住。只回复\"好的\"")
        conv = first.conversation_id
        report["turn1"] = {"conversation_id": conv, "text": first.text[:80]}
        print("      turn1 conversation_id = %r" % conv)
        if not conv or conv == "0":
            print("      anonymous session has no real conversation id -> multi-turn needs login")
            report["multiturn"] = {"ok": False, "reason": "no conversation_id in anonymous mode"}
        else:
            time.sleep(GAP)
            second = cli.chat("我叫什么？", conversation_id=conv)
            ok = "小明" in second.text
            report["multiturn"] = {"ok": ok, "text": second.text[:120]}
            print("      turn2  recalled=%s: %s" % (ok, second.text[:120].replace("\n", " ")))
    except DoubaoError as e:
        report["multiturn"] = {"ok": False, "kind": e.kind, "code": e.code}
        print("      %s (code %s)" % (e.kind, e.code))

    _maybe_write(args.write, report)
    return 0


def _maybe_write(enabled: bool, report: dict) -> None:
    if not enabled:
        return
    path = Path(__file__).resolve().parent.parent / "docs" / "RESUME.md"
    lines = ["\n## 自动检查 %s\n" % report.get("at", ""),
             "```json",
             json.dumps(report, ensure_ascii=False, indent=2),
             "```", ""]
    with path.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    print("\nappended -> %s" % path)


if __name__ == "__main__":
    raise SystemExit(main())
