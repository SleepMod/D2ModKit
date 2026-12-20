#!/usr/bin/env python3
"""
scn2obj.py - export the main level geometry of a Dementium II (2026 PC) .SCN to .OBJ

Usage:
    python scn2obj.py V0_000.SCN V0_000.obj

Accepts the file straight from the dump (LZ10-compressed) or already decompressed.
One OBJ group per material ("mat00", "mat01", ...), placed in world coordinates.

What is known about .SCN (after LZ10 decompression):
    0x8C  4x3 matrix (DS fixed 20.12): diagonal = per-axis scale, row 4 = translation.
          Vertices are stored normalised to +-8 and this matrix places them in the world.
    0xC0  u32 end of material table, u32 material count
    0xC8  material records, 24 bytes each (texture/palette words + DS colour params)
    [end] u32 pointer to a table of <count> u32 offsets, one display list per material
    each display list: u32 size in words, then packed Nintendo DS GX commands

Textures:
    python scn2obj.py V0_000.SCN V0_000.obj --texdir C:/dump
    --texdir is your extracted dump. Every material record names its texture
    (base-40 packed, e.g. t_plate1.tex), found as tex/<name>.png, so the OBJ gets
    UVs and the .MTL points at the right PNGs automatically.
    Optional --texmap FILE (lines like  mat03 = tex/other.png) overrides materials.

NOT exported yet: the extra object sections listed in the file header (likely
doors/props with their own transforms).
"""
import struct
import sys

# parameter word counts for DS GX commands
P = {0x00: 0, 0x10: 1, 0x11: 0, 0x12: 1, 0x13: 1, 0x14: 1, 0x15: 0, 0x16: 16, 0x17: 12,
     0x18: 16, 0x19: 12, 0x1A: 9, 0x1B: 3, 0x1C: 3, 0x20: 1, 0x21: 1, 0x22: 1, 0x23: 2,
     0x24: 1, 0x25: 1, 0x26: 1, 0x27: 1, 0x28: 1, 0x29: 1, 0x2A: 1, 0x2B: 1, 0x30: 1,
     0x31: 1, 0x32: 1, 0x33: 1, 0x34: 32, 0x40: 1, 0x41: 0, 0x50: 1, 0x60: 1, 0x70: 3,
     0x71: 2, 0x72: 1}

def lz10(d):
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

def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} is not a PNG")
    return struct.unpack(">II", head[16:24])

def tex_name(lo, hi):
    """Material words 0-1 hold the texture file name, 12 characters in base 40
    (1-26 a-z, 27-36 0-9, 37 space, 38 '.', 39 '_'), e.g. 't_plate1.tex'."""
    v, out = lo | (hi << 32), []
    for _ in range(12):
        v, x = divmod(v, 40)
        out.append("" if x == 0 else chr(96 + x) if x <= 26 else chr(21 + x) if x <= 36
                   else " " if x == 37 else "." if x == 38 else "_")
    return "".join(reversed(out))

def find_png(root, name):
    """The PC port keeps each DS .tex as /tex/<stem>.png (localised ones in /tex/<lang>/)."""
    import os, glob
    stem = name.rsplit(".", 1)[0]
    for rel in (f"tex/{stem}.png", f"tex/en/{stem}.png"):
        for cand in (rel, rel.upper()):
            full = os.path.join(root, cand)
            if os.path.exists(full):
                return os.path.abspath(full)
    hits = sorted(glob.glob(os.path.join(root, "tex", "*", stem + ".png")))
    return os.path.abspath(hits[0]) if hits else None

def auto_texmap(opt, names):
    """--texdir: find every material's texture by the name stored in the level."""
    root = opt.get("--texdir")
    if not root:
        return {}
    out, missing = {}, []
    for i, nm in enumerate(names):
        if not nm:
            continue
        full = find_png(root, nm)
        if full:
            out[i] = (full.replace("\\", "/"), png_size(full))
        else:
            missing.append(f"mat{i:02d} {nm}")
    print(f"textures: {len(out)} of {len(names)} materials found in {root}"
          + (f"; missing: {', '.join(missing)}" if missing else ""))
    return out

def read_texmap(opt, mat_count):
    """--texmap FILE: lines like  mat03 = tex/floor01.png   (paths relative to --texdir).
    Missing file: a template listing every material is written for you to fill in."""
    import os, re
    path = opt.get("--texmap")
    if not path:
        return {}
    root = opt.get("--texdir", os.path.dirname(os.path.abspath(path)))
    if not os.path.exists(path):
        with open(path, "w") as o:
            o.write("# Fill in the texture of each material you know, relative to the folder\n"
                    "# given with --texdir (your extracted dump), e.g.  mat03 = tex/floor01.png\n")
            for i in range(mat_count):
                o.write(f"mat{i:02d} =\n")
        print(f"wrote a template {path}: fill it in and run again")
        return {}
    out = {}
    for line in open(path, encoding="utf-8"):
        m = re.match(r"\s*mat(\d+)\s*=\s*(\S.*?)\s*$", line)
        if not m:
            continue
        full = os.path.abspath(os.path.join(root, m.group(2)))
        if not os.path.exists(full):
            print(f"  texmap: {full} not found, skipped")
            continue
        out[int(m.group(1))] = (full.replace("\\", "/"), png_size(full))
    print(f"texmap: {len(out)} materials have a texture")
    return out

def sx(v, bits):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v

def decode_list(d, start, end, verts, faces):
    """Run one GX display list; append vertices (raw 1/4096 units) and faces."""
    p = start
    x = y = z = 0
    prim, strip = 0, []

    s_ = t_ = 0

    def emit():
        verts.append((x, y, z, s_, t_))
        strip.append(len(verts))  # OBJ indices are 1-based
        n = len(strip)
        if prim == 0 and n == 3:
            faces.append(tuple(strip)); strip.clear()
        elif prim == 1 and n == 4:
            faces.append(tuple(strip)); strip.clear()
        elif prim == 2 and n >= 3:
            a, b, c = strip[-3:]
            faces.append((a, b, c) if n % 2 else (b, a, c))
        elif prim == 3 and n >= 4 and n % 2 == 0:
            a, b, c, e = strip[-4:]
            faces.append((a, b, e, c))

    while p + 4 <= end:
        cmds = d[p:p + 4]; p += 4
        for c in cmds:
            if c not in P:
                raise ValueError(f"unknown GX command {c:#x} at {p - 4:#x}")
            a = struct.unpack_from(f"<{P[c]}I", d, p); p += 4 * P[c]
            if c == 0x22:   # TEXCOORD: s12.4 texel units, S low half, T high half
                s_, t_ = sx(a[0], 16) / 16, sx(a[0] >> 16, 16) / 16
            if c == 0x40:
                prim, strip = a[0] & 3, []
            elif c == 0x23:
                x, y, z = sx(a[0], 16), sx(a[0] >> 16, 16), sx(a[1], 16); emit()
            elif c == 0x24:
                x, y, z = (sx(a[0], 10) << 6, sx(a[0] >> 10, 10) << 6,
                           sx(a[0] >> 20, 10) << 6); emit()
            elif c == 0x25:
                x, y = sx(a[0], 16), sx(a[0] >> 16, 16); emit()
            elif c == 0x26:
                x, z = sx(a[0], 16), sx(a[0] >> 16, 16); emit()
            elif c == 0x27:
                y, z = sx(a[0], 16), sx(a[0] >> 16, 16); emit()
            elif c == 0x28:
                x += sx(a[0], 10) / 8; y += sx(a[0] >> 10, 10) / 8
                z += sx(a[0] >> 20, 10) / 8; emit()

def main():
    args = sys.argv[1:]
    opt = {}
    for flag in ("--texmap", "--texdir"):
        if flag in args:
            k = args.index(flag); opt[flag] = args[k + 1]; del args[k:k + 2]
    if len(args) != 2:
        sys.exit(__doc__)
    sys.argv[1:] = args
    d = open(sys.argv[1], "rb").read()
    if d[0] == 0x10:
        d = lz10(d)

    m = struct.unpack_from("<12i", d, 0x8C)
    scale = (m[0] / 4096, m[4] / 4096, m[8] / 4096)
    trans = (m[9] / 4096, m[10] / 4096, m[11] / 4096)
    mat_end, mat_count = struct.unpack_from("<2I", d, 0xC0)
    table = struct.unpack_from("<I", d, mat_end)[0]
    offsets = struct.unpack_from(f"<{mat_count}I", d, table)

    verts, groups = [], []
    for i, off in enumerate(offsets):
        if off == 0:  # material without geometry in this set
            continue
        words = struct.unpack_from("<I", d, off)[0]
        faces = []
        decode_list(d, off + 4, off + 4 + 4 * words, verts, faces)
        groups.append((f"mat{i:02d}", faces))

    import colorsys, math, os
    base = os.path.splitext(sys.argv[2])[0]
    mtl_name = os.path.basename(base) + ".mtl"
    world = [(vx / 4096 * scale[0] + trans[0], vy / 4096 * scale[1] + trans[1],
              vz / 4096 * scale[2] + trans[2]) for vx, vy, vz, _, _ in verts]
    names = [tex_name(*struct.unpack_from("<2I", d, 0xC8 + 24 * i)) for i in range(mat_count)]
    texmap = auto_texmap(opt, names)
    texmap.update(read_texmap(opt, mat_count))   # --texmap entries override
    vert_mat = {}
    for name, faces in groups:
        for f in faces:
            for k in f:
                vert_mat[k] = int(name[3:])
    with open(sys.argv[2], "w") as o:
        o.write(f"# exported from {sys.argv[1]} by scn2obj.py\nmtllib {mtl_name}\n")
        for x, y, z in world:
            o.write(f"v {x:.5f} {y:.5f} {z:.5f}\n")
        # texture coordinates: the game stores texels; OBJ wants 0..1 of the image
        for k, (_, _, _, s_, t_) in enumerate(verts, 1):
            w, h = texmap.get(vert_mat.get(k), (None, (64, 64)))[1]
            o.write(f"vt {s_ / w:.5f} {1 - t_ / h:.5f}\n")
        for name, faces in groups:
            o.write(f"g {name}\nusemtl {name}\n")
            for f in faces:
                o.write("f " + " ".join(f"{k}/{k}" for k in f) + "\n")

    # distinct viewport colours per material, so materials are easy to tell apart
    with open(base + ".mtl", "w") as o:
        for i in range(mat_count):
            r, g, b = colorsys.hsv_to_rgb((i * 0.618034) % 1, 0.55, 0.9)
            o.write(f"newmtl mat{i:02d}\n# texture {tex_name(*struct.unpack_from('<2I', d, 0xC8 + 24 * i))}\nKd {r:.3f} {g:.3f} {b:.3f}\n")
            if i in texmap:
                o.write(f"map_Kd {texmap[i][0]}\n")
            o.write("\n")

    # per-material report
    recs = [struct.unpack_from("<6I", d, 0xC8 + 24 * i) for i in range(mat_count)]
    same_tex = {}
    for i, r in enumerate(recs):
        same_tex.setdefault((r[0], r[1]), []).append(i)
    by_name = dict(groups)
    with open(base + "_materials.txt", "w") as o:
        o.write(f"Materials of {sys.argv[1]}  (world units, Y = up)\n")
        o.write("Name the Blender object of new geometry matNN_something to use that material.\n")
        o.write("New faces currently show one flat colour of the material's texture.\n\n")
        o.write("mat   faces  area   floor/wall/ceiling  centre (x, y, z)          height range     "
                "texture             same texture as\n")
        for i in range(mat_count):
            faces = by_name.get(f"mat{i:02d}", [])
            if not faces:
                o.write(f"mat{i:02d}  (no geometry in the main set)   {tex_name(recs[i][0], recs[i][1])}\n")
                continue
            area = up = down = 0.0
            pts = [world[k - 1] for f in faces for k in f]
            for f in faces:
                P = [world[k - 1] for k in f]
                for j in range(1, len(P) - 1):
                    a = [P[j][t] - P[0][t] for t in range(3)]
                    b = [P[j + 1][t] - P[0][t] for t in range(3)]
                    c = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
                    ar = math.sqrt(sum(v * v for v in c)) / 2
                    area += ar
                    if ar and abs(c[1]) > 1.8 * ar:
                        up += ar if c[1] > 0 else 0
                        down += ar if c[1] < 0 else 0
            wall = max(area - up - down, 0)
            kind = "/".join(f"{v / area:.0%}" if area else "-" for v in (up, wall, down))
            cen = [sum(p[t] for p in pts) / len(pts) for t in range(3)]
            ys = [p[1] for p in pts]
            others = [f"mat{k:02d}" for k in same_tex[(recs[i][0], recs[i][1])] if k != i]
            o.write(f"mat{i:02d}  {len(faces):5d}  {area:6.1f}  {kind:18s}  "
                    f"({cen[0]:7.2f}, {cen[1]:6.2f}, {cen[2]:7.2f})  {min(ys):6.2f}..{max(ys):6.2f}   "
                    f"{tex_name(recs[i][0], recs[i][1]):18s}  {', '.join(others)}\n")
    print(f"wrote {mtl_name} (viewport colours) and {os.path.basename(base)}_materials.txt")
    print(f"{mat_count} materials, {len(verts)} vertices, "
          f"{sum(len(f) for _, f in groups)} faces -> {sys.argv[2]}")
    print(f"scale {scale}, translation {trans}")

if __name__ == "__main__":
    main()
