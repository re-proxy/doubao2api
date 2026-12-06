"""Extract the client's country table so our login form can offer the same list.

The bundle ships a literal array (`n2`) of:
    { english_name, chinese_name, country_code, phone_code, chinese_pinyin[] }
It drives a searchable dropdown (pinyin / English / Chinese) whose selection is
remembered in local storage, defaulting to "+86".

This writes the table to doubao_client/countries.json so the login page can show
the same choices instead of assuming mainland China.

    python tools/extract_countries.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
BIZPAK = Path(r"F:\Doubao_sandbox\recon\bizpak")
OUT = ROOT / "doubao_client" / "countries.json"

ENTRY = re.compile(
    r'\{english_name:"([^"]+)",chinese_name:"((?:[^"\\]|\\.)*)",'
    r'country_code:"([A-Z]{2})",phone_code:"(\d+)",chinese_pinyin:\[([^\]]*)\]\}')

# The client keeps mainland China / HK / Macau / Taiwan out of the main list and
# merges them in separately (it has a `n1()` helper returning exactly these four
# names). They must be present or a CN login is impossible.
CN_REGION = {
    "CN": ("86", "中国", "China mainland", "zhongguo"),
    "HK": ("852", "中国香港", "Hong Kong, China", "zhongguoxianggang"),
    "MO": ("853", "中国澳门", "Macau, China", "zhongguoaomen"),
    "TW": ("886", "中国台湾", "Taiwan, China", "zhongguotaiwan"),
}


def main() -> int:
    source = None
    for f in sorted(BIZPAK.glob("*.js")):
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if "chinese_pinyin" in text and "phone_code" in text:
            if len(ENTRY.findall(text)) > 50:
                source = (f, text)
                break
    if not source:
        print("country table not found")
        return 1

    f, text = source
    rows = []
    for m in ENTRY.finditer(text):
        english = m.group(1)
        chinese = m.group(2)
        # the bundle stores unicode escapes as literal \uXXXX inside the string
        if "\\u" in chinese:
            chinese = chinese.encode().decode("unicode_escape")
        pinyin = [p.strip().strip('"') for p in m.group(5).split(",") if p.strip()]
        rows.append({
            "en": english,
            "cn": chinese,
            "iso": m.group(3),
            "code": m.group(4),
            "py": "".join(pinyin),
        })

    # de-duplicate by ISO code, keep first
    seen = set()
    unique = []
    for r in rows:
        if r["iso"] in seen:
            continue
        seen.add(r["iso"])
        unique.append(r)

    # add the four regions the client merges in separately
    for iso, (dial, cn, en, py) in CN_REGION.items():
        if iso in seen:
            continue
        unique.append({"en": en, "cn": cn, "iso": iso, "code": dial, "py": py})
        seen.add(iso)

    # mainland first, then by pinyin
    unique.sort(key=lambda r: (
        0 if r["iso"] == "CN" else 1,
        0 if r["code"] == "86" else 1,
        r["py"] or r["en"],
    ))
    OUT.write_text(json.dumps(unique, ensure_ascii=False, indent=0) + "\n",
                   encoding="utf-8")
    print("source:", f.name)
    print("entries:", len(rows), "-> unique:", len(unique))
    print("wrote:", OUT)
    for r in unique[:6]:
        print("   +%-4s %-18s %s" % (r["code"], r["cn"], r["en"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
