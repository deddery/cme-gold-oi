"""Weekly delivery: archive every new CFTC gold snapshot, publish and notify once."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from app.cftc import CotError, fetch_rows_since, normalize, validate
from app.config import COT_DOCS_DIR, COT_PARSED_DIR
from app.cot_report import summarize
from app.cot_cycle import history, message, write_chart
from app.notify import send_telegram
from app.site import write_cot_dashboard

# The final pre-transition archive entry is 2026-12-08. Requery from the
# following day to catch omitted snapshots even if a newer date exists locally.
ARCHIVE_SINCE = date(2026, 12, 9)


def main() -> None:
    now = datetime.now(timezone.utc)
    today = now.astimezone(ZoneInfo("America/New_York")).date()
    archived = {
        path.stem: path
        for path in COT_PARSED_DIR.glob("????-??-??.json")
        if path.is_file()
    }
    latest_archived = max(archived, default="")
    source_rows = fetch_rows_since(ARCHIVE_SINCE)
    if not source_rows and latest_archived >= ARCHIVE_SINCE.isoformat():
        raise CotError("CFTC returned no rows for a previously populated archive window")

    pending = {}
    # Validate the whole batch before writing anything, including on a late
    # source error. Archived snapshots are never overwritten by this job.
    for raw in source_rows:
        try:
            row = normalize(raw)
            report_date = row["report_date"]
            snapshot = date.fromisoformat(report_date)
            if report_date != snapshot.isoformat() or not ARCHIVE_SINCE <= snapshot <= today:
                raise CotError(f"CFTC snapshot is outside the expected date window: {report_date}")
            if report_date in archived:
                continue
            summary = summarize(validate(row))
        except (TypeError, ValueError) as error:
            raise CotError("CFTC row contains an invalid date or position") from error
        if report_date in pending and pending[report_date] != summary:
            raise CotError(f"CFTC returned conflicting snapshots for {report_date}")
        pending[report_date] = summary

    if not pending:
        print("No missing CFTC COT snapshots; nothing to do")
        return

    COT_PARSED_DIR.mkdir(parents=True, exist_ok=True)
    generated_at = now.strftime("%Y-%m-%d %H:%M")
    payloads = {}
    for report_date, summary in sorted(pending.items()):
        payload = {"report_date": report_date, "generated_at": generated_at, "summary": summary}
        path = COT_PARSED_DIR / f"{report_date}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payloads[report_date] = payload

    newest = max(pending)
    latest = max(newest, latest_archived)
    payload = payloads[latest] if latest in payloads else json.loads(archived[latest].read_text(encoding="utf-8"))
    write_cot_dashboard(COT_DOCS_DIR, payload)
    rows = history(COT_PARSED_DIR, payload["summary"])
    write_chart(COT_DOCS_DIR / f"cycle-15-{latest}.svg", rows)
    print(f"Archived CFTC COT gold snapshots: {', '.join(sorted(pending))}")
    if latest == newest:
        send_telegram(message(rows))
        print(f"Published CFTC COT gold report for {latest}")
    else:
        print(f"Filled archive gaps without re-notifying for {latest}")


if __name__ == "__main__":
    try:
        main()
    except CotError as error:
        raise SystemExit(f"CFTC COT fetch stopped safely: {error}")
