import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

t = open(r"F:\Doubao_sandbox\recon\bizpak\e00092_94.js", encoding="utf-8", errors="ignore").read()

print("=== every use of P0.SEND_MOBILE_CODE (desktop affiliate route) ===")
for m in re.finditer(r"P0\.SEND_MOBILE_CODE", t):
    start = max(0, m.start() - 700)
    seg = re.sub(r"\s+", " ", t[start:m.start() + 250])
    print("\n--- @" + str(m.start()) + " ---")
    print(seg[-900:])

print("\n\n=== every use of oO.SEND_MOBILE_CODE ===")
for m in re.finditer(r"oO\.SEND_MOBILE_CODE", t):
    start = max(0, m.start() - 600)
    seg = re.sub(r"\s+", " ", t[start:m.start() + 200])
    print("\n--- @" + str(m.start()) + " ---")
    print(seg[-800:])

print("\n\n=== every use of x8.MOBILE_CODE_URL ===")
for m in re.finditer(r"x8\.MOBILE_CODE_URL", t):
    start = max(0, m.start() - 600)
    seg = re.sub(r"\s+", " ", t[start:m.start() + 200])
    print("\n--- @" + str(m.start()) + " ---")
    print(seg[-800:])
