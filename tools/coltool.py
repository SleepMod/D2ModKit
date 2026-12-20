#!/usr/bin/env python3
"""
coltool.py - Dementium II (2026 PC) collision files (.COL)

    python coltool.py export P0_000.COL P0_000_col.obj
    python coltool.py build  P0_000_col_edited.obj mod/P0_000.COL [--new-type 0]
    python coltool.py add    P0_000.COL P0_000.SCN P0_000_edited.obj mod/P0_000.COL

    add:   keeps the original collision and makes every NEW face of your edited
           scene OBJ solid (faces that are not in the given .SCN). Use the same
           .SCN you gave obj2scn.py as template. No collision editing needed.
    --index mods/~INDEX   after writing, update this file's size in that ~INDEX
                          (saved as ~INDEX next to the output)

Format (after LZ10), as read by the game's collision code:
    0x00 u32 count of 24-byte records at [0x04] (0 in levels)
    0x04 u32 end of file
    0x08 u32 start of kd-tree nodes
    0x0C u32 start of leaf lists (= end of polygons)
    0x10 s32 x6 bounding box min xyz, max xyz (20.12 fixed point)
    0x28 u32 0
    0x2C polygons, each: u16 0 (runtime mark), u16 cell, u8 type, u8 n,
         n x (s16 x, y, z)   world = cell origin + v / 2048
         cell: x = (c & 63) - 32, y = (c >> 6 & 15) - 8, z = (c >> 10) - 32,
               origin = cell * 16 units
    leaf lists: u16 count, count x u16 polygon ref (ref * 6 + 0x2C = polygon)
    nodes (8 bytes): s32 split (20.12), u32 info
         internal: info = child offset (bytes from tree start) | axis (0 x, 1 y, 2 z)
                   children: [offset] = side <= split, [offset + 8] = side > split
         leaf:     info = (list offset in u16 units from 0x0C) << 8 | 4, 0 = empty

OBJ groups are named typeNN (the polygon's surface type). Faces in objects
without a typeNN name get --new-type (default 0).
"""
import re
import struct
import sys

# ---------------- LZ10 ----------------
def lz10_decode(d):
    size = int.from_bytes(d[1:4], "little")
    out, p = bytearray(), 4
    while len(out) < size:
        flags = d[p]; p += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if flags & (0x80 >> bit):
                x = (d[p] << 8) | d[p + 1]; p += 2
                disp = (x & 0xFFF) + 1
                for _ in range((x >> 12) + 3):
                    out.append(out[-disp])
            else:
                out.append(d[p]); p += 1
    return bytes(out)

def lz10_encode(d):
    out = bytearray(b"\x10" + len(d).to_bytes(3, "little"))
    chains, pos, n = {}, 0, len(d)

    def add(i):
        if i + 3 <= n:
            chains.setdefault(d[i:i + 3], []).append(i)

    while pos < n:
        flag_at = len(out); out.append(0)
        for bit in range(8):
            if pos >= n:
                break
            best_len = best_disp = 0
            for cand in reversed(chains.get(d[pos:pos + 3], [])[-128:]):
                disp = pos - cand
                if disp > 4096:
                    break
                if disp < 2:
                    continue
                length = 3
                while length < 18 and pos + length < n and d[cand + length] == d[pos + length]:
                    length += 1
                if length > best_len:
                    best_len, best_disp = length, disp
                    if length == 18:
                        break
            if best_len >= 3:
                x = ((best_len - 3) << 12) | (best_disp - 1)
                out += bytes((x >> 8, x & 0xFF))
                out[flag_at] |= 0x80 >> bit
                for i in range(pos, pos + best_len):
                    add(i)
                pos += best_len
            else:
                out.append(d[pos]); add(pos); pos += 1
    while len(out) % 4:
        out.append(0)
    return bytes(out)

def load(path):
    raw = open(path, "rb").read()
    return lz10_decode(raw) if raw[:1] == b"\x10" else raw

# ---------------- reading ----------------
def cell_origin(c):
    return (((c & 63) - 32) * 16.0, ((c >> 6 & 15) - 8) * 16.0, ((c >> 10) - 32) * 16.0)

def read_polys(d):
    end = struct.unpack_from("<I", d, 12)[0]
    p, polys = 0x2C, []
    while p < end:
        cell, typ, n = struct.unpack_from("<HBB", d, p + 2)
        o = cell_origin(cell)
        pts = [tuple(o[a] + v[a] / 2048 for a in range(3))
               for v in (struct.unpack_from("<3h", d, p + 6 + 6 * i) for i in range(n))]
        polys.append((typ, pts))
        p += 6 + 6 * n
    return polys

def export(src, dst):
    polys = read_polys(load(src))
    by_type = {}
    for typ, pts in polys:
        by_type.setdefault(typ, []).append(pts)
    import colorsys, os
    mtl = os.path.splitext(dst)[0] + ".mtl"
    with open(mtl, "w") as o:
        for typ in sorted(by_type):
            r, g, b = colorsys.hsv_to_rgb(0.0 if typ == 0 else (typ * 0.618034) % 1,
                                          0.15 if typ == 0 else 0.6, 0.85)
            o.write(f"newmtl type{typ:02d}\nKd {r:.3f} {g:.3f} {b:.3f}\nd 0.6\n\n")
    with open(dst, "w") as o:
        o.write(f"# collision exported from {src} by coltool.py\nmtllib {os.path.basename(mtl)}\n")
        idx = 1
        for typ in sorted(by_type):
            o.write(f"o type{typ:02d}\nusemtl type{typ:02d}\n")
            for pts in by_type[typ]:
                for x, y, z in pts:
                    o.write(f"v {x:.5f} {y:.5f} {z:.5f}\n")
                o.write("f " + " ".join(str(idx + k) for k in range(len(pts))) + "\n")
                idx += len(pts)
    print(f"{len(polys)} collision polygons, {len(by_type)} surface types -> {dst}")

# ---------------- building ----------------
LEAF, PROGRESS = 6, 0.85   # kd-tree tuning: max polygons per leaf, required shrink
REACH_HI = 32767 / 2048   # how far a vertex may be from its cell origin
REACH_LO = 32768 / 2048

def read_obj(path, default_type):
    verts, faces, cur = [], [], default_type
    for line in open(path, encoding="utf-8", errors="replace"):
        t = line.split()
        if not t:
            continue
        if t[0] == "v":
            verts.append(tuple(float(v) for v in t[1:4]))
        elif t[0] in ("o", "g"):
            m = re.search(r"type(\d+)", " ".join(t[1:]))
            cur = int(m.group(1)) if m else default_type
        elif t[0] == "f":
            idx = [int(i.split("/")[0]) for i in t[1:]]
            faces.append((cur, [verts[i - 1 if i > 0 else len(verts) + i] for i in idx]))
    return faces

def clip(pts, axis, value, keep_low):
    """Clip a convex polygon against the plane coordinate[axis] = value."""
    out = []
    for i, a in enumerate(pts):
        b = pts[(i + 1) % len(pts)]
        ina = a[axis] <= value if keep_low else a[axis] >= value
        inb = b[axis] <= value if keep_low else b[axis] >= value
        if ina:
            out.append(a)
        if ina != inb:
            t = (value - a[axis]) / (b[axis] - a[axis])
            out.append(tuple(a[k] + (b[k] - a[k]) * t for k in range(3)))
    return out

def fit_cells(pts):
    """Split a polygon until every piece fits within reach of one cell origin."""
    lo = [min(p[a] for p in pts) for a in range(3)]
    hi = [max(p[a] for p in pts) for a in range(3)]
    limits = ((-32, 31), (-8, 7), (-32, 31))
    cell, fits = [], True
    for a in range(3):
        first = max(limits[a][0], -int(-(hi[a] - REACH_HI) // 16))   # ceil
        last = min(limits[a][1], int((lo[a] + REACH_LO) // 16))      # floor
        want = round((lo[a] + hi[a]) / 2 / 16)
        if first > last:
            fits = False
            want = max(limits[a][0], min(limits[a][1], want))
        cell.append(max(first, min(last, want)) if first <= last else want)
    origin = [c * 16 for c in cell]
    if fits:
        code = (cell[0] + 32) | (cell[1] + 8) << 6 | (cell[2] + 32) << 10
        return [(code, origin, pts)]
    axis = max(range(3), key=lambda a: hi[a] - lo[a])
    if hi[axis] - lo[axis] < 1e-6:
        raise ValueError("polygon lies outside the collision grid (x/z +-512, y -128..127)")
    mid = (lo[axis] + hi[axis]) / 2
    pieces = []
    for keep_low in (True, False):
        part = clip(pts, axis, mid, keep_low)
        if len(part) >= 3:
            pieces += fit_cells(part)
    return pieces

def fx(v):
    return int(round(v * 4096))

def build(src_obj, dst, default_type):
    build_faces(read_obj(src_obj, default_type), dst)

def build_faces(faces, dst):
    """faces: list of (type, [(x, y, z), ...]) in world units."""
    polys = []   # (type, cell code, origin, pts)
    split = 0
    for typ, pts in faces:
        if len(pts) > 4:   # keep the game's usual tris/quads
            pieces = [[pts[0], pts[k], pts[k + 1]] for k in range(1, len(pts) - 1)]
        else:
            pieces = [pts]
        for piece in pieces:
            fitted = fit_cells(piece)
            split += len(fitted) - 1
            polys += [(typ, code, origin, p) for code, origin, p in fitted]

    # polygon block
    blob, refs, boxes = bytearray(), [], []
    for typ, code, origin, pts in polys:
        refs.append(len(blob) // 6)
        blob += struct.pack("<HHBB", 0, code, typ, len(pts))
        for p in pts:
            blob += struct.pack("<3h", *(max(-32768, min(32767, round((p[a] - origin[a]) * 2048)))
                                         for a in range(3)))
        boxes.append(([fx(min(p[a] for p in pts)) for a in range(3)],
                      [fx(max(p[a] for p in pts)) for a in range(3)]))
    if refs and refs[-1] > 0xFFFF:
        sys.exit("too much collision: polygon references no longer fit in 16 bits")

    # kd-tree
    nodes, lists = [], [0]   # lists: u16 words; word 0 reserved so offset 0 = empty

    def make_leaf(items):
        if not items:
            return (0, 4)
        off = len(lists)
        lists.append(len(items))
        lists.extend(refs[i] for i in items)
        if off >= 1 << 24:
            sys.exit("leaf lists too large")
        return (0, off << 8 | 4)

    def build_node(slot, items, depth):
        if len(items) <= LEAF or depth >= 28:
            nodes[slot] = make_leaf(items)
            return
        best = None
        for axis in range(3):
            centers = sorted((boxes[i][0][axis] + boxes[i][1][axis]) // 2 for i in items)
            for q in (0.25, 0.375, 0.5, 0.625, 0.75):
                value = centers[int(len(centers) * q)]
                low = [i for i in items if boxes[i][0][axis] <= value]
                high = [i for i in items if boxes[i][1][axis] > value]
                score = (max(len(low), len(high)), len(low) + len(high))
                if best is None or score < best[0]:
                    best = (score, axis, value, low, high)
        (worst, _), axis, value, low, high = best
        if worst >= len(items) * PROGRESS:   # splitting further no longer pays off
            nodes[slot] = make_leaf(items)
            return
        child = len(nodes)
        nodes.extend([None, None])
        nodes[slot] = (value, child * 8 | axis)
        build_node(child, low, depth + 1)
        build_node(child + 1, high, depth + 1)

    nodes.append(None)
    build_node(0, list(range(len(polys))), 0)

    # layout
    poly_start = 0x2C
    leaf_start = poly_start + len(blob)
    leaf_blob = struct.pack(f"<{len(lists)}H", *lists)
    tree_start = leaf_start + len(leaf_blob)
    tree_start += (-tree_start) % 8
    tree_blob = b"".join(struct.pack("<iI", s, i) for s, i in nodes)
    end = tree_start + len(tree_blob)

    allpts = [p for _, _, _, pts in polys for p in pts]
    bmin = [fx(min(p[a] for p in allpts)) for a in range(3)]
    bmax = [fx(max(p[a] for p in allpts)) for a in range(3)]
    out = bytearray(struct.pack("<4I6iI", 0, end, tree_start, leaf_start, *bmin, *bmax, 0))
    out += blob + leaf_blob
    out += b"\0" * (tree_start - len(out))
    out += tree_blob
    assert len(out) == end

    raw = "--raw" in sys.argv
    open(dst, "wb").write(bytes(out) if raw else lz10_encode(bytes(out)))
    types = sorted({t for t, *_ in polys})
    print(f"{len(faces)} faces -> {len(polys)} collision polygons"
          f"{f' ({split} extra pieces from splitting large faces)' if split else ''}, "
          f"types {types}, {len(nodes)} tree nodes")
    print(f"wrote {dst} ({'uncompressed' if raw else 'LZ10'}, {end:,} bytes before compression)")
    update_index(dst)

def update_index(dst):
    """With --index PATH: set this file's size in that ~INDEX and save it next to dst."""
    if "--index" not in sys.argv:
        return
    import os
    src = sys.argv[sys.argv.index("--index") + 1]
    d = open(src, "rb").read()
    n = struct.unpack_from("<Q", d, 0)[0]
    base = 8 + 16 * n
    want = "/" + os.path.basename(dst).lower()
    size = os.path.getsize(dst)
    out = bytearray(d)
    for i in range(n):
        sz, off = struct.unpack_from("<QQ", d, 8 + 16 * i)
        s0 = base + off
        if d[s0:d.index(b"\0", s0)].decode().lower() == want:
            struct.pack_into("<Q", out, 8 + 16 * i, size)
            target = os.path.join(os.path.dirname(os.path.abspath(dst)), "~INDEX")
            open(target, "wb").write(out)
            print(f"~INDEX: {want} set to {size:,} bytes -> {target}")
            return
    print(f"~INDEX: {want} is not listed; use index_tool.py update to add new files")

def add_new(col_path, scn_path, obj_path, dst, default_type):
    """Original collision + every face of the edited scene OBJ that is not in the original SCN."""
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import obj2scn as o2s
    raw = open(scn_path, "rb").read()
    d = o2s.lz10_decode(raw) if raw[:1] == b"\x10" else raw
    m = struct.unpack_from("<12i", d, 0x8C)
    scale = (m[0] / 4096, m[4] / 4096, m[8] / 4096)
    trans = (m[9] / 4096, m[10] / 4096, m[11] / 4096)
    mat_end, mat_count = struct.unpack_from("<2I", d, 0xC0)
    table = struct.unpack_from("<I", d, mat_end)[0]
    offsets = struct.unpack_from(f"<{mat_count}I", d, table)

    def k(p):
        return tuple(round(p[a] * 100) for a in range(3))

    known = set()
    for o in offsets:
        if o:
            for f in o2s.decode_faces(d, o):
                known.add(frozenset(k(tuple(c[0][a] / 4096 * scale[a] + trans[a] for a in range(3)))
                                    for c in f))
    scene = read_obj(obj_path, default_type)
    new = [(default_type, pts) for _, pts in scene
           if frozenset(k(p) for p in pts) not in known]
    if len(new) > len(scene) / 2:
        sys.exit(f"STOPPED: {len(new)} of {len(scene)} faces are not in {scn_path}. The OBJ "
                 f"probably comes from a different .SCN (use the one it was exported from) or "
                 f"different axis settings. Nothing was written.")
    old = read_polys(load(col_path))
    print(f"original collision: {len(old)} polygons; new solid faces from the scene: {len(new)} "
          f"(type {default_type})")
    build_faces(old + new, dst)

def main():
    args = sys.argv[1:]
    default_type = 0
    if "--new-type" in args:
        k = args.index("--new-type")
        default_type = int(args[k + 1])
        del args[k:k + 2]
    if "--index" in args:
        k = args.index("--index")
        del args[k:k + 2]
    args = [a for a in args if a != "--raw"]
    if len(args) == 3 and args[0] == "export":
        export(args[1], args[2])
    elif len(args) == 3 and args[0] == "build":
        build(args[1], args[2], default_type)
    elif len(args) == 5 and args[0] == "add":
        add_new(args[1], args[2], args[3], args[4], default_type)
    else:
        sys.exit(__doc__)

if __name__ == "__main__":
    main()
