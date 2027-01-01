#!/usr/bin/env python3
"""Monthly ECB FX refresh for Secondhand-Watch-Valuator.

Fetches official European Central Bank (ECB) daily euro reference rates
(https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml), computes
USD cross-rates for EUR, CHF, and CNY, and updates CURRENCY_RATE inside
index.html. Does NOT modify LAST_UPDATED (reference retail price check date)
or fabricate retail/secondhand watch prices.
"""
from __future__ import annotations

import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
HTML_PATH = Path("index.html")
REPORT_PATH = Path("monthly_report.md")


def fetch_ecb_rates() -> tuple[str, dict[str, float]]:
    req = urllib.request.Request(ECB_URL, headers={"User-Agent": "monthly-data-refresh/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        xml_bytes = resp.read()
    root = ET.fromstring(xml_bytes)
    cube_time = None
    rates: dict[str, float] = {}
    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        if tag == "Cube" and "time" in elem.attrib:
            cube_time = elem.attrib["time"]
        elif tag == "Cube" and "currency" in elem.attrib and "rate" in elem.attrib:
            rates[elem.attrib["currency"]] = float(elem.attrib["rate"])
    if not cube_time or not {"USD", "CHF", "CNY"}.issubset(rates):
        raise ValueError(f"Incomplete ECB feed (time={cube_time}, keys={len(rates)})")
    return cube_time, rates


def main() -> int:
    today = date.today().isoformat()
    ecb_date, rates = fetch_ecb_rates()

    eur_usd = rates["USD"]
    eur_chf = rates["CHF"]
    eur_cny = rates["CNY"]

    usd_eur = round(1.0 / eur_usd, 3)
    usd_chf = round(eur_chf / eur_usd, 3)
    usd_cny = round(eur_cny / eur_usd, 2)

    html = HTML_PATH.read_text(encoding="utf-8")

    # Capture previous CURRENCY_RATE for diff reporting
    m_prev = re.search(
        r"var CURRENCY_RATE = \{ USD: 1, EUR: ([0-9.]+), CHF: ([0-9.]+), CNY: ([0-9.]+) \};",
        html,
    )
    if not m_prev:
        raise RuntimeError("Could not locate CURRENCY_RATE line in index.html")
    prev_eur, prev_chf, prev_cny = m_prev.group(1), m_prev.group(2), m_prev.group(3)

    changed = (
        float(prev_eur) != usd_eur
        or float(prev_chf) != usd_chf
        or float(prev_cny) != usd_cny
    )

    if changed:
        new_comment = (
            f"  // Spot rates refreshed {today} from ECB {ecb_date} reference rates\n"
            f"  // (1 EUR = {eur_usd:.4f} USD, {eur_chf:.4f} CHF, {eur_cny:.4f} CNY ->\n"
            f"  // USD/EUR {usd_eur:.3f}, USD/CHF {usd_chf:.3f}, USD/CNY {usd_cny:.2f};\n"
            f"  // previous set was EUR {prev_eur} / CHF {prev_chf} / CNY {prev_cny}).\n"
            f"  var CURRENCY_RATE = {{ USD: 1, EUR: {usd_eur:.3f}, CHF: {usd_chf:.3f}, CNY: {usd_cny:.2f} }};"
        )
        block_re = re.compile(
            r"  // Spot rates refreshed.*?  var CURRENCY_RATE = \{ USD: 1, EUR: [0-9.]+, CHF: [0-9.]+, CNY: [0-9.]+ \};",
            re.S,
        )
        new_html, n = block_re.subn(new_comment, html, count=1)
        if n != 1:
            raise RuntimeError(f"Expected 1 CURRENCY_RATE block match, got {n}")
        HTML_PATH.write_text(new_html, encoding="utf-8")

    # Build monthly report
    status_line = "FX rates updated in `index.html`" if changed else "FX rates unchanged vs. current `index.html`"
    report = f"""## Secondhand-Watch-Valuator — Monthly Data Review ({today[:7]})

**Status:** {status_line}
**ECB Reference Date:** `{ecb_date}` ([official XML feed]({ECB_URL}))

| Cross-rate | Previous | ECB `{ecb_date}` | Raw (1 EUR base) |
| --- | ---: | ---: | ---: |
| `USD/EUR` | `{prev_eur}` | **`{usd_eur:.3f}`** | `1 EUR = {eur_usd:.4f} USD` |
| `USD/CHF` | `{prev_chf}` | **`{usd_chf:.3f}`** | `1 EUR = {eur_chf:.4f} CHF` |
| `USD/CNY` | `{prev_cny}` | **`{usd_cny:.2f}`** | `1 EUR = {eur_cny:.4f} CNY` |

### Manual Review Checklist (Before Merging)
- [ ] Verify whether major brands (Rolex, Omega, Patek Philippe, AP, Cartier, etc.) adjusted official retail list prices this month (especially Jan / Jul cycles).
- [ ] If retail prices were reviewed/updated, also update `LAST_UPDATED` in `index.html`.
- [ ] Sanity-check that `index.html` renders cleanly in DE / EN / ZH after merging.

> Note: This automation never modifies retail reference prices or `LAST_UPDATED` automatically.
"""
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(report)

    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"changed={'true' if changed else 'false'}\n")
            f.write(f"ecb_date={ecb_date}\n")
            f.write(f"month={today[:7]}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
