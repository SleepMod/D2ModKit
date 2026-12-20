r"""levelbuild.py - write a whole Dementium II level (.SCN + .COL) from a list of faces.

Used by blender_level.py (the level builder behind `d2mod.py build`). A face is a dict:

    tex   texture stem ("snow01")            attr  4 material words (render settings)
    pts   world corners [(x, y, z), ...]     uv    texels per corner [(s, t), ...]
    col   collision type (int) or None (not solid)

write_scn(template, faces, out, sector=R) keeps everything of the template that is
not geometry (entities, scripts, visibility records, start points) and replaces:
the material table (one record per distinct tex+attr), the set block and offset
table, every display list, the level box (matrix at 0x8C) and, with sector=R, the
visibility region (planes and box scaled so their apothem becomes R).
Only single-set templates (like A0_000) are supported.
"""
import os, struct, sys, math

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from obj2scn import lz10_decode, lz10_encode, encode_list, enc_normal
from scnmat import enc_name
import coltool

def face(tex, attr, pts, uv, col=None):
    return {"tex": tex, "attr": tuple(attr), "pts": [tuple(p) for p in pts],
            "uv": [tuple(u) for u in uv], "col": col}

def normal(pts):
    a, b, c = pts[0], pts[1], pts[2]
    u = [b[i] - a[i] for i in range(3)]; v = [c[i] - a[i] for i in range(3)]
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])

def transform(faces, tx=0.0, ty=0.0, tz=0.0, rot=0, scale=1.0):
    """Copy faces rotated by rot degrees (multiple of 90) about Y, scaled, then moved."""
    c, s = round(math.cos(math.radians(rot))), round(math.sin(math.radians(rot)))
    out = []
    for f in faces:
        g = dict(f)
        g["pts"] = [(scale * (c * x + s * z) + tx, scale * y + ty, scale * (-s * x + c * z) + tz)
                    for x, y, z in f["pts"]]
        out.append(g)
    return out

def _load(path):
    raw = open(path, "rb").read()
    return bytearray(lz10_decode(raw) if raw[0] == 0x10 else raw)

def _list_end(d, o):
    return o + 4 + 4 * struct.unpack_from("<I", d, o)[0]

def patch_entities(d, env_from=None, strings=None, nodes=None, log=print):
    """env_from: SCN whose first environment record (header words 22/23, 88 bytes)
    gives everything after name + position (fog, light colours...).
    strings: {old: new} same-length script strings (e.g. "a0_001 start": "t1_000 start").
    nodes: {name: (x, y, z)} new positions of named 48-byte nodes (header words 0/1)."""
    import scn2obj
    if env_from:
        s = _load(env_from)
        sn, so = struct.unpack_from("<2I", s, 22 * 4)
        dn, do = struct.unpack_from("<2I", d, 22 * 4)
        if sn and dn:
            d[do + 20:do + 88] = s[so + 20:so + 88]
            log(f"environment values copied from {os.path.basename(env_from)}")
    for old, new in (strings or {}).items():
        if len(old) != len(new):
            sys.exit(f"string {old!r} -> {new!r}: must keep the same length")
        k = bytes(d).count(old.encode() + b"\0")
        if k != 1:
            sys.exit(f"string {old!r} found {k} times")
        i = bytes(d).index(old.encode() + b"\0")
        d[i:i + len(new)] = new.encode()
        log(f"script string {old!r} -> {new!r}")
    if nodes:
        n, o = struct.unpack_from("<2I", d, 0)
        found = set()
        for i in range(n):
            r = o + 48 * i
            name = scn2obj.tex_name(*struct.unpack_from("<2I", d, r))
            if name in nodes:
                struct.pack_into("<3i", d, r + 0x20, *(round(v * 4096) for v in nodes[name]))
                found.add(name)
        missing = set(nodes) - found
        if missing:
            sys.exit(f"nodes not found: {sorted(missing)}")
        log(f"moved nodes: {', '.join(sorted(found))}")

TRIGGER_KIND = {"GivePickup": "h20", "EnablePickup": "shank", "EnableDoor": "door", "": "start",
                "EnableSave": "save"}

def add_triggers(d, new, log=print):
    """Append NEW trigger records (notes 3.3l-2). d: decompressed SCN (bytearray, grown in place).
    new: list of dicts  action, arg, undo (strings, '' allowed), box (x0 y0 z0 x1 y1 z1),
    facing (x, z) towards the player or None, word (last u32, default 0xFF002000).
    The record array (old + new), a fresh one-level box tree (root +-2000, one leaf per record, old
    boxes kept) and the new strings are written at the END of the file and the descriptor (header
    word 15) is pointed at them; nothing in the middle moves (appending is safe, notes 3.5)."""
    q = struct.unpack_from("<I", d, 15 * 4)[0]
    if not q:
        sys.exit("template has no trigger table")
    nrec, orec, nnode, onode = struct.unpack_from("<4I", d, q)
    old_box = {}
    for i in range(nnode):
        r = onode + 40 * i
        b = struct.unpack_from("<6iI", d, r)
        if b[6]:
            old_box[b[6]] = b[:6]
    empty = struct.unpack_from("<I", d, orec + 20)[0]       # 4th string ptr of record 0: always ''
    if _cstr(d, empty) != "":
        sys.exit("could not find the empty script string")
    def align():
        d.extend(b"\0" * ((-len(d)) % 4))
    # strings
    sptr = {"": empty}
    for t in new:
        for s in (t["action"], t.get("arg", ""), t.get("undo", "")):
            if s not in sptr:
                sptr[s] = len(d); d.extend(s.encode("latin-1") + b"\0")
    align()
    # records
    new_orec = len(d)
    d.extend(d[orec:orec + 40 * nrec])
    for k, t in enumerate(new):
        fx, fz = t.get("facing") or (0.0, 1.0)
        n = math.hypot(fx, fz) or 1.0
        # words 0/1 = the trigger's NAME (base 40): a transition "<section> <name>" arrives at this trigger
        h1, h2 = name40(t.get("name") or f"trig_{k + 1}")
        d.extend(struct.pack("<2I4I3iI", h1, h2, sptr[t["action"]], sptr[t.get("arg", "")],
                             sptr[t.get("undo", "")], empty,
                             round(fx / n * 4096), 0, round(fz / n * 4096), t.get("word", 0xFF002000)))
    total = nrec + len(new)
    # tree: root + one leaf per record
    new_onode = len(d)
    big = 2000 * 4096
    kids = [new_onode + 40 * (i + 1) for i in range(total)]
    d.extend(struct.pack("<6i4I", -big, -big, -big, big, big, big, 0, 0, 0, kids[0]))
    for i in range(total):
        rec = new_orec + 40 * i
        if i < nrec:
            box = old_box.get(orec + 40 * i)
            if box is None:
                box = (0, -62 * 4096, 0, 4096, -58 * 4096, 4096)     # had no leaf: park it far below
        else:
            b = new[i - nrec]["box"]
            lo = [min(b[a], b[a + 3]) for a in range(3)]; hi = [max(b[a], b[a + 3]) for a in range(3)]
            box = tuple(round(v * 4096) for v in lo + hi)
        nxt = kids[i + 1] if i + 1 < total else 0
        d.extend(struct.pack("<6i4I", *box, rec, new_onode, nxt, 0))
    struct.pack_into("<4I", d, q, total, new_orec, total + 1, new_onode)
    log(f"trigger records: {nrec} + {len(new)} new (" + ", ".join(f"{t['action']} {t.get('arg', '')!r}" for t in new) + ")")

B40 = {c: i + 1 for i, c in enumerate("abcdefghijklmnopqrstuvwxyz")}
B40.update({c: 27 + i for i, c in enumerate("0123456789")}); B40.update({" ": 37, ".": 38, "_": 39})

def name40(name):
    """Base-40 u64 (lo, hi) of a node / texture name, left-aligned (notes 3.1, 3.3d)."""
    name = name.lower()
    if len(name) > 12 or set(name) - set(B40):
        sys.exit(f"name {name!r}: max 12 characters a-z 0-9 _ .")
    v = 0
    for ch in name:
        v = v * 40 + B40[ch]
    v *= 40 ** (12 - len(name))
    return v & 0xFFFFFFFF, v >> 32

def model_block(src, index=None, name=None):
    """A node model block as (bytes, offset-of-block-start) from an SCN node (by name or index) or an
    .MSH file (same layout, offsets from the file start). Internal offsets: words 2 and 13 (notes 3.3m)."""
    if src.lower().endswith(".msh"):
        return open(src, "rb").read(), 0
    d = _load(src)
    n, o, bn, bo = struct.unpack_from("<4I", d, 0)
    import scn2obj
    if index is None:
        names = [scn2obj.tex_name(*struct.unpack_from("<2I", d, o + 48 * i)) for i in range(n)]
        if name not in names:
            sys.exit(f"{os.path.basename(src)}: no node {name!r} (has {', '.join(names)})")
        index = names.index(name)
    ptrs = sorted(set(struct.unpack_from(f"<{bn}I", d, bo)))
    b = struct.unpack_from("<I", d, bo + 4 * index)[0]
    end = min([p for p in ptrs if p > b] + [bo])
    return bytes(d[b:end]), b

def add_nodes(d, new, log=print):
    """Append NEW 48-byte nodes (header words 0/1) and their model blocks (words 2/3) at the file end.
    new: list of dicts  name (<=12 chars), id (u32: pickup id, its hundreds seem to pick the item type),
    pos (x, y, z), block = (bytes, source offset) from model_block(), yaw (degrees, optional).
    Node: +0 name, +8 0xFFFF0000|index, +12 id, +16 quaternion (0,0,0,1)*4096, +32 position (20.12)."""
    n, o, bn, bo = struct.unpack_from("<4I", d, 0)
    if bn != n:
        sys.exit(f"node table {n} vs block table {bn}: not supported")
    def align():
        d.extend(b"\0" * ((-len(d)) % 4))
    align()
    starts = []
    for t in new:
        blk, src = t["block"]
        b = bytearray(blk)
        start = len(d)
        mat = struct.unpack_from("<I", b, 8)[0] - src     # word 2 -> 3x3 rotation + translation (+0x54 for
        for w in (2, 13):                                # one material, +0x6C for two: word 14 = count)
            v = struct.unpack_from("<I", b, 4 * w)[0]
            struct.pack_into("<I", b, 4 * w, start + v - src)
        yaw = t.get("yaw", 0.0)
        if yaw:                                          # turn around the vertical axis, keep the model's tilt
            c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
            M = [list(struct.unpack_from("<3i", b, mat + 12 * r)) for r in range(3)]
            R = [[c, 0, -s], [0, 1, 0], [s, 0, c]]
            out = [[round(sum(R[i][k] * M[k][j] for k in range(3))) for j in range(3)] for i in range(3)]
            struct.pack_into("<9i", b, mat, *(v for row in out for v in row))
        d.extend(b); align(); starts.append(start)
    new_o = len(d)
    d.extend(d[o:o + 48 * n])
    for k, t in enumerate(new):
        lo, hi = name40(t["name"])
        x, y, z = (round(v * 4096) for v in t["pos"])
        d.extend(struct.pack("<2I2I4i3iI", lo, hi, 0xFFFF0000 | (n + k), t["id"], 0, 0, 0, 4096, x, y, z, 0))
    new_bo = len(d)
    d.extend(d[bo:bo + 4 * n])
    d.extend(struct.pack(f"<{len(new)}I", *starts))
    struct.pack_into("<4I", d, 0, n + len(new), new_o, n + len(new), new_bo)
    log(f"nodes: {n} + {len(new)} new (" + ", ".join(f"{t['name']} id {t['id']}" for t in new) + ")")

def sound_record(src, name):
    """24-byte sound record (header words 16/17, notes 3.3g-3) named `name` from level `src`."""
    d = _load(src)
    n, o = struct.unpack_from("<2I", d, 16 * 4)
    import scn2obj
    for i in range(n):
        r = o + 24 * i
        if scn2obj.tex_name(*struct.unpack_from("<2I", d, r)) == name.lower():
            return bytes(d[r:r + 24])
    sys.exit(f"{os.path.basename(src)}: no sound record {name!r}")

def sound_trigger_word(src, name):
    """Last word of the source level's PlaySound trigger for record `name` (top byte pairs with the record's
    flag byte +15: doctor lines 05 -> 04, 03 -> 02, 01 -> 00; pacode 00 -> 00). Default 0x000C8000."""
    d = _load(src)
    q = struct.unpack_from("<I", d, 60)[0]
    if q:
        nrec, orec = struct.unpack_from("<2I", d, q)
        for i in range(nrec):
            r = orec + 40 * i
            a, b = struct.unpack_from("<2I", d, r + 8)
            if a and _cstr(d, a) == "PlaySound" and b and _cstr(d, b).lower() == name.lower():
                return struct.unpack_from("<I", d, r + 36)[0]
    return 0x000C8000

def add_sounds(d, new, log=print):
    """Append sound records to the table at header words 16/17 (copied to the file end).
    new: list of (name, 24-byte record from sound_record()); the record is renamed to `name`
    so a trigger PlaySound '<name>' plays it."""
    n, o = struct.unpack_from("<2I", d, 16 * 4)
    d.extend(b"\0" * ((-len(d)) % 4))
    new_o = len(d)
    d.extend(d[o:o + 24 * n])
    for name, rec in new:
        r = bytearray(rec)
        struct.pack_into("<2I", r, 0, *name40(name))
        d.extend(r)
    struct.pack_into("<2I", d, 16 * 4, n + len(new), new_o)
    log(f"sound records: {n} + {len(new)} new ({', '.join(nm for nm, _ in new)})")

def enemy_record(src, name):
    """40-byte enemy record (header words 26/27, notes 3.3n) named `name` from level `src`."""
    d = _load(src)
    n, o = struct.unpack_from("<2I", d, 26 * 4)
    import scn2obj
    for i in range(n):
        r = o + 40 * i
        if scn2obj.tex_name(*struct.unpack_from("<2I", d, r)) == name.lower():
            return bytes(d[r:r + 40])
    sys.exit(f"{os.path.basename(src)}: no enemy record {name!r}")

def add_enemies(d, new, log=print):
    """Append enemy records (words 26/27) and their spawn points (words 24/25) at the file end.
    new: list of dicts  name, rec (40 B from enemy_record), spawns [(x, y, z, angle_degrees)].
    Spawn record (32 B): name, pos (20.12), 0x10000000, angle (u32, 0x40000000 = 90 deg), 0.
    The record keeps its type/count bytes; its spawn list is replaced by the new points."""
    sn, so = struct.unpack_from("<2I", d, 24 * 4)
    en, eo = struct.unpack_from("<2I", d, 26 * 4)
    q = struct.unpack_from("<I", d, 15 * 4)[0]
    empty = struct.unpack_from("<I", d, struct.unpack_from("<I", d, q + 4)[0] + 20)[0]   # '' string
    d.extend(b"\0" * ((-len(d)) % 4))
    new_so = len(d)
    d.extend(d[so:so + 32 * sn])
    spawn_at = []
    k = 0
    for e in new:
        offs = []
        for j, (x, y, z, ang) in enumerate(e["spawns"]):
            off = new_so + 32 * (sn + k)
            nm = name40(f"sp_{e['name'][:6]}_{j + 1}")
            a = round((ang % 360) / 360 * 2 ** 32) & 0xFFFFFFFF
            d.extend(struct.pack("<2I3i3I", *nm, round(x * 4096), round(y * 4096), round(z * 4096),
                                 0x10000000, a, 0))
            offs.append(off); k += 1
        spawn_at.append(offs)
    lists = []
    for offs in spawn_at:
        lists.append(len(d))
        d.extend(struct.pack(f"<{len(offs)}I", *offs))
    new_eo = len(d)
    d.extend(d[eo:eo + 40 * en])
    for e, lst, offs in zip(new, lists, spawn_at):
        r = bytearray(e["rec"])
        struct.pack_into("<2I", r, 0, *name40(e["name"]))
        r[19] = len(offs)                                  # n_spawns
        struct.pack_into("<I", r, 20, lst)
        struct.pack_into("<2I", r, 32, empty, empty)
        d.extend(r)
    struct.pack_into("<2I", d, 24 * 4, sn + k, new_so)
    struct.pack_into("<2I", d, 26 * 4, en + len(new), new_eo)
    log(f"enemies: {en} + {len(new)} new (" + ", ".join(f"{e['name']} type {e['rec'][16]}" for e in new)
        + f"), spawn points {sn} + {k}")

def make_save(d, log=print):
    """Turn A0's GivePickup (H20 pickups) record into a save point: EnableSave '' / DisableSave
    (as in H1_007 / N0_01A, notes 3.3l-2). The 27-byte argument string 'H20_pk01 H20_pk02 H20_pk03'
    is overwritten in place with 'EnableSave\\0DisableSave\\0', so no offsets move. Trigger kind 'h20' -> 'save'."""
    _, trig = read_triggers(d)
    if "h20" not in trig:
        sys.exit("template has no GivePickup record to turn into a save point")
    rec = trig["h20"][0]
    act, arg, undo, extra = struct.unpack_from("<4I", d, rec + 8)
    old = _cstr(d, arg)
    new = b"EnableSave\0DisableSave\0"
    if len(old) + 1 < len(new):
        sys.exit(f"argument string {old!r} too short for the save strings")
    d[arg:arg + len(old) + 1] = new + b"\0" * (len(old) + 1 - len(new))
    # action, argument = the empty string the record already uses, undo action
    struct.pack_into("<3I", d, rec + 8, arg, undo, arg + 11)
    struct.pack_into("<I", d, rec + 36, 0xFF002000)          # last word as in the original save records
    log("save point: GivePickup record -> EnableSave / DisableSave")

def _cstr(d, o):
    return bytes(d[o:d.index(b"\0", o)]).decode("latin-1")

def read_triggers(d):
    """Trigger table (header word 15 -> descriptor: u32 records, ptr, u32 tree nodes, ptr; notes 3.3l).
    Records (40 B): u32 hash x2, 4 string ptrs (action, argument, undo action, -), 4 s32.
    Tree nodes (40 B): box s32 x0 y0 z0 x1 y1 z1 (20.12), record ptr, parent, next sibling, first child.
    Returns (descriptor, {kind: (record offset, node offset, box)})."""
    q = struct.unpack_from("<I", d, 15 * 4)[0]
    if not q:
        return None, {}
    nrec, orec, nnode, onode = struct.unpack_from("<4I", d, q)
    out = {}
    for i in range(nnode):
        r = onode + 40 * i
        rec = struct.unpack_from("<I", d, r + 24)[0]
        if rec:
            kind = TRIGGER_KIND.get(_cstr(d, struct.unpack_from("<I", d, rec + 8)[0]), f"rec{rec:x}")
            out[kind] = (rec, r, tuple(v / 4096 for v in struct.unpack_from("<6i", d, r)))
    return q, out

def set_trigger_facing(d, kind, normal, log=print):
    """Record +24..+35 = s32 x y z (20.12) unit vector. Door: the side it is used from (A0's north door:
    (0, 0, -1) -> prompt only while looking +Z, measured in Ward 13 2026-12-11). normal = (x, z) horizontal,
    pointing from the door towards the player."""
    _, trig = read_triggers(d)
    rec = trig[kind][0]
    x, z = normal
    n = math.hypot(x, z) or 1.0
    struct.pack_into("<3i", d, rec + 24, round(x / n * 4096), 0, round(z / n * 4096))
    log(f"{kind} trigger used from direction ({x / n:.2f}, {z / n:.2f})")

def set_triggers(d, boxes, log=print):
    """boxes: {kind: (x0, y0, z0, x1, y1, z1)} for kinds door / shank / h20 / start (others keep their box).
    The tree is rewritten as one root region (+-2000) whose children are the trigger boxes; the other
    nodes are zeroed. Interaction spots and the spawn come from these boxes, NOT from the node table."""
    q, trig = read_triggers(d)
    if not q:
        sys.exit("template has no trigger table")
    missing = set(boxes) - set(trig)
    if missing:
        sys.exit(f"trigger kinds not found: {sorted(missing)}")
    nrec, orec, nnode, onode = struct.unpack_from("<4I", d, q)
    order = sorted(trig.items(), key=lambda kv: kv[1][0])
    if nnode < len(order) + 1:
        sys.exit("trigger tree too small")
    d[onode:onode + 40 * nnode] = b"\0" * (40 * nnode)
    big = 2000 * 4096
    kids = [onode + 40 * (i + 1) for i in range(len(order))]
    struct.pack_into("<6i4I", d, onode, -big, -big, -big, big, big, big, 0, 0, 0, kids[0])
    for i, (kind, (rec, _, box)) in enumerate(order):
        b = boxes.get(kind, box)
        lo = [min(b[a], b[a + 3]) for a in range(3)]; hi = [max(b[a], b[a + 3]) for a in range(3)]
        nxt = kids[i + 1] if i + 1 < len(kids) else 0
        struct.pack_into("<6i4I", d, kids[i], *(round(v * 4096) for v in lo + hi), rec, onode, nxt, 0)
    log("trigger boxes: " + ", ".join(f"{k} " + ("moved" if k in boxes else "kept") for k, _ in order))

SOUND_TABLES = {16: 24, 18: 48}   # header word -> record size: hellmachine, hellspeaker

def mute_sounds(d, words=(16, 18), log=print):
    """Silence hellmachine / hellspeaker records without emptying the tables: volume (u16 at +18) = 0,
    speakers (positional, ranges 14/4) moved 500 units down. Emptying a table (count 0) makes the game
    free a zero-size block at exit -> crash at exe+0x1E97CE (notes 3.3g)."""
    for w in words:
        n, o = struct.unpack_from("<2I", d, w * 4)
        size = SOUND_TABLES[w]
        for i in range(n):
            r = o + size * i
            struct.pack_into("<H", d, r + 18, 0)
            if w == 18:
                struct.pack_into("<i", d, r + 28, -500 * 4096)
        log(f"header table {w}/{w + 1}: {n} sound records muted")

def write_scn(template, faces, out, sector=None, log=print, env_from=None, strings=None, nodes=None,
              clear=(), mute=(), origin_box=False, triggers=None, facing=None, save=False,
              extra_triggers=None, extra_nodes=None, extra_sounds=None, extra_enemies=None):
    """save: turn the H20 pickup record into a save point (trigger kind 'save', see make_save).
    extra_triggers: NEW trigger records appended at the end of the file (see add_triggers).
    mute: sound tables (16, 18) silenced by mute_sounds (safe).
    clear: header table words whose record count is set to 0. DON'T use it for 16/18: a section
    with an empty sound table crashes the game on exit."""
    d = _load(template)
    patch_entities(d, env_from, strings, nodes, log)
    mute_sounds(d, mute, log) if mute else None
    if save:
        make_save(d, log)
    if triggers:
        set_triggers(d, triggers, log)
    for kind, nrm2 in (facing or {}).items():
        set_trigger_facing(d, kind, nrm2, log)
    for w in clear:
        log(f"header table {w}/{w + 1}: {struct.unpack_from('<I', d, w * 4)[0]} records -> 0")
        struct.pack_into("<I", d, w * 4, 0)
    mat_end, count = struct.unpack_from("<2I", d, 0xC0)
    table = struct.unpack_from("<I", d, mat_end)[0]
    vis_n, vis_o = struct.unpack_from("<2I", d, 31 * 4)
    vis = [struct.unpack_from("<I", d, vis_o + 4 * i)[0] for i in range(vis_n)]
    if any(struct.unpack_from("<I", d, v + 0x18)[0] != mat_end for v in vis):
        sys.exit("template has more than one geometry set; use a single-set level such as A0_000")
    # free area: old records .. end of the back-to-back run of old lists
    offs = sorted({o for o in struct.unpack_from(f"<{count}I", d, table) if o})
    free_end = table + 4 * count
    for o in offs:
        if o != free_end:
            break
        free_end = _list_end(d, o)

    # materials
    mats, index = [], {}
    for f in faces:
        k = (f["tex"], f["attr"])
        if k not in index:
            index[k] = len(mats); mats.append(k)
    n = len(mats)
    new_end = 0xC8 + 24 * n
    new_table = new_end + 12
    lists_start = new_table + 4 * n
    if lists_start > free_end:
        sys.exit(f"{n} materials don't fit in the template's table area")

    # level box: centre and per-axis scale so every corner fits in +-7.99 stored units
    lo = [min(p[a] for f in faces for p in f["pts"]) for a in range(3)]
    hi = [max(p[a] for f in faces for p in f["pts"]) for a in range(3)]
    # origin_box: level box centred on (0,0,0) (harmless; the interaction spots turned out to be the
    # trigger boxes, see set_triggers, not node - box centre)
    trans = [0.0] * 3 if origin_box else [round((lo[a] + hi[a]) / 2 * 4096) / 4096 for a in range(3)]
    scale = [math.ceil(max(hi[a] - trans[a], trans[a] - lo[a], 0.5) / 7.99 * 4096) / 4096 for a in range(3)]
    struct.pack_into("<12i", d, 0x8C, round(scale[0] * 4096), 0, 0, 0, round(scale[1] * 4096), 0,
                     0, 0, round(scale[2] * 4096), *(round(t * 4096) for t in trans))

    # display lists
    per_mat = [[] for _ in range(n)]
    for f in faces:
        pts = f["pts"]
        stored = [tuple((p[a] - trans[a]) / scale[a] * 4096 for a in range(3)) for p in pts]
        nrm = enc_normal(normal(pts))
        tex = [(round(s * 16) & 0xFFFF) | ((round(t * 16) & 0xFFFF) << 16) for s, t in f["uv"]]
        corners = list(zip(stored, [nrm] * len(pts), tex))
        if len(corners) <= 4:
            per_mat[index[(f["tex"], f["attr"])]].append(corners)
        else:
            for j in range(1, len(corners) - 1):
                per_mat[index[(f["tex"], f["attr"])]].append([corners[0], corners[j], corners[j + 1]])
    blobs = []
    for fl in per_mat:
        blob, clipped = encode_list(fl)
        if clipped:
            sys.exit("internal error: vertices outside the level box")
        blobs.append(blob)

    # write: records, set block, table, lists (in the free area, rest at the end)
    d[0xC8:free_end] = b"\0" * (free_end - 0xC8)
    for i, (tex, attr) in enumerate(mats):
        _, lo_w, hi_w = enc_name(tex)
        struct.pack_into("<6I", d, 0xC8 + 24 * i, lo_w, hi_w, *attr)
    struct.pack_into("<2I", d, 0xC0, new_end, n)
    struct.pack_into("<3I", d, new_end, new_table, 0, 0)
    offsets, pos = [], lists_start
    tail = []
    for i, b in enumerate(blobs):
        if pos + len(b) <= free_end:
            d[pos:pos + len(b)] = b; offsets.append(pos); pos += len(b)
        else:
            offsets.append(None); tail.append(i)
    d += b"\0" * ((-len(d)) % 4)
    for i in tail:
        offsets[i] = len(d); d += blobs[i]
    struct.pack_into(f"<{n}I", d, new_table, *offsets)
    for v in vis:
        struct.pack_into("<I", d, v + 0x18, new_end)

    # visibility region
    if sector:
        for v in vis:
            box = list(struct.unpack_from("<4i", d, v))
            cnt, ptr = struct.unpack_from("<2I", d, v + 16)
            planes = [list(struct.unpack_from("<3i", d, ptr + 12 * k)) for k in range(cnt)]
            apothem = max(-p[2] for p in planes) / 4096
            k = sector / apothem
            struct.pack_into("<4i", d, v, *(round(b * k) for b in box))
            for j, p in enumerate(planes):
                struct.pack_into("<3i", d, ptr + 12 * j, p[0], p[1], round(p[2] * k))
        log(f"visibility region scaled {k:.3f}x (apothem {apothem:.2f} -> {sector:.2f})")

    if extra_nodes:
        add_nodes(d, extra_nodes, log)
    if extra_sounds:
        add_sounds(d, extra_sounds, log)
    if extra_enemies:
        add_enemies(d, extra_enemies, log)
    if extra_triggers:
        add_triggers(d, extra_triggers, log)

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    data = lz10_encode(bytes(d))
    open(out, "wb").write(data)
    nf = sum(len(x) for x in per_mat)
    log(f"wrote {out}: {n} materials, {nf} polygons, level box "
        + ", ".join(f"{'xyz'[a]} {trans[a] - 8 * scale[a]:.1f}..{trans[a] + 8 * scale[a]:.1f}" for a in range(3))
        + f", {len(data):,} bytes LZ10 ({len(d):,} raw)")
    return mats

def write_col(faces, out, extra=()):
    """faces with f['col'] set become solid; extra = [(type, pts)] (e.g. original polygons)."""
    polys = [(f["col"], f["pts"]) for f in faces if f.get("col") is not None] + list(extra)
    coltool.build_faces(polys, out)
