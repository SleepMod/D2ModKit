"""scnmat.py - list / add materials (textures) in a Dementium II .SCN

    python scnmat.py list A0_000.SCN [--texdir output_files]
    python scnmat.py add  A0_000.SCN out.SCN NAME [NAME ...] [--like 1] [--texdir output_files]
    python scnmat.py tex  output_files [filter]          list usable texture names

NAME is a texture stem from tex/ (e.g. t_brick1 or t_brick1.tex, max 8 characters
before .tex). Each new material copies the render settings of material --like
(default: the first material that is front-face only, i.e. a normal wall).
The new materials get the next numbers (matNN) and no geometry yet: run scn2obj.py
on the output, model with those matNN names in Blender, then obj2scn.py with the
output as template.

How it works (see the notes, section 3): material records are 24 bytes from 0xC8,
followed immediately by the "set" blocks [u32 offset_table, 0, 0] and the
offset tables. To make room, the display lists that sit where the bigger table
goes are moved to the end of the file (lists may live anywhere), then the set
blocks and offset tables are rewritten right after the new records, and the only
pointers to them are patched: u32 0xC0 (end of the material table, = first set
block), each visibility-tree record's set pointer (+0x18), each set block's table
pointer. Nothing else in the file moves. Output is LZ10 (use --raw only to inspect).
"""
import os, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from obj2scn import lz10_decode, lz10_encode
import scn2obj

ALPHABET = {**{chr(96 + i): i for i in range(1, 27)}, **{str(i): 27 + i for i in range(10)},
            " ": 37, ".": 38, "_": 39}

def enc_name(name):
    name = name.lower()
    if not name.endswith(".tex"):
        name += ".tex"
    if len(name) > 12:
        sys.exit(f"{name}: texture names can have at most 8 characters before .tex")
    v = 0
    for ch in name:
        if ch not in ALPHABET:
            sys.exit(f"{name}: character {ch!r} can't be stored (only a-z 0-9 _ . space)")
        v = v * 40 + ALPHABET[ch]
    # names are left-aligned: shorter ones are padded with zero digits at the END
    # (the game stores brick01.tex as 0x0E4B3E3899720B00 = value x 40)
    v *= 40 ** (12 - len(name))
    assert scn2obj.tex_name(v & 0xFFFFFFFF, v >> 32) == name
    return name, v & 0xFFFFFFFF, v >> 32

def load(path):
    raw = open(path, "rb").read()
    return bytearray(lz10_decode(raw) if raw[0] == 0x10 else raw)

def list_end(d, o):
    return o + 4 + 4 * struct.unpack_from("<I", d, o)[0]

def structure(d):
    mat_end, count = struct.unpack_from("<2I", d, 0xC0)
    if mat_end != 0xC8 + 24 * count:
        sys.exit(f"unexpected layout: material table end {mat_end:#x} != 0xC8 + 24 x {count}")
    vis_count, vis_off = struct.unpack_from("<2I", d, 31 * 4)
    vis = [struct.unpack_from("<I", d, vis_off + 4 * i)[0] for i in range(vis_count)]
    set_ptrs = [struct.unpack_from("<I", d, v + 0x18)[0] for v in vis]
    sets = []   # (block offset, table offset)
    o = mat_end
    while o + 12 <= len(d):
        t, a, b = struct.unpack_from("<3I", d, o)
        if a or b or not (0 < t < len(d)) or o not in set_ptrs:
            break
        sets.append((o, t)); o += 12
    if not sets or sets[0][0] != mat_end:
        sys.exit("no set block found after the material table")
    if sorted(set(set_ptrs)) != [s for s, _ in sets]:
        sys.exit(f"visibility records point to {sorted(map(hex, set(set_ptrs)))}, "
                 f"set blocks found at {[hex(s) for s, _ in sets]}: layout not understood")
    tables = [list(struct.unpack_from(f"<{count}I", d, t)) for _, t in sets]
    return count, vis, sets, tables

def cmd_list(path, texdir):
    d = load(path)
    count, vis, sets, tables = structure(d)
    print(f"{path}: {count} materials, {len(sets)} geometry set(s), {len(vis)} visibility record(s)")
    for i in range(count):
        r = struct.unpack_from("<6I", d, 0xC8 + 24 * i)
        name = scn2obj.tex_name(r[0], r[1])
        faces = sum(1 for t in tables if t[i])
        found = ""
        if texdir:
            p = scn2obj.find_png(texdir, name)
            found = f"{scn2obj.png_size(p)[0]}x{scn2obj.png_size(p)[1]}" if p else "PNG NOT FOUND"
        sides = {0x80: "front", 0x40: "back", 0xC0: "both"}.get(r[2] & 0xC0, "none")
        print(f"  mat{i:02d}  {name:14s} {sides:5s} attr {r[2]:08x} {r[3]:08x} {r[4]:08x} {r[5]:08x}"
              f"  lists in {faces} set(s)  {found}")

def cmd_add(src, dst, names, like, texdir, raw_out):
    if os.path.abspath(src) == os.path.abspath(dst):
        sys.exit("output must be a different file than the template")
    d = load(src)
    count, vis, sets, tables = structure(d)
    if like is None:
        like = next((i for i in range(count)
                     if struct.unpack_from("<I", d, 0xC8 + 24 * i + 8)[0] & 0xC0 == 0x80), 0)
    if not 0 <= like < count:
        sys.exit(f"--like {like}: this level has materials 0-{count - 1}")
    base = bytes(d[0xC8 + 24 * like + 8: 0xC8 + 24 * like + 24])
    new = []
    for n in names:
        name, lo, hi = enc_name(n)
        if texdir and not scn2obj.find_png(texdir, name):
            sys.exit(f"{name}: no {name[:-4]}.png in {texdir}\\tex (use 'scnmat.py tex {texdir}' to list)")
        new.append((name, struct.pack("<2I", lo, hi) + base))
    total = count + len(new)
    old_end = 0xC8 + 24 * count
    new_end = 0xC8 + 24 * total
    nsets = len(sets)
    region_end = new_end + 12 * nsets + 4 * total * nsets   # new records + set blocks + tables
    region_end += (-region_end) % 4

    # main run: the lists stored back to back right after the first offset table
    # (the area obj2scn.py edits in place)
    run_start = sets[0][1] + 4 * count
    run, run_end = [], run_start
    lists = sorted({o for tb in tables for o in tb if o})
    for o in lists:
        if o != run_end:
            if o > run_end:
                break
            continue
        run.append(o); run_end = list_end(d, o)
    if region_end > run_end:
        run, run_end = [], old_end   # tiny level: everything that overlaps just moves
    # what currently occupies [old_end, max(region_end, run_end)) must all be known
    known = [(s, s + 12) for s, _ in sets] + [(t, t + 4 * count) for _, t in sets]
    clear_end = max(region_end, run_end)
    other = {o: list_end(d, o) for o in lists
             if o not in run and o < clear_end and list_end(d, o) > old_end}
    covered = sorted(known + [(o, list_end(d, o)) for o in run] + list(other.items()))
    pos = old_end
    for a, b in covered:
        if pos < a < clear_end:
            sys.exit(f"unknown data at {pos:#x}..{a:#x} inside the area the new table needs; stopped")
        pos = max(pos, b)
    out = bytearray(d)
    out[old_end:clear_end] = b"\0" * (clear_end - old_end)
    reloc, moved = {}, {}
    # repack the main run right after the new tables; what doesn't fit, and
    # other lists in the way, go to the end of the file
    pos, tail = region_end, []
    for o in run:
        blob = d[o:list_end(d, o)]
        if pos + len(blob) <= run_end:
            out[pos:pos + len(blob)] = blob; reloc[o] = pos; pos += len(blob)
        else:
            tail.append(o)
    out += b"\0" * ((-len(out)) % 4)
    for o in tail + sorted(other):
        reloc[o] = len(out); moved[o] = list_end(d, o)
        out += d[o:list_end(d, o)]
    for k, (_, rec) in enumerate(new):
        out[old_end + 24 * k: old_end + 24 * (k + 1)] = rec
    struct.pack_into("<2I", out, 0xC0, new_end, total)
    set_map = {}
    for si, (old_block, _) in enumerate(sets):
        block = new_end + 12 * si
        table = new_end + 12 * nsets + 4 * total * si
        set_map[old_block] = block
        struct.pack_into("<3I", out, block, table, 0, 0)
        entries = [reloc.get(o, o) for o in tables[si]] + [0] * len(new)
        struct.pack_into(f"<{total}I", out, table, *entries)
    for v in vis:
        old = struct.unpack_from("<I", d, v + 0x18)[0]
        struct.pack_into("<I", out, v + 0x18, set_map[old])

    # self-check: decode every list through the new tables, compare with the old
    import obj2scn
    for si in range(nsets):
        tb = list(struct.unpack_from(f"<{total}I", out, struct.unpack_from("<I", out, new_end + 12 * si)[0]))
        for i in range(count):
            if bool(tb[i]) != bool(tables[si][i]) or (tb[i] and obj2scn.decode_faces(out, tb[i]) != obj2scn.decode_faces(d, tables[si][i])):
                sys.exit(f"self-check failed: set {si} material {i}")
    data = bytes(out) if raw_out else lz10_encode(bytes(out))
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    open(dst, "wb").write(data)
    print(f"{src}: {count} -> {total} materials; {len(moved)} list(s) moved to the end "
          f"({sum(e - o for o, e in moved.items()):,} bytes)")
    for k, (name, _) in enumerate(new):
        print(f"  mat{count + k:02d}  {name}  (settings of mat{like:02d})")
    print(f"wrote {dst} ({'raw' if raw_out else 'LZ10'}, {len(data):,} bytes)")

def cmd_tex(texdir, filt):
    import glob
    names = sorted(os.path.basename(p)[:-4].lower() for p in glob.glob(os.path.join(texdir, "tex", "*.png")))
    names = [n for n in names if not filt or filt.lower() in n]
    for n in names:
        print(f"{n:10s} {'%dx%d' % scn2obj.png_size(os.path.join(texdir, 'tex', n + '.png'))}")
    print(f"{len(names)} textures")

def main():
    a = sys.argv[1:]
    def opt(flag, conv=str):
        if flag in a:
            k = a.index(flag); v = conv(a[k + 1]); del a[k:k + 2]; return v
    texdir, like = opt("--texdir"), opt("--like", int)
    raw_out = "--raw" in a
    a = [x for x in a if x != "--raw"]
    if len(a) >= 2 and a[0] == "list":
        cmd_list(a[1], texdir)
    elif len(a) >= 4 and a[0] == "add":
        cmd_add(a[1], a[2], a[3:], like, texdir, raw_out)
    elif len(a) >= 2 and a[0] == "tex":
        cmd_tex(a[1], a[2] if len(a) > 2 else None)
    else:
        sys.exit(__doc__)

if __name__ == "__main__":
    main()
