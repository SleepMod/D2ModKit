r"""campaign.py - check level sources, follow the chain of rooms, build / pack a whole campaign.

Works on the SOURCES in levels\ (level.cfg + the OBJ), so it can check rooms that were never built.
Used by d2mod.py:
    check [name ...]              check every level (or the named ones): errors that crash the game, warnings
    campaign [start] [--check]    follow exits/doors from the start level, check them, build them all in order
    pack --campaign [start]       one zip with every room of the campaign (+ campaign.txt = build order)

The start level: the one with start_here = true (or the folder name given).
Left / right: in Blender's OBJ export (Forward -Z, Up Y) the player looks along +Z at the spawn, and +X is
the player's LEFT. The plan prints every way out as the player sees it from the spawn.
"""
import os, re, sys, zipfile
import blender_level as bl

ORIGINAL_START = "p0_000"

def forbidden(path):
    """Why a file must never be in a pack (game archive, game program, built game files), or None.
    Packs carry only the author's own sources; every player builds the game files from their own copy."""
    f = os.path.basename(path).lower()
    parts = [p.lower() for p in re.split(r"[\\/]", path)]
    if f.endswith(".zar"):
        return "a game archive (.zar): never shipped, every player has their own"
    if f.endswith((".exe", ".dll")):
        return "a program file: never shipped"
    if f == "~index" or f.endswith((".scn", ".col")):
        return "a built game file: players build these themselves from their own copy"
    if "output_files" in parts:
        return "extracted game data (output_files): never shipped"
    return None

# What a pack may contain: level sources, pictures, sounds, videos, texts. `install` refuses everything else;
# `pack` leaves anything else out (with a note). Programs/scripts are refused by forbidden() above.
PACK_EXT = (".cfg", ".obj", ".mtl", ".blend", ".txt", ".md", ".png", ".jpg", ".jpeg", ".bmp", ".tga", ".gif", ".webp",
            ".wav", ".flac", ".ogg", ".mp3", ".mp4", ".avi", ".mov", ".mkv", ".webm", ".wmv", ".m4v", ".mo")
def pack_type_ok(path):
    return os.path.basename(path).lower().endswith(PACK_EXT)
NAME7 = ("door_", "hell_", "chap_")
# level.cfg sections that only work with the D2ModKit Runtime (avrt.dll, RUNTIME.txt)
RUNTIME_SECTIONS = ("keydoors", "randomdoors", "flags", "camera", "warps", "gravity", "events")

def original_sections():
    """sections that exist in the game itself (the dump of the player's rom.zar)"""
    try:
        return {f[:-4].lower() for f in os.listdir(bl.DUMP) if f.lower().endswith(".scn")}
    except OSError:
        return set()

def parse_obj_markers(path):
    """{key: [(lo, hi, raw_name), ...]} for every @object, the face count of real geometry, mtl file names"""
    marks, cur, faces, mtllibs = {}, None, 0, []
    obj_verts, counting = {}, True
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("v "):
                if cur is not None:
                    obj_verts.setdefault(cur, []).append(tuple(float(x) for x in line.split()[1:4]))
            elif line.startswith(("o ", "g ")):
                name = line[2:].strip()
                cur = name if name.startswith("@") else None
                counting = cur is None and re.split(r"[_.\s-]+", name.lower())[0] != "ref"
            elif line.startswith("f ") and counting:
                faces += 1
            elif line.startswith("mtllib"):
                mtllibs.append(line.split(None, 1)[1].strip())
    for raw, ps in obj_verts.items():
        key = raw[1:].split(".")[0].split("_mesh")[0].lower()
        lo = tuple(min(p[i] for p in ps) for i in range(3)); hi = tuple(max(p[i] for p in ps) for i in range(3))
        marks.setdefault(key, []).append((lo, hi, raw))
    return marks, faces, mtllibs

class Level:
    def __init__(self, folder):
        self.folder = folder
        self.dir = os.path.join(bl.BL, folder)
        self.cfgp = os.path.join(self.dir, "level.cfg")
        self.c = bl.read_cfg(self.cfgp)
        L = self.c["level"] if self.c.has_section("level") else {}
        self.section = (L.get("section", "") or "").strip().lower()
        self.obj = os.path.join(self.dir, (L.get("obj", "level.obj") or "level.obj").strip())
        self.exit_to = (L.get("exit_to", "t0_000") or "t0_000").strip().lower()
        self.start_here = str(L.get("start_here", "false")).strip().lower() in ("1", "true", "yes", "on")
        self.install = str(L.get("install", "true")).strip().lower() in ("1", "true", "yes", "on")
        self.rotate = float(L.get("rotate", 0) or 0)
        self.marks, self.faces, self.mtllibs = ({}, 0, [])
        if os.path.exists(self.obj):
            self.marks, self.faces, self.mtllibs = parse_obj_markers(self.obj)

    def cfg_get(self, key):
        L = self.c["level"] if self.c.has_section("level") else {}
        return (L.get(key, "") or "").split(";")[0].strip()

    def sec(self, name):
        return {k.strip().lower(): v.strip() for k, v in self.c[name].items()} if self.c.has_section(name) else {}

    def pos(self, key):
        m = self.marks.get(key)
        if not m:
            return None
        lo, hi, _ = m[0]
        return ((lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2)

    def ways_out(self):
        """[(kind, name, target_section, entry, marker_key)] - every way into another level"""
        out = []
        if "exit" in self.marks:
            out.append(("exit", "exit", self.exit_to, "start", "exit"))
        for kind, sect, pre in (("door", "doors", "door_"), ("hell", "hell", "hell_"), ("chapter", "chapters", "chap_")):
            for name, spec in self.sec(sect).items():
                w = spec.split()
                if kind == "chapter":
                    w = w[1:]                     # movie first
                if not w:
                    out.append((kind, name, "", "", pre + name)); continue
                tgt = w[0].lower()
                tgt = self.section if tgt == "self" else tgt
                out.append((kind, name, tgt, w[1].lower() if len(w) > 1 else ("" if kind == "hell" else "start"), pre + name))
        # runtime doors (need the D2ModKit Runtime): [keydoors] <key> <section> [entry] ..., [randomdoors] a | b | ...
        for name, spec in self.sec("keydoors").items():
            w = spec.split()
            if len(w) < 2:
                out.append(("keydoor", name, "", "", "kdoor_" + name)); continue
            tgt = self.section if w[1].lower() == "self" else w[1].lower()
            ent = w[2].lower() if len(w) > 2 and not w[2].isdigit() and w[2].lower() not in ("consume", "lock") else "start"
            out.append(("keydoor", name, tgt, ent, "kdoor_" + name))
        for name, spec in self.sec("randomdoors").items():
            for o in spec.split("|"):
                w = o.split()
                if w:
                    tgt = self.section if w[0].lower() == "self" else w[0].lower()
                    out.append(("randomdoor", name, tgt, w[1].lower() if len(w) > 1 else "start", "rdoor_" + name))
        # [events] ... | load <section> [entry] | ...
        for name, spec in self.sec("events").items():
            body = spec.split(":", 1)[1] if ":" in spec and not spec.split(":", 1)[0].strip().lower().startswith(
                ("message", "log", "load")) else spec
            for part in body.split("|"):
                w = part.split()
                if part.strip().lower().startswith("leave:"):
                    w = w[1:]
                if len(w) >= 2 and w[0].lower() == "load":
                    tgt = self.section if w[1].lower() == "self" else w[1].lower()
                    out.append(("event", name, tgt, (w[2] if len(w) > 2 else "start").lower(), "ev_" + name))
        return out

    def side(self, key):
        """where a marker is, seen from the spawn looking along +Z (+X = left)"""
        p = self.pos(key)
        if p is None:
            return ""
        s = self.pos("spawn") or (0.0, 0.0, 0.0)
        if self.rotate:
            return "(level rotated: side not computed)"
        dx, dz = p[0] - s[0], p[2] - s[2]
        lr = "left" if dx > 1.0 else "right" if dx < -1.0 else "straight"
        if lr == "straight":
            lr = "straight ahead" if dz >= 0 else "straight behind"
        elif dz < -1.0:
            lr += ", behind the spawn"
        return f"{lr.upper()}  (x {dx:+.0f}, z {dz:+.0f} from the spawn)"

def all_levels():
    out = {}
    if os.path.isdir(bl.BL):
        for f in sorted(os.listdir(bl.BL)):
            if os.path.isfile(os.path.join(bl.BL, f, "level.cfg")):
                try:
                    out[f] = Level(f)
                except Exception as e:
                    print(f"ERROR   levels\\{f}: level.cfg can't be read ({e})")
    return out

# ------------------------------------------------------------------ checks
def check(levels, only=None, quiet=False):
    """returns (errors, warnings) lists of strings; prints them unless quiet"""
    errs, warns = [], []
    orig = original_sections()
    by_sec = {}
    for lv in levels.values():
        by_sec.setdefault(lv.section, []).append(lv)
    todo = [levels[n] for n in (only or levels)]
    def E(lv, m): errs.append(f"ERROR   {lv.folder}: {m}")
    def W(lv, m): warns.append(f"warning {lv.folder}: {m}")

    # text numbers across ALL levels (a number used twice = one text overwrites the other)
    notes, locks = {}, {}
    for lv in levels.values():
        for k in lv.marks:
            m = re.fullmatch(r"note_?(\d{1,3})", k)
            if m: notes.setdefault(int(m.group(1)), set()).add(lv.folder)
            m = re.fullmatch(r"locked_(\d{1,3})", k)
            if m: locks.setdefault(int(m.group(1)), set()).add(lv.folder)
    starts = [lv.folder for lv in levels.values() if lv.start_here]

    for lv in todo:
        if not re.fullmatch(r"[a-z]\d_\d{3}", lv.section):
            E(lv, f"section {lv.section!r} must look like t3_000"); continue
        if lv.section in orig:
            E(lv, f"section {lv.section} is one of the game's own levels: pick an unused name (t3_000 ...)")
        if len(by_sec[lv.section]) > 1:
            E(lv, f"section {lv.section} is also used by " + ", ".join(o.folder for o in by_sec[lv.section] if o is not lv))
        if not os.path.exists(lv.obj):
            E(lv, f"{os.path.basename(lv.obj)} not found (export the OBJ from Blender)"); continue
        if not lv.install:
            W(lv, "install = false: building it does not put it into the game")
        if lv.faces > 1500:
            W(lv, f"{lv.faces} faces: the DS budget is ~2,048 per frame incl. enemies")
        if lv.start_here and len(starts) > 1:
            W(lv, "start_here = true in several levels (" + ", ".join(starts) + "): the last one built wins")
        # duplicate markers (Blender copies: @note_968.001)
        for k, lst in lv.marks.items():
            if len(lst) > 1 and not k.startswith(("ladder", "lift")):
                W(lv, f"{len(lst)} markers named @{k} ({', '.join(x[2] for x in lst)}): only one is used")
            if k.startswith(NAME7) and not k.endswith("_from") and len(k.split("_", 1)[1]) > 7:
                E(lv, f"@{k}: the name after {k.split('_')[0]}_ is longer than 7 characters")
        # texts
        for k in lv.marks:
            m = re.fullmatch(r"note_?(\d{1,3})", k)
            if m:
                n = int(m.group(1))
                if not os.path.exists(os.path.join(lv.dir, f"note_{n}.txt")):
                    W(lv, f"@{k}: note_{n}.txt missing (the build writes a placeholder)")
                if len(notes[n]) > 1:
                    E(lv, f"note number {n} is also used by " + ", ".join(sorted(notes[n] - {lv.folder})) + " (one text overwrites the other)")
            m = re.fullmatch(r"locked_(\d{1,3})", k)
            if m and len(locks[int(m.group(1))]) > 1:
                E(lv, f"locked number {m.group(1)} is also used by " + ", ".join(sorted(locks[int(m.group(1))] - {lv.folder})))
        # level.cfg sections <-> markers
        for name, spec in lv.sec("items").items():
            kind = spec.split(",")[0].strip().lower()
            if kind not in bl.ITEMS and "," not in spec:
                E(lv, f"[items] {name}: unknown kind {kind!r}")
            if name not in lv.marks:
                E(lv, f"[items] {name}: no @{name} marker in the OBJ")
            if kind == "postcard" and not os.path.exists(os.path.join(lv.dir, f"{name}.txt")):
                W(lv, f"[items] {name}: {name}.txt missing (placeholder text)")
        for name, spec in lv.sec("props").items():
            if name not in lv.marks:
                E(lv, f"[props] {name}: no @{name} marker in the OBJ")
        for name, spec in lv.sec("enemies").items():
            kind = spec.split(",")[0].strip().lower()
            if kind not in bl.ENEMIES and not kind.isdigit():
                E(lv, f"[enemies] {name}: unknown monster {kind!r}")
            by_event = any(re.search(rf"(?:^|[|:])\s*enemy\s+{re.escape(name)}\b", v, re.I) for v in lv.sec("events").values())
            if by_event and f"enemy_{name}" not in lv.marks:
                if f"enemy_{name}_at" not in lv.marks:
                    E(lv, f"[enemies] {name}: spawned by [events]: needs a marker @enemy_{name}_at (where it appears)")
            elif f"enemy_{name}" not in lv.marks:
                E(lv, f"[enemies] {name}: no @enemy_{name} marker (the pad)")
        for k in lv.marks:
            if k.startswith("enemy_") and not k.endswith("_at") and k[6:] not in lv.sec("enemies"):
                W(lv, f"@{k} has no [enemies] {k[6:]} = ... entry")
        for name, spec in lv.sec("sounds").items():
            if ":" not in spec:
                E(lv, f"[sounds] {name}: expected LEVEL:record, got {spec!r}")
        movies = lv.sec("movies")
        for name, spec in lv.sec("chapters").items():
            mv = spec.split()[0].lower() if spec.split() else ""
            if mv and mv not in movies and not os.path.exists(os.path.join(bl.DUMP, "MOVIES", mv.upper() + ".AVI.IVF")):
                E(lv, f"[chapters] {name}: movie {mv!r} is not in [movies] and not a game movie")
        for kind, sect, pre in (("door", "doors", "door_"), ("hell", "hell", "hell_"), ("chapter", "chapters", "chap_")):
            for name in lv.sec(sect):
                if len(name) > 7:
                    E(lv, f"[{sect}] {name}: name longer than 7 characters (the game cuts it)")
                if pre + name not in lv.marks:
                    E(lv, f"[{sect}] {name}: no @{pre}{name} marker in the OBJ")
            for k in lv.marks:
                if k.startswith(pre) and k[len(pre):] not in lv.sec(sect) and not k.endswith("_from"):
                    W(lv, f"@{k} has no [{sect}] {k[len(pre):]} = ... entry")
        rt = [f"[{x}]" for x in RUNTIME_SECTIONS if lv.sec(x)] + (["[level] gravity"] if lv.cfg_get("gravity") else [])
        if rt:
            W(lv, "uses runtime features (" + ", ".join(rt) + "): they work only with the D2ModKit Runtime"
                  " (python d2mod.py runtime install; players of your pack need it too)")
        for sect, pre in (("keydoors", "kdoor_"), ("randomdoors", "rdoor_")):
            for name in lv.sec(sect):
                if len(name) > 6:
                    E(lv, f"[{sect}] {name}: name longer than 6 characters")
                if pre + name not in lv.marks:
                    E(lv, f"[{sect}] {name}: no @{pre}{name} marker in the OBJ")
        for k in lv.marks:
            if k.startswith("ev_") and not k.endswith("_from") and k[3:] not in lv.sec("events"):
                W(lv, f"@{k} has no [events] {k[3:]} = ... entry")
        for name in lv.sec("events"):
            if len(name) > 9 and "ev_" + name in lv.marks:
                E(lv, f"[events] {name}: name longer than 9 characters (the zone marker @ev_{name} is too long)")
        for sect, pre in (("flags", "flag_"), ("camera", "cam_"), ("warps", "warp_"), ("gravity", "grav_")):
            for name in lv.sec(sect):
                if pre + name not in lv.marks:
                    E(lv, f"[{sect}] {name}: no @{pre}{name} marker in the OBJ")
                if sect == "warps" and pre + name + "_to" not in lv.marks:
                    E(lv, f"[warps] {name}: no @warp_{name}_to target marker in the OBJ")
        if "exit_from" in lv.marks and "exit" not in lv.marks:
            E(lv, "@exit_from without @exit: the level has no exit (did @exit get deleted in Blender?)")
        # where every way out leads
        ways = lv.ways_out()
        if not ways:
            W(lv, "no way out (no @exit, [doors], [hell] or [chapters]): fine for an ending, else the player is stuck")
        for kind, name, tgt, entry, mk in ways:
            if not tgt:
                E(lv, f"{kind} {name}: no target section"); continue
            if not re.fullmatch(r"[a-z]\d_\d{3}", tgt):
                E(lv, f"{kind} {name}: target {tgt!r} is not a section name"); continue
            dest = by_sec.get(tgt)
            if dest:
                d = dest[0]
                if entry and entry != "start":
                    if entry.startswith(("door_", "chap_", "hell_", "note_", "locked")) and entry not in d.marks:
                        E(lv, f"{kind} {name} -> {tgt} {entry}: {d.folder} has no @{entry} marker (entry point)")
                if not os.path.exists(os.path.join(bl.GAME, tgt.upper() + ".SCN")) and tgt != lv.section:
                    W(lv, f"{kind} {name} -> {tgt} ({d.folder}) is not installed yet: build it too, or the game crashes there")
            elif tgt not in orig:
                E(lv, f"{kind} {name} -> {tgt}: no level has that section (crash when the player takes it)")
    if not quiet:
        for m in errs + warns:
            print(m)
        print(f"{len(errs)} error(s), {len(warns)} warning(s) in {len(todo)} level(s)")
    return errs, warns

# ------------------------------------------------------------------ the campaign
def find_start(levels, start=None):
    if start:
        if start in levels:
            return levels[start]
        for lv in levels.values():
            if lv.section == start.lower():
                return lv
        sys.exit(f"no level folder or section {start!r}")
    s = [lv for lv in levels.values() if lv.start_here]
    if len(s) != 1:
        sys.exit("give the start level: python d2mod.py campaign <folder>  ("
                 + (f"start_here = true in {', '.join(x.folder for x in s)}" if s else "no level has start_here = true") + ")")
    return s[0]

def plan(levels, start):
    """breadth-first through exits/doors/hell/chapters; returns ordered folders, prints the map"""
    by_sec = {lv.section: lv for lv in levels.values()}
    order, queue, seen = [], [start], {start.section}
    print(f"Campaign from {start.folder} ({start.section.upper()}):")
    while queue:
        lv = queue.pop(0); order.append(lv.folder)
        print(f"  {lv.section.upper()}  {lv.folder}")
        for kind, name, tgt, entry, mk in lv.ways_out():
            dest = by_sec.get(tgt)
            where = lv.side(mk)
            label = "itself" if tgt == lv.section else (dest.folder if dest else ("the game's own level" if tgt else "?"))
            print(f"        {kind:7} {name:8} -> {tgt or '?'} {entry if entry not in ('', 'start') else ''}".rstrip()
                  + f"  [{label}]" + (f"   {where}" if where else ""))
            if dest and tgt not in seen:
                seen.add(tgt); queue.append(dest)
    rest = [f for f in levels if f not in order]
    if rest:
        print("  not reached from the start (not built): " + ", ".join(rest))
    return order

def campaign(start=None, check_only=False, force=False):
    levels = all_levels()
    st = find_start(levels, start)
    order = plan(levels, st)
    print()
    errs, warns = check(levels, only=order, quiet=True)
    warns = [w for w in warns if "is not installed yet" not in w]        # building them all fixes that
    for m in errs + warns:
        print(m)
    print(f"{len(errs)} error(s), {len(warns)} warning(s)")
    if check_only:
        return
    if errs and not force:
        sys.exit("\nFix the errors first (or add --force to build anyway).")
    others = [lv.folder for lv in levels.values() if lv.start_here and lv.folder != st.folder and lv.folder in order]
    if others:
        print(f"note: start_here = true also in {', '.join(others)}: building {st.folder} last so New Game starts there")
        order = [f for f in order if f != st.folder] + [st.folder]
    print()
    done = []
    for f in order:
        print(f"===== {f} ({len(done) + 1}/{len(order)})")
        try:
            bl.build(f)
        except SystemExit as e:
            print(f"\nBUILD FAILED in {f}: {e}")
            print("built so far: " + (", ".join(done) or "none"))
            sys.exit(1)
        done.append(f)
    print(f"\nCampaign built: {len(done)} levels. Restart the game. "
          + (f"New Game starts in {st.folder}." if st.start_here else
             f"New Game does NOT start in {st.folder} (start_here = false): reach it from where it is linked."))

def pack_campaign(start=None, packs_dir=None, skip=("preview", "__pycache__")):
    levels = all_levels()
    st = find_start(levels, start)
    order = plan(levels, st)
    errs, _ = check(levels, only=order, quiet=True)
    if errs:
        for m in errs:
            print(m)
        sys.exit("fix the errors before packing")
    bad = []
    for name in order:
        for r, ds, fs in os.walk(os.path.join(bl.BL, name)):
            ds[:] = [d for d in ds if d not in skip]
            bad += [(os.path.join(r, f), forbidden(os.path.join(r, f))) for f in fs if forbidden(os.path.join(r, f))]
    if bad:
        for p, why in bad:
            print(f"ERROR   {os.path.relpath(p, bl.BL)}: {why}")
        sys.exit("Not packed: remove these files from the level folders first.")
    game_tex = {f.lower() for f in os.listdir(os.path.join(bl.DUMP, "tex"))} if os.path.isdir(os.path.join(bl.DUMP, "tex")) else set()
    os.makedirs(packs_dir, exist_ok=True)
    out = os.path.join(packs_dir, f"{st.folder}_campaign.d2mod.zip")
    n, left, other = 0, [], []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("campaign.txt", "".join(f + "\n" for f in order))
        for name in order:
            src = os.path.join(bl.BL, name)
            for root, dirs, files in os.walk(src):
                dirs[:] = [d for d in dirs if d not in skip]
                for f in files:
                    if f.endswith((".blend1", ".pyc")):
                        continue
                    if f.lower() in game_tex:
                        left.append(f); continue
                    if not pack_type_ok(f):
                        other.append(f); continue
                    p = os.path.join(root, f)
                    z.write(p, os.path.join(name, os.path.relpath(p, src))); n += 1
    print(f"\n{out}: {len(order)} levels, {n} files")
    if left:
        print("left out (copies of game textures, every player has them):", ", ".join(sorted(set(left))))
    if other:
        print("left out (not a level file type: packs carry only level sources, pictures, sounds, videos, texts):",
              ", ".join(sorted(set(other))))
    print("Players install it with:  python d2mod.py install " + os.path.basename(out))
    return out
