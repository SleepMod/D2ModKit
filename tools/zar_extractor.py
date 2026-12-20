#!/usr/bin/env python3
"""
zar_extract.py - list / extract Dementium II (2026 PC) rom.zar archives.

Usage:
    python zar_extract.py rom.zar --list          # list + statistics only
    python zar_extract.py rom.zar out_folder      # extract everything

Confirmed layout (ZAR1):
    0x00 "ZAR1"
    0x04 u32 file_count
    0x08 u32 data_start          (0x100000; first file offset)
    0x0C u32 unknown (0)
    0x10 u32 name_offset_table   (count * u32, relative to string table)
    0x14 u32 string_table_start
    0x18 u32 entry_table_start   (count * 24 bytes)
    0x1C u32 unknown (0)
    entry: u64 offset, u64 size, u64 unknown (0 so far)
    file data aligned to 0x200 bytes
"""
import collections
import mmap
import os
import struct
import sys

SIGS = [
    (b"\x04\x22\x4D\x18", "LZ4 frame"),
    (b"\x78\x9C", "zlib"), (b"\x78\xDA", "zlib"), (b"\x78\x01", "zlib"),
    (b"\x5D\x00\x00", "LZMA"),
    (b"\x89PNG", "PNG"), (b"OggS", "Ogg"), (b"RIFF", "RIFF/WAV"),
    (b"SDAT", "DS SDAT"), (b"SSEQ", "DS SSEQ"), (b"SWAR", "DS SWAR"),
    (b"SBNK", "DS SBNK"), (b"\x1A\x45\xDF\xA3", "WebM"),
    (b"{", "JSON?"), (b"[", "INI/TOML?"),
]

def sniff(head):
    for sig, name in SIGS:
        if head.startswith(sig):
            return name
    if head[:1] in (b"\x10", b"\x11"):
        return "DS LZ10/LZ11?"
    return "unknown"

def read_archive(data):
    if data[:4] != b"ZAR1":
        sys.exit("Not a ZAR1 archive")
    count, data_start, _, nametab, strtab, enttab, _ = struct.unpack_from("<7I", data, 4)
    entries = []
    for i in range(count):
        rel = struct.unpack_from("<I", data, nametab + i * 4)[0]
        start = strtab + rel
        name = data[start:data.find(b"\0", start)].decode("ascii", "replace")
        off, size, unk = struct.unpack_from("<3Q", data, enttab + i * 24)
        entries.append((name, off, size, unk))
    return data_start, entries

def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    path, target = sys.argv[1], sys.argv[2]
    f = open(path, "rb")
    data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    data_start, entries = read_archive(data)

    # --- sanity checks and statistics ---
    nonzero = [e for e in entries if e[3] != 0]
    misaligned = [e for e in entries if e[1] % 0x200]
    overflow = [e for e in entries if e[1] + e[2] > len(data)]
    exts = collections.Counter(os.path.splitext(e[0])[1].upper() or "(none)" for e in entries)
    kinds = collections.Counter(sniff(data[e[1]:e[1] + 8]) for e in entries)

    print(f"{len(entries)} files, data starts at {data_start:#x}")
    print(f"third field non-zero: {len(nonzero)}   misaligned: {len(misaligned)}   "
          f"past end of file: {len(overflow)}")
    for name, off, size, unk in nonzero[:15]:
        print(f"  {name:40s} off={off:#x} size={size:#x} unk={unk:#x} "
              f"head={data[off:off + 8].hex(' ').upper()}")
    print("extensions:", ", ".join(f"{k} {v}" for k, v in exts.most_common()))
    print("content signatures:", ", ".join(f"{k} {v}" for k, v in kinds.most_common()))

    if target == "--list":
        for name, off, size, unk in entries:
            print(f"{off:#012x} {size:#10x} {unk:#x}  {name}")
        return

    # --- extraction ---
    root = os.path.abspath(target)
    for name, off, size, unk in entries:
        out = os.path.abspath(os.path.join(root, name.lstrip("/\\")))
        if not out.startswith(root + os.sep):
            print(f"skipping suspicious path: {name}")
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "wb") as o:
            o.write(data[off:off + size])
    print(f"extracted {len(entries)} files to {root}")

if __name__ == "__main__":
    main()