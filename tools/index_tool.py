#!/usr/bin/env python3
"""
index_tool.py - read and extend Dementium II's ~INDEX (the game's list of files)

    python index_tool.py list   ~INDEX [filter]
    python index_tool.py update ~INDEX mods_folder  out/~INDEX  [--game game_folder]

"update" walks mods_folder (laid out like the game folder, e.g.
mods_folder/T0_000.SCN, mods_folder/CONFIG/T0_000.INI) and for every file:
  - already listed: its size is set to the real file size
  - not listed:     it is added at the end
The original ~INDEX is never modified. Put the result in the game folder
as "~INDEX" (with the tilde) next to your other loose files.

Format:
    u64 count
    count x (u64 size, u64 name offset)   name offsets are relative to the string block
    string block: "/path/name.ext\\0" ...  (lowercase, leading slash)
Entry order is a folder walk, not sorted, so new entries can simply be appended.
"""
import os
import struct
import sys

def read_index(path):
    d = open(path, "rb").read()
    n = struct.unpack_from("<Q", d, 0)[0]
    base = 8 + 16 * n
    entries = []
    for i in range(n):
        size, off = struct.unpack_from("<QQ", d, 8 + 16 * i)
        s = base + off
        entries.append([d[s:d.index(b"\0", s)].decode("utf-8"), size])
    return entries

def write_index(path, entries):
    strings, offs = bytearray(), []
    for name, _ in entries:
        offs.append(len(strings))
        strings += name.encode("utf-8") + b"\0"
    out = bytearray(struct.pack("<Q", len(entries)))
    for (name, size), off in zip(entries, offs):
        out += struct.pack("<QQ", size, off)
    out += strings
    with open(path, "wb") as f:
        f.write(out)

def main():
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "list":
        flt = a[2].lower() if len(a) > 2 else ""
        entries = read_index(a[1])
        shown = [e for e in entries if flt in e[0].lower()]
        for name, size in shown:
            print(f"{size:>10,}  {name}")
        print(f"{len(shown)} of {len(entries)} entries")
    elif len(a) in (4, 6) and a[0] == "update":
        # --game DIR: only files of mods_folder that are really installed in DIR count (size taken from DIR).
        # Without it, every build in mods\ would be listed even when the game folder lacks it -> the game
        # crashes at startup (null stream, exe 0x140202427; 2026-12-19).
        game = None
        if len(a) == 6:
            if a[4] != "--game":
                sys.exit(__doc__)
            game = a[5]
        src, mods, dst = a[1:4]
        if os.path.abspath(src) == os.path.abspath(dst):
            sys.exit("Write the result to a different file; keep the original ~INDEX.")
        entries = read_index(src)
        where = {name.lower(): i for i, (name, _) in enumerate(entries)}
        added = updated = 0
        for root, _, files in os.walk(mods):
            for fn in sorted(files):
                full = os.path.join(root, fn)
                rel = "/" + os.path.relpath(full, mods).replace("\\", "/").lower()
                if rel in ("/~index", "/_index"):
                    continue
                if game:
                    full = os.path.join(game, os.path.relpath(full, mods))
                    if not os.path.isfile(full):
                        continue
                size = os.path.getsize(full)
                if rel in where:
                    if entries[where[rel]][1] != size:
                        entries[where[rel]][1] = size
                        updated += 1
                        print(f"  size updated: {rel} ({size:,} bytes)")
                else:
                    where[rel] = len(entries)
                    entries.append([rel, size])
                    added += 1
                    print(f"  added:        {rel} ({size:,} bytes)")
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        write_index(dst, entries)
        print(f"{added} added, {updated} sizes updated, {len(entries)} entries -> {dst}")
    else:
        sys.exit(__doc__)

if __name__ == "__main__":
    main()
