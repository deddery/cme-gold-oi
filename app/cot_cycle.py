"""A rolling 15-report positioning view for COMEX Gold COT (Combined)."""
from __future__ import annotations

import json
from datetime import date
from html import escape
from pathlib import Path

GRAPH_BASE = "https://deddery.github.io/cme-gold-oi/cot"
SOURCE_URL = "https://publicreporting.cftc.gov/Commitments-of-Traders/Disaggregated-Combined/kh3c-gbw2"
MM, PROD, SWAP = "managed_money", "producer_merchant", "swap_dealers"
METRICS = (
    ("Managed Money net", MM, "#DCB769"),
    ("Total Open Interest", "oi", "#67D9E2"),
    ("Producer / Merchant net", PROD, "#FFAA88"),
    ("Swap Dealers net", SWAP, "#ABD0FF"),
)


def n(value: int) -> str:
    return f"{value:+,}"


def metric(row: dict, key: str) -> int:
    return row["open_interest"] if key == "oi" else row["categories"][key]["net"]


def history(directory: Path, current: dict) -> list[dict]:
    """Use distinct dated observations through the supplied current report."""
    today = date.fromisoformat(current["report_date"])
    saved = {today: current}
    for path in sorted(directory.glob("*.json"), reverse=True):
        try:
            day = date.fromisoformat(path.stem)
            if day >= today:
                continue
            row = json.loads(path.read_text(encoding="utf-8"))["summary"]
            if row["report_date"] != day.isoformat() or metric(row, "oi") <= 0:
                raise ValueError("date or OI")
            for key in (MM, PROD, SWAP):
                item = row["categories"][key]
                if item["net"] != item["long"] - item["short"]:
                    raise ValueError("inconsistent net")
            saved[day] = row
        except (KeyError, TypeError, ValueError, OSError):
            print(f"Skipping invalid historical COT report: {path.name}")
        if len(saved) >= 15:
            break
    return [saved[k] for k in sorted(saved)]


def _latest_per_week(rows: list[dict]) -> list[dict]:
    weeks = {}
    for row in rows:
        y, w, _ = date.fromisoformat(row["report_date"]).isocalendar()
        weeks[y, w] = row
    return list(weeks.values())


def regime(rows: list[dict]) -> str:
    weeks = _latest_per_week(rows)
    consecutive = False
    if len(weeks) >= 3:
        day = [date.fromisoformat(r["report_date"]) for r in weeks[-3:]]
        monday = [d.toordinal() - d.weekday() for d in day]
        consecutive = monday[2] - monday[1] == monday[1] - monday[0] == 7
    if consecutive:
        a, b, c = weeks[-3:]
        if all(metric(a, k) < metric(b, k) < metric(c, k) for k in (MM, "oi")):
            return "สถานะฟื้นต่อเนื่อง: MM Net และ OI เพิ่ม 2 สัปดาห์ติด"
        if all(metric(a, k) > metric(b, k) > metric(c, k) for k in (MM, "oi")):
            return "สถานะหดตัวต่อเนื่อง: MM Net และ OI ลด 2 สัปดาห์ติด"
    mm, oi = rows[-1]["categories"][MM]["net_change"], rows[-1]["change_open_interest"]
    if mm > 0 and oi > 0:
        return "MM Net และ OI เพิ่มในฉบับล่าสุด รอดูความต่อเนื่อง"
    if mm < 0 and oi < 0:
        return "MM Net และ OI ลดในฉบับล่าสุด รอดูความต่อเนื่อง"
    return "MM Net กับ OI ยังไม่ไปทางเดียวกัน หรืออย่างน้อยหนึ่งตัวทรงตัว"


def _mm_legs(row: dict, previous: dict | None) -> str:
    current = row["categories"][MM]
    long_change, short_change = current.get("change_long"), current.get("change_short")
    label = "เทียบฉบับก่อน"
    if long_change is None or short_change is None:
        if not previous:
            return "ยังไม่มีข้อมูล Long/Short ฉบับก่อนให้แยกที่มาของ Net"
        prior = previous["categories"][MM]
        long_change, short_change = current["long"] - prior["long"], current["short"] - prior["short"]
        label = f"เทียบไฟล์ {previous['report_date']}"
    if abs(long_change) > abs(short_change):
        driver = "ขา Long เปลี่ยนมากกว่า"
    elif abs(long_change) < abs(short_change):
        driver = "ขา Short เปลี่ยนมากกว่า"
    else:
        driver = "สองขาเปลี่ยนขนาดเท่ากัน"
    return (f"Long {current['long']:,} ({n(long_change)}) / Short "
            f"{current['short']:,} ({n(short_change)})\n{label}: {driver}")


def _anchor(row: dict) -> str:
    return (f"{row['report_date']}: MM {n(metric(row, MM))} | "
            f"OI {metric(row, 'oi'):,} | Producer {n(metric(row, PROD))}")


def message(rows: list[dict]) -> str:
    cur = rows[-1]
    categories = cur["categories"]
    peak = max(range(len(rows)), key=lambda i: metric(rows[i], MM))
    trough = min(range(peak, len(rows)), key=lambda i: metric(rows[i], MM))
    low_index = min(range(len(rows)), key=lambda i: metric(rows[i], "oi"))
    dates = f"{rows[0]['report_date']} ถึง {cur['report_date']}"
    opening = [
        f"<b>Gold COT | {cur['report_date']}</b>",
        "COMEX Gold • Futures + Options Combined • หน่วย: สัญญา",
        "",
        "<b>1. ฉบับล่าสุด</b>",
        f"OI {cur['open_interest']:,} ({n(cur['change_open_interest'])})",
        f"Managed Money Net {n(metric(cur, MM))} ({n(categories[MM]['net_change'])})",
        _mm_legs(cur, rows[-2] if len(rows) > 1 else None),
        f"Producer/Merchant Net {n(metric(cur, PROD))} ({n(categories[PROD]['net_change'])})",
        f"Swap Dealers Net {n(metric(cur, SWAP))} ({n(categories[SWAP]['net_change'])})",
        "",
        f"<b>2. ย้อนหลัง {len(rows)} ฉบับ ({dates})</b>",
    ]
    if len(rows) >= 2:
        opening.append("จุดสูงสุดของ MM Net: " + _anchor(rows[peak]))
        if trough > peak:
            opening.append("จุดต่ำหลังยอดของ MM Net: " + _anchor(rows[trough]))
            opening.append(f"ยอดถึงจุดต่ำ: MM {n(metric(rows[trough], MM)-metric(rows[peak], MM))} / "
                           f"OI {n(metric(rows[trough], 'oi')-metric(rows[peak], 'oi'))}")
            if trough < len(rows) - 1:
                opening.append(f"จากจุดต่ำถึงล่าสุด: MM {n(metric(cur, MM)-metric(rows[trough], MM))} / "
                               f"OI {n(metric(cur, 'oi')-metric(rows[trough], 'oi'))}")
        else:
            opening.append("ยังไม่เห็นจุดต่ำหลังยอด MM Net ในช่วงนี้")
        if low_index != trough:
            opening.append(f"OI ต่ำสุดในช่วง: {metric(rows[low_index], 'oi'):,} ณ {rows[low_index]['report_date']}")
    opening.extend(["", "<b>3. การเปลี่ยนแปลง 3 ฉบับล่าสุด</b>"])
    for row in rows[-3:]:
        opening.append(f"{row['report_date']}: MM {n(row['categories'][MM]['net_change'])} / "
                       f"OI {n(row['change_open_interest'])} / Producer {n(row['categories'][PROD]['net_change'])} / "
                       f"Swap {n(row['categories'][SWAP]['net_change'])}")
    opening.extend([
        "",
        "<b>สถานะ:</b> " + regime(rows),
        "<b>เช็กสัปดาห์หน้า</b>",
        "• MM Net กับ OI เพิ่มต่อ: ดูว่า Long เพิ่มหรือ Short ลด แล้วเทียบราคาสัญญาเดียวกัน",
        "• MM Net เพิ่มแต่ OI ลด: เช็ก Short covering และการย้ายเดือนสัญญา",
        "• MM Net กับ OI ลดพร้อมกัน: เช็กการลดสถานะและปฏิกิริยาราคา",
        "• Producer หรือ Swap เปลี่ยนแรง: เทียบกรอบย้อนหลัง ไม่เดาแรงจูงใจของกลุ่ม",
        "",
        "COT บอกสถานะย้อนหลัง ไม่ยืนยัน Rally ราคา เงินไหลเข้า หรือจุดกลับตัว",
        f'<a href="{GRAPH_BASE}/cycle-15-{cur["report_date"]}.svg">เปิดกราฟย้อนหลัง</a> | <a href="{SOURCE_URL}">ข้อมูล CFTC</a>',
    ])
    result = "\n".join(opening)
    if len(result.encode("utf-16-le")) // 2 > 4000:
        raise ValueError("COT message exceeds safe Telegram length")
    return result


def write_chart(destination: Path, rows: list[dict]) -> None:
    width, height = 1100, 840
    days = [date.fromisoformat(r["report_date"]) for r in rows]
    span = max(1, (days[-1] - days[0]).days)
    xs = [105 + 746 * (day - days[0]).days / span for day in days]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        '<title>COMEX Gold COT positioning</title>',
        '<rect width="1100" height="840" fill="#09182C"/>',
        '<g font-family="Arial,sans-serif">',
        '<text x="38" y="53" font-size="32" font-weight="bold" fill="#F5E6BD">COMEX Gold COT | Positioning Cycle</text>',
        f'<text x="39" y="84" font-size="16" fill="#B9D3E9">{len(rows)} reports | {days[0]} to {days[-1]} | CFTC Futures + Options Combined | Contracts</text>',
    ]
    for i, (title, key, color) in enumerate(METRICS):
        y0 = 108 + i * 166
        vals = [metric(r, key) for r in rows]
        vmin, vmax = min(vals), max(vals)
        pad = max(1, (vmax - vmin) * .12)
        lo, hi = vmin - pad, vmax + pad
        def yy(value: int) -> float:
            return y0 + 134 - (value - lo) / (hi - lo) * 81
        points = " ".join(f"{x:.1f},{yy(v):.1f}" for x, v in zip(xs, vals))
        parts.extend([
            f'<rect x="34" y="{y0}" width="1032" height="155" rx="12" fill="#122944"/>',
            f'<text x="54" y="{y0+31}" font-size="19" font-weight="bold" fill="{color}">{escape(title)}</text>',
            f'<path d="M105 {y0+63}H851 M105 {y0+94}H851 M105 {y0+125}H851" stroke="#2B465E" fill="none"/>',
            f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="3" stroke-linejoin="round"/>',
            f'<text x="874" y="{y0+81}" font-size="23" fill="{color}">{vals[-1]:,}</text>',
            f'<text x="874" y="{y0+111}" font-size="13" fill="#B9D3E9">Range: {vmin:,} to {vmax:,}</text>',
        ])
        if lo <= 0 <= hi:
            parts.append(f'<path d="M105 {yy(0):.1f}H851" stroke="#93ADC4" stroke-dasharray="4 5" opacity=".55"/>')
        if key == MM and len(vals) > 1:
            peak = max(range(len(vals)), key=vals.__getitem__)
            trough = min(range(peak, len(vals)), key=vals.__getitem__)
            for j, label in [(peak, "MM peak"), (trough, "MM low after peak")]:
                if j == peak == trough and label.startswith("MM low"):
                    continue
                parts.append(f'<circle cx="{xs[j]:.1f}" cy="{yy(vals[j]):.1f}" r="8" fill="none" stroke="#FFFFFF" opacity=".75"/>')
                align = "end" if xs[j] > 700 else "start"
                offset = -12 if align == "end" else 12
                parts.append(f'<text x="{xs[j]+offset:.1f}" y="{yy(vals[j])-10:.1f}" text-anchor="{align}" font-size="12" fill="#F4E5BA">{label}</text>')
        parts.extend(f'<circle cx="{x:.1f}" cy="{yy(v):.1f}" r="{5 if j==len(rows)-1 else 3}" fill="{color}"/>'
                     for j, (x, v) in enumerate(zip(xs, vals)))
    tick_steps = sorted({0, len(days)//4, len(days)//2, (len(days)*3)//4, len(days)-1})
    for j in tick_steps:
        if len(days) > 5 or j in (0, len(days)-1):
            parts.append(f'<text x="{xs[j]:.1f}" y="793" text-anchor="middle" font-size="14" fill="#C8DCE9">{days[j]:%d %b}</text>')
    parts.append('<text x="39" y="824" font-size="14" fill="#B9D3E9">Each panel uses its own vertical scale. Positioning only; no gold price series.</text></g></svg>')
    destination.write_text("".join(parts), encoding="utf-8")
