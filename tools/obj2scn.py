#!/usr/bin/env python3
"""
obj2scn.py - rebuild a Dementium II .SCN from an OBJ edited in Blender

Usage:
    python obj2scn.py P0_000.SCN P0_000_edited.obj mod/P0_000.SCN          # LZ10
    python obj2scn.py P0_000.SCN P0_000_edited.obj mod/P0_000.SCN --raw    # uncompressed
    python obj2scn.py P0_000.SCN edited.obj mod/P0_000.SCN --grow --texdir C:/dump
                                        new faces keep the UVs you made in Blender
    python obj2scn.py P0_000.SCN edited.obj mod/P0_000.SCN --new-mat 5     # unnamed new
                                        geometry gets material 5
    --move-to-end 29   diagnostic: move material 29 unchanged to the end of the file
    --rescale          enlarge the level box just enough to fit the OBJ (no clamping)
    --rescale 2        make the level box at least 2x as big (implies --grow)

    add --grow to let edited geometry that doesn't fit go to the end of the
    file (experimental: it is not yet known whether the game accepts that)

    P0_000.SCN          the ORIGINAL file from the dump (needed for UVs/normals)
    P0_000_edited.obj   your edited level, exported from Blender
    mod/P0_000.SCN      output, ready for zar_pack.py

Each Blender object must keep its "matNN" name; that decides the material.
Faces that exist in the original keep their texture coordinates and normals.
Faces that don't (new geometry) get a flat normal and texture coordinate 0,0.
Deleting every face of a material removes that material's geometry.
Only the main level geometry is rebuilt; everything else in the file is copied.
"""
import math
import re
import struct
import sys

P = {0x00: 0, 0x10: 1, 0x11: 0, 0x12: 1, 0x13: 1, 0x14: 1, 0x15: 0, 0x16: 16, 0x17: 12,
     0x18: 16, 0x19: 12, 0x1A: 9, 0x1B: 3, 0x1C: 3, 0x20: 1, 0x21: 1, 0x22: 1, 0x23: 2,
     0x24: 1, 0x25: 1, 0x26: 1, 0x27: 1, 0x28: 1, 0x29: 1, 0x2A: 1, 0x2B: 1, 0x30: 1,
     0x31: 1, 0x32: 1, 0x33: 1, 0x34: 32, 0x40: 1, 0x41: 0, 0x50: 1, 0x60: 1, 0x70: 3,
     0x71: 2, 0x72: 1}

# ---------- LZ10 ----------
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
    """Standard LZ10 with real back-references (sizes close to the originals).
    Avoids displacement 1, like Nintendo's VRAM-safe encoder."""
    if len(d) >= 1 << 24:
        sys.exit("file too large for LZ10")
    out = bytearray(b"\x10" + len(d).to_bytes(3, "little"))
    chains = {}
    pos, n = 0, len(d)

    def add(i):
        if i + 3 <= n:
            chains.setdefault(d[i:i + 3], []).append(i)

    while pos < n:
        flag_at = len(out); out.append(0)
        for bit in range(8):
            if pos >= n:
                break
            best_len, best_disp = 0, 0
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

# ---------- decoding original lists ----------
def sx(v, bits):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v

def decode_faces(d, off):
    """Return faces as lists of corners: ((x, y, z) stored units, normal word, texcoord word)."""
    end = off + 4 + 4 * struct.unpack_from("<I", d, off)[0]
    p = off + 4
    x = y = z = 0
    nrm = tex = 0
    prim, strip, faces = 0, [], []

    def emit():
        strip.append(((x, y, z), nrm, tex))
        n = len(strip)
        if prim == 0 and n == 3:
            faces.append(list(strip)); strip.clear()
        elif prim == 1 and n == 4:
            faces.append(list(strip)); strip.clear()
        elif prim == 2 and n >= 3:
            a, b, c = strip[-3:]
            faces.append([a, b, c] if n % 2 else [b, a, c])
        elif prim == 3 and n >= 4 and n % 2 == 0:
            a, b, c, e = strip[-4:]
            faces.append([a, b, e, c])

    while p < end:
        cmds = d[p:p + 4]; p += 4
        for c in cmds:
            a = struct.unpack_from(f"<{P[c]}I", d, p); p += 4 * P[c]
            if c == 0x40: prim, strip = a[0] & 3, []
            elif c == 0x21: nrm = a[0]
            elif c == 0x22: tex = a[0]
            elif c == 0x23: x, y, z = sx(a[0], 16), sx(a[0] >> 16, 16), sx(a[1], 16); emit()
            elif c == 0x24:
                x, y, z = sx(a[0], 10) << 6, sx(a[0] >> 10, 10) << 6, sx(a[0] >> 20, 10) << 6; emit()
            elif c == 0x25: x, y = sx(a[0], 16), sx(a[0] >> 16, 16); emit()
            elif c == 0x26: x, z = sx(a[0], 16), sx(a[0] >> 16, 16); emit()
            elif c == 0x27: y, z = sx(a[0], 16), sx(a[0] >> 16, 16); emit()
            elif c == 0x28:
                x += sx(a[0], 10) / 8; y += sx(a[0] >> 10, 10) / 8; z += sx(a[0] >> 20, 10) / 8; emit()
            elif c not in (0x00, 0x41):
                sys.exit(f"command {c:#x} in a level list; not supported yet")
    return faces

def key(pos):
    return tuple(round(v * 8) for v in pos)   # 1/8 unit grid = VTX_DIFF precision

def face_key(keys):
    """Winding-aware key: same cycle of positions, any starting corner."""
    keys = tuple(keys)
    i = keys.index(min(keys))
    return keys[i:] + keys[:i]

# ---------- OBJ reading ----------
class Face(list):
    """Corner positions; .uvs holds the OBJ texture coordinates (or None)."""
    uvs = None

def read_obj(path):
    verts, uvs_all, groups, cur = [], [], {}, None
    for line in open(path, encoding="utf-8", errors="replace"):
        t = line.split()
        if not t:
            continue
        if t[0] == "v":
            verts.append(tuple(float(v) for v in t[1:4]))
        elif t[0] == "vt":
            uvs_all.append((float(t[1]), float(t[2]) if len(t) > 2 else 0.0))
        elif t[0] in ("o", "g"):
            m = re.search(r"mat(\d+)", " ".join(t[1:]))
            if m:
                cur = int(m.group(1))
            elif t[0] == "o":
                cur = None
        elif t[0] == "f":
            idx, tidx = [], []
            for item in t[1:]:
                parts = item.split("/")
                i = int(parts[0])
                idx.append(i - 1 if i > 0 else len(verts) + i)
                if len(parts) > 1 and parts[1]:
                    j = int(parts[1])
                    tidx.append(j - 1 if j > 0 else len(uvs_all) + j)
            face = Face(verts[i] for i in idx)
            if len(tidx) == len(idx):
                face.uvs = [uvs_all[j] for j in tidx]
            groups.setdefault(cur, []).append(face)
    return groups

AXES = {
    "as exported (Y up)": lambda a, b, c: (a, b, c),
    "Z up": lambda a, b, c: (a, c, -b),
    "Z up (flipped)": lambda a, b, c: (a, -c, b),
}

# ---------- encoding ----------
def pack(cmds):
    """cmds: list of (command, [params]). Packs 4 commands per word."""
    out = []
    for i in range(0, len(cmds), 4):
        chunk = cmds[i:i + 4]
        ids = [c for c, _ in chunk] + [0] * (4 - len(chunk))
        out.append(ids[0] | ids[1] << 8 | ids[2] << 16 | ids[3] << 24)
        for _, params in chunk:
            out.extend(params)
    return out

def enc_normal(n):
    l = math.sqrt(sum(v * v for v in n)) or 1.0
    q = [max(-512, min(511, round(v / l * 511))) & 0x3FF for v in n]
    return q[0] | q[1] << 10 | q[2] << 20

def flat_normal(pts):
    a, b, c = pts[0], pts[1], pts[2]
    u = [b[i] - a[i] for i in range(3)]
    v = [c[i] - a[i] for i in range(3)]
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])

def encode_list(faces):
    """Compact encoding. Each list starts from a clean state (absolute vertex,
    explicit normal and texcoord), because GPU state carries over between lists."""
    clipped = 0
    cmds = []
    last_pos = last_nrm = last_tex = None
    for prim, size in ((0, 3), (1, 4)):
        group = [f for f in faces if len(f) == size]
        if not group:
            continue
        cmds.append((0x40, [prim]))
        for f in group:
            for pos, nrm, tex in f:
                q = []
                for v in pos:
                    r = round(v)
                    clipped += not -32768 <= r <= 32767
                    q.append(max(-32768, min(32767, r)))
                # same order as the game's own lists: TEXCOORD, then NORMAL, then the
                # vertex. Some materials compute texture coordinates when NORMAL
                # runs, so a new TEXCOORD is always followed by a NORMAL.
                if tex != last_tex:
                    cmds.append((0x22, [tex])); last_tex = tex
                    cmds.append((0x21, [nrm])); last_nrm = nrm
                elif nrm != last_nrm:
                    cmds.append((0x21, [nrm])); last_nrm = nrm
                u = [c & 0xFFFF for c in q]
                if last_pos is None:
                    cmds.append((0x23, [u[0] | u[1] << 16, u[2]]))
                elif q[2] == last_pos[2]:
                    cmds.append((0x25, [u[0] | u[1] << 16]))
                elif q[1] == last_pos[1]:
                    cmds.append((0x26, [u[0] | u[2] << 16]))
                elif q[0] == last_pos[0]:
                    cmds.append((0x27, [u[1] | u[2] << 16]))
                elif all(abs(q[i] - last_pos[i]) <= 63 for i in range(3)):
                    dd = [((q[i] - last_pos[i]) * 8) & 0x3FF for i in range(3)]
                    cmds.append((0x28, [dd[0] | dd[1] << 10 | dd[2] << 20]))
                else:
                    cmds.append((0x23, [u[0] | u[1] << 16, u[2]]))
                last_pos = q
        cmds.append((0x41, []))
    words = pack(cmds)
    return struct.pack(f"<I{len(words)}I", len(words), *words), clipped

def texture_sizes(d, mat_count, texdir):
    """Pixel size of each material's texture PNG (from the name stored in the level)."""
    if not texdir:
        return {}
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import scn2obj
    out = {}
    for i in range(mat_count):
        name = scn2obj.tex_name(*struct.unpack_from("<2I", d, 0xC8 + 24 * i))
        path = scn2obj.find_png(texdir, name) if name else None
        if path:
            out[i] = scn2obj.png_size(path)
    return out

POLY_BUDGET = 2048   # DS hardware: about 2,048 polygons per frame

# ---------- main ----------
def main():
    argv = sys.argv[1:]
    new_mat = None
    if "--new-mat" in argv:
        k = argv.index("--new-mat")
        try:
            new_mat = int(argv[k + 1])
        except (IndexError, ValueError):
            sys.exit("--new-mat needs a material number, e.g. --new-mat 5")
        del argv[k:k + 2]
    rescale = None
    if "--rescale" in argv:
        k = argv.index("--rescale")
        rescale = 1.0
        if k + 1 < len(argv):
            try:
                rescale = float(argv[k + 1])
                del argv[k + 1]
            except ValueError:
                pass
        del argv[k]
        if rescale < 1.0:
            sys.exit("--rescale factor must be 1.0 or more")
    texdir = None
    if "--texdir" in argv:
        k = argv.index("--texdir")
        texdir = argv[k + 1]
        del argv[k:k + 2]
    move_end = None
    if "--move-to-end" in argv:
        k = argv.index("--move-to-end")
        try:
            move_end = int(argv[k + 1])
        except (IndexError, ValueError):
            sys.exit("--move-to-end needs a material number")
        del argv[k:k + 2]
    args = [a for a in argv if a not in ("--raw", "--force", "--grow")]
    if len(args) != 3:
        sys.exit(__doc__)
    src, obj_path, dst = args
    import os
    if os.path.abspath(src) == os.path.abspath(dst):
        sys.exit("Output must be a different file than the original .SCN "
                 "(keep the original: every later run needs it). Use e.g. mod/A0_000.SCN")
    if not os.path.isfile(obj_path):
        sys.exit(f"OBJ not found: {obj_path}")
    raw = open(src, "rb").read()
    d = bytearray(lz10_decode(raw) if raw[0] == 0x10 else raw)

    m = struct.unpack_from("<12i", d, 0x8C)
    scale = (m[0] / 4096, m[4] / 4096, m[8] / 4096)
    trans = (m[9] / 4096, m[10] / 4096, m[11] / 4096)
    mat_end, mat_count = struct.unpack_from("<2I", d, 0xC0)
    table = struct.unpack_from("<I", d, mat_end)[0]
    offsets = list(struct.unpack_from(f"<{mat_count}I", d, table))

    originals = {i: decode_faces(d, o) for i, o in enumerate(offsets) if o}
    lookup = {}   # (material, face key) -> list of original faces (handles duplicates)
    for i, faces in originals.items():
        for f in faces:
            lookup.setdefault((i, face_key(key(c[0]) for c in f)), []).append(f)
    all_keys = {k for (_, k) in lookup}

    groups = read_obj(obj_path)

    def to_stored(axis_fn, pt):
        w = axis_fn(*pt)
        return tuple((w[i] - trans[i]) / scale[i] * 4096 for i in range(3))

    # pick the axis convention that matches the most original faces
    sample = [f for fs in groups.values() for f in fs][:2000]
    best = max(AXES.items(), key=lambda kv: sum(
        face_key(key(to_stored(kv[1], p)) for p in f) in all_keys for f in sample))
    axis_name, axis_fn = best
    print(f"axis convention: {axis_name}")

    # faces in objects without a matNN name (e.g. everything imported as one
    # object): give each one back to the material it originally came from
    unnamed = groups.pop(None, [])
    if unnamed:
        by_key = {}
        for (i, k), faces in lookup.items():
            by_key.setdefault(k, []).extend([i] * len(faces))
        named_use = {}
        for i, fs in groups.items():
            for pts in fs:
                k = face_key(key(to_stored(axis_fn, p)) for p in pts)
                named_use[(i, k)] = named_use.get((i, k), 0) + 1
        for (i, k), n in named_use.items():   # don't hand out faces a named object claims
            for _ in range(n):
                if i in by_key.get(k, []):
                    by_key[k].remove(i)
        if new_mat is not None and not 0 <= new_mat < mat_count:
            sys.exit(f"--new-mat {new_mat}: this level has materials 0-{mat_count - 1}")
        recovered, skipped, assigned = 0, 0, 0
        for pts in unnamed:
            k = face_key(key(to_stored(axis_fn, p)) for p in pts)
            if by_key.get(k):
                groups.setdefault(by_key[k].pop(0), []).append(pts); recovered += 1
            elif new_mat is not None:
                groups.setdefault(new_mat, []).append(pts); assigned += 1
            else:
                skipped += 1
        msg = f"{len(unnamed)} faces had no 'matNN' object name: {recovered} matched to their original material"
        if assigned:
            msg += f", {assigned} new faces given material {new_mat}"
        if skipped:
            msg += (f", {skipped} new faces skipped (name their object like mat05, "
                    f"or use --new-mat 5)")
        print(msg)

    region_start = table + 4 * mat_count
    # the original geometry area is the run of back-to-back lists right after
    # the offset table; lists placed at the end of the file by an earlier
    # --grow are not part of it
    def list_end(o):
        return o + 4 + 4 * struct.unpack_from("<I", d, o)[0]
    starts = sorted({o for o in offsets if o})
    region_end = region_start
    for o in starts:
        if o != region_end:
            break
        region_end = list_end(o)
    tail = [o for o in starts if o >= region_end]
    old_lists = {i: bytes(d[o:list_end(o)]) for i, o in enumerate(offsets) if o}
    if tail:
        # earlier appended lists: drop them from the end of the file (they are
        # written again below) if nothing else follows them
        cut = min(tail)
        chain = cut
        for o in sorted(tail):
            chain += (-chain) % 4
            if o != chain:
                break
            chain = list_end(o)
        if chain + (-chain) % 4 >= len(d) and cut > region_end:
            del d[cut:]
    blobs = {}   # material -> encoded list (None = removed)
    final_faces = {}   # material -> faces (stored units), for --rescale

    tex_sizes, uv_faces = texture_sizes(d, mat_count, texdir), 0
    total_kept = total_new = total_clipped = 0
    for i in range(mat_count):
        if not offsets[i] and i not in groups:
            continue
        new_faces, kept, added = [], 0, 0
        for pts in groups.get(i, []):
            stored = [to_stored(axis_fn, p) for p in pts]
            candidates = lookup.get((i, face_key(key(s) for s in stored)))
            if candidates:
                new_faces.append(candidates.pop(0)); kept += 1
                continue
            nrm = enc_normal(flat_normal([axis_fn(*p) for p in pts]))
            tex = [0] * len(stored)
            size = tex_sizes.get(i)
            if size and getattr(pts, "uvs", None):
                # OBJ UV (0..1 of the image, V up) -> DS texels, s12.4
                tex = [(round(u * size[0] * 16) & 0xFFFF) | ((round((1 - v) * size[1] * 16) & 0xFFFF) << 16)
                       for u, v in pts.uvs]
                uv_faces += 1
            corners = [(s, nrm, t) for s, t in zip(stored, tex)]
            for j in range(1, len(corners) - 1) if len(corners) > 4 else [None]:
                new_faces.append(corners if j is None else [corners[0], corners[j], corners[j + 1]])
            added += 1
        before = len(originals.get(i, []))
        if new_faces:
            final_faces[i] = new_faces
        if kept == before and not added:
            total_kept += kept
            continue   # untouched material: keep the original list byte for byte
        if not new_faces:
            if offsets[i]:
                blobs[i] = None
                print(f"  mat{i:02d}: removed completely ({before} faces)")
            continue
        blob, clipped = encode_list(new_faces)
        total_clipped += clipped
        blobs[i] = blob
        total_kept += kept; total_new += added
        print(f"  mat{i:02d}: {before} -> {kept + added} faces "
              f"({before - kept} removed, {added} new)")

    total_before = sum(len(f) for f in originals.values())
    if total_kept < total_before / 2 and "--force" not in sys.argv:
        sys.exit(f"STOPPED: only {total_kept} of {total_before} original faces were found in "
                 f"the OBJ. This usually means the OBJ comes from a different level, or "
                 f"was exported with different axis settings. Nothing was written. If you "
                 f"really deleted that much, run again with --force.")

    if rescale is not None:
        # world-space extent needed around the level's current centre
        need = [0.0, 0.0, 0.0]
        for faces in final_faces.values():
            for f in faces:
                for pos, _, _ in f:
                    for a in range(3):
                        need[a] = max(need[a], abs(pos[a] / 4096 * scale[a]))
        new_scale = []
        for a in range(3):
            half = max(8 * scale[a] * rescale, need[a] * 1.001)
            new_scale.append(round(half / 7.99 * 4096) / 4096)
        factor = [scale[a] / new_scale[a] for a in range(3)]
        blobs = {i: b for i, b in blobs.items() if b is None}   # keep removals
        total_clipped = 0
        for i, faces in final_faces.items():
            moved = [[(tuple(pos[a] * factor[a] for a in range(3)), n, t)
                      for pos, n, t in f] for f in faces]
            blobs[i], clipped = encode_list(moved)
            total_clipped += clipped
        struct.pack_into("<i", d, 0x8C, round(new_scale[0] * 4096))
        struct.pack_into("<i", d, 0x8C + 16, round(new_scale[1] * 4096))
        struct.pack_into("<i", d, 0x8C + 32, round(new_scale[2] * 4096))
        lo = [trans[a] - 8 * new_scale[a] for a in range(3)]
        hi = [trans[a] + 8 * new_scale[a] for a in range(3)]
        print("rescaled level box: " + ", ".join(
            f"{'xyz'[a]} {lo[a]:.2f}..{hi[a]:.2f}" for a in range(3)) +
            f" (was {', '.join(f'{trans[a] - 8 * scale[a]:.2f}..{trans[a] + 8 * scale[a]:.2f}' for a in range(3))})")
        print("NOTE: collision (.COL) is not changed; geometry outside the old box has none")
        if "--grow" not in sys.argv:
            sys.argv.append("--grow")   # every list is re-encoded, so it needs room

    # lay every list out again, back to back, inside the original region;
    # lists that no longer fit go to the end of the file (only with --grow)
    order = sorted(range(mat_count), key=lambda k: offsets[k] or 1 << 31)
    final = {}
    for i in order:
        if i in blobs:
            final[i] = blobs[i]
        elif offsets[i]:
            final[i] = old_lists[i]
    room = region_end - region_start
    needed = sum(len(b) for b in final.values() if b)
    grow = "--grow" in sys.argv
    if move_end is not None:
        if not final.get(move_end):
            sys.exit(f"--move-to-end {move_end}: that material has no geometry")
        grow = True
        print(f"TEST: mat{move_end:02d} is moved unchanged to the end of the file")
    if needed > room and not grow:
        sys.exit(f"ERROR: edited geometry needs {needed:,} bytes but the level only has "
                 f"{room:,}. Remove {needed - room:,} bytes' worth (fewer new faces), "
                 f"or add --grow to put the extra at the end of the file "
                 f"(experimental). Nothing was written.")
    # unchanged lists first (in original order), then edited ones, so that
    # only edited lists ever move to the end of the file
    pos, inside, overflow = region_start, [], []
    for i in [k for k in order if k not in blobs] + [k for k in order if k in blobs]:
        blob = final.get(i)
        if blob is None:
            offsets[i] = 0
            continue
        if i != move_end and pos + len(blob) <= region_end:
            offsets[i] = pos
            inside.append(blob)
            pos += len(blob)
        else:
            overflow.append((i, blob))
    used = pos - region_start
    d[region_start:region_end] = b"".join(inside) + b"\0" * (room - used)
    if overflow:
        while len(d) % 4:
            d.append(0)
        grown = len(d)
        for i, blob in overflow:
            offsets[i] = len(d)
            d += blob
        print(f"geometry space: {used:,} of {room:,} bytes used in place, "
              f"{len(d) - grown:,} bytes appended at the end "
              f"({', '.join(f'mat{i:02d}' for i, _ in overflow)}) - EXPERIMENTAL")
    else:
        print(f"geometry space: {used:,} of {room:,} bytes used, file size unchanged")
    struct.pack_into(f"<{mat_count}I", d, table, *offsets)
    out = bytes(d) if "--raw" in sys.argv else lz10_encode(bytes(d))
    open(dst, "wb").write(out)
    print(f"kept {total_kept} original faces, added {total_new} new faces")
    if total_new:
        print(f"  new faces with UVs from Blender: {uv_faces}"
              + ("" if texdir else "  (add --texdir <your dump> to use the UVs of new faces)"))
    level_faces = sum(len(f) for f in final_faces.values()) if final_faces else 0
    if level_faces > POLY_BUDGET * 3 // 4:
        print(f"NOTE: the level now has about {level_faces:,} polygons. The DS-style renderer "
              f"draws roughly {POLY_BUDGET:,} per frame (enemies, weapon and effects included); "
              f"past that, geometry breaks up on screen.")
    if total_clipped:
        print(f"WARNING: {total_clipped} vertex coordinates were outside the level's "
              f"bounding box and got clamped")
    print(f"wrote {dst} ({'uncompressed' if '--raw' in sys.argv else 'LZ10'}, {len(out):,} bytes)")

if __name__ == "__main__":
    main()
