"""Parse biz.pak: 12-byte header, then (u16 id, u32 offset) records."""
import struct
import sys

path = sys.argv[1] if len(sys.argv) > 1 else r"..\app\local_webcontents\biz\biz.pak"
data = open(path, "rb").read()
print("file size", len(data))
print("header:", data[:12].hex(), struct.unpack("<III", data[:12]))

entries = []
pos = 12
prev_off = 0
while pos + 6 <= len(data):
    rid, off = struct.unpack_from("<HI", data, pos)
    if entries and rid != entries[-1][0] + 1:
        break
    if off < prev_off or off > len(data):
        break
    entries.append((rid, off))
    prev_off = off
    pos += 6
    if len(entries) > 200000:
        break

print("entries:", len(entries), "table ends at", pos)
print("first 5:", entries[:5])
print("last 5:", entries[-5:])
print("first entry offset", entries[0][1] if entries else None, "table end", pos)
if entries:
    probe = entries[0][1]
    print("data at first offset:", data[probe:probe + 32].hex(), data[probe:probe+64])
