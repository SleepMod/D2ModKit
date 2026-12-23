r"""blender_level.py - make Dementium II levels in Blender.

    python d2mod.py new   <name> [--section t6_000]   start folder levels\<name>\ (settings + starter OBJ)
    python d2mod.py parts <level> [--set N]           export a game level as Blender objects -> levels\parts\
    python d2mod.py build <name or path\level.cfg>    OBJ + level.cfg -> SCN, COL, INI, installed

Blender rules (OBJ export: Forward -Z, Up Y, Selection only off, UVs + Materials on, Triangulate off):
  * 1 Blender unit = 1 game unit (player eyes 1.7 above the feet, A0 door 3.7 high).
  * The player appears at the Blender ORIGIN. Model the floor there at height 0
    (the game drops you 0.46 onto it). Or place a marker object "@spawn" on the floor.
  * Texture = the image of the material (Image Texture node -> Base Color), or the material
    name if it has no image. Game textures live in output_files\tex (and mods\tex for D1/own ones).
    Your own PNG is installed automatically (name = file name, max 8 characters a-z 0-9 _).
  * Material name flags:  _2s  draw both sides    _a16  transparency 0..31 (31 = opaque)
  * Object name flags:
        (nothing)      visible + solid (faces pointing up = floor, else wall)
        x_nocol        visible, not solid (grass, chains, decals); 'nocol' as a separate word
        col_x          solid, invisible (cheap collision, invisible walls); first word 'col'
        @exit          exit portal position (both A0 portal nodes + the glow + the interaction box)
        @exit_from     optional: a spot the player walks up to the exit from (the prompt only shows
                       while looking at the exit from that side; default: from the spawn)
        @noexit @sigil @glow @pk_shank @h20_pk01..03   the template's nodes one by one
                       (@pk_shank: put the shank somewhere else than the spawn)
        @note_901      readable note: text from note_901.txt in the level folder (created if missing;
                       *word* = highlighted), shown as EN\EXAMINE.901; numbers 900-999 are free.
                       Put it where the player stands to read; @note_901_from = side it is read from
        @locked        locked door (never opens, "It's locked."): marker on the floor in front of your
                       door model, player side. @locked_N: argument N; locked_N.txt -> message OPEN.N (test)
        @<name>        pickup listed in level.cfg [items] as  <name> = <kind>  (kinds: ITEMS below:
                       weapons revolver shotgun rifle flamethrower nailgun buzzsaw sledgehammer relic
                       flashlight shank dynamite; pills healthpack antidote adrenaline revolver_ammo rifle_ammo
                       nails shells aerosol dynamite_ammo). <name> max 12 characters; an optional  , yaw  turns the model
        @save          save point spot (on the floor in front of your mirror model); @save_from
                       optional, the side it is used from (default: from the spawn)
        @spawn         where the player appears (instead of the origin)
        ref_x          ignored (reference objects); first word 'ref'
  * Collision is ONE-SIDED: it blocks from the side the face normal points to. Keep normals
    pointing at the player (Blender: Overlays > Face Orientation, blue = front).
"""
import configparser, math, os, re, shutil, struct, subprocess, sys
from collections import Counter

TOOLS = os.path.dirname(os.path.abspath(__file__))          # tools\
ROOT = os.path.dirname(TOOLS)                                # project root = game folder
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.join(TOOLS, "analysis"))
# kit.cfg (D2ModKit): [paths] game = the game folder to install into, blender = blender.exe (optional).
# Without it (dev space) the project root itself is the game folder.
KIT = {}
if os.path.exists(os.path.join(ROOT, "kit.cfg")):
    _k = configparser.ConfigParser(); _k.read(os.path.join(ROOT, "kit.cfg"), encoding="utf-8-sig")
    KIT = dict(_k["paths"]) if _k.has_section("paths") else {}
GAME = KIT.get("game") or ROOT
if KIT.get("blender"):                           # a kit.cfg from someone else must not make the kit run a program of its own
    _b = os.path.abspath(KIT["blender"])
    if os.path.basename(_b).lower() != "blender.exe" or _b.lower().startswith(os.path.abspath(ROOT).lower() + os.sep):
        print(f"kit.cfg: blender = {KIT['blender']} is not a blender.exe outside the kit - ignored (run setup again)")
        KIT["blender"] = ""
DUMP = os.path.join(ROOT, "output_files")
MODS = os.path.join(ROOT, "mods")
BL = os.path.join(ROOT, "levels")
MAN_DIR = os.path.join(ROOT, "_installed")
EV_DIR = os.path.join(ROOT, "_events")        # compiled [events] per section (copied to <game>\D2Events, runtime)
EV_GAME = "D2Events"                          # folder in the game folder (not a game file: never in ~INDEX)    # per-level lists of installed files (outside mods\: not in ~INDEX)
TEMPLATE = os.path.join(DUMP, "A0_000.SCN")
VILLAGE_ENV = os.path.join(DUMP, "V0_000.SCN")

SPAWN = (0.0, -1.0, -10.0)       # where Blender's origin lands: floor y -1 under the computed spawn (notes 3.3i)
FRONT = (0x001F808F, 0x21084A52, 0, 0x2108)   # A0 material words: front faces, lit, opaque
FLOOR, WALL = 4, 6
NODES = ("noexit", "sigil", "glow", "pk_shank", "h20_pk01", "h20_pk02", "h20_pk03")
HIDE_Y = -60.0                   # unplaced nodes go far below the level
LANGS = ("EN", "DE", "FR", "IT", "SP")

# [items] catalogue (notes 3.3m): kind -> (model, id). id < 100 = weapon (the id is the weapon, "take" prompt);
# otherwise the start of the item's id range (hundreds = item type, confirmed 2026-12-13): a free id is chosen
# that no original level and no other installed level uses (the id is the per-pickup "picked up" flag).
# [enemies] catalogue (notes 3.3n): name -> enemy type (all confirmed in game 2026-12-13, user's names).
# Types 9 and 10: one is the two-handed knife spider, the other unnamed -> use the numbers.
ENEMIES = {
    "worm": 0, "chestmaw": 1, "security_guard": 2, "screamer": 3, "crying_flyer": 4, "boss_first": 5,
    "buzzsaw_flyer": 7, "floor_bugs": 8, "lost_soul": 11, "wendigo": 12, "green_shooter": 13,
    "fire_only": 14, "screamer2": 15, "boss_mine": 17, "chained_globe": 18, "armored_guard": 19,
    "armored_guard2": 20, "spiky_fatman": 21, "boss_final": 22,
}

ITEMS = {
    "shank": ("A0_000:pk_shank", 0), "revolver": ("A0_001:pk_hdgun", 1), "sledgehammer": ("A0_002:pk_sledge", 2),
    "shotgun": ("A0_003:pk_sg", 3), "rifle": ("A0_005:pk_mg", 4), "flamethrower": ("A0_006:pk_flame", 5),
    "relic": ("A0_007:relic_pk", 7), "nailgun": ("A0_008:pk_ngun", 8), "buzzsaw": ("A0_009:saw_pk", 9),
    "flashlight": ("A0_004:flash_pk", 10), "dynamite": ("TNT_STICK.MSH", 6),
    "pills": ("A0_000:h20_pk01", 100), "healthpack": ("I0_02A:pk_hpack01", 200),
    "antidote": ("PK_ANTDOTE.MSH", 300), "adrenaline": ("PK_STAMINA.MSH", 400),
    "revolver_ammo": ("A0_001:pk_amrev01", 500), "rifle_ammo": ("A0_005:am_mg_pk01", 700),
    "nails": ("A0_008:am_ng_pk01", 900), "shells": ("A0_003:am_sg_pk01", 1100),
    "postcard": ("P0_000:pk_postcard1", 54),   # readable, text from <name>.txt (EXAMINE.<id>), ids 54..72
    "aerosol": ("N0_02B:pk_fume", 1300), "dynamite_ammo": ("TNT_STICK.MSH", 1500),   # 1700+: "inventory full"
}
# Key items (2026-12-23): the game's own ids (debug menu item table 0x1403E6AD0), so the inventory shows the
# game's name + icon and EXAMINE.<id> text ("It's a Keycard."); a <name>.txt next to level.cfg overrides it.
# Picking one up sets save-flag bit <id> (flags+0x40D8, kept in the save) = what [keydoors] checks.
KEY_ITEMS = {
    "keycard": ("P1_007:pk_kcard", 73), "inn_key": ("I0_02A:keyh_pk", 77), "skeleton_key": ("I0_01A:keys_pk", 79),
    "shovel": ("I0_04A:pk_shovel", 80), "bones": ("P0_026:pk_bones", 83), "fumigator": ("N0_02B:pk_fume", 84),
    "red_book": ("N0_02C:pk_book", 85), "boat_key": ("N0_03B:pk_bkey", 87), "battery": ("N0_04B:pk_battery", 88),
    "chaplain_key": ("P0_036:pk_chkey", 89),
}
ITEMS.update(KEY_ITEMS)
KEY_IDS = {i for _, i in KEY_ITEMS.values()}
# [props]: shown-only game models (no pickup); any LEVEL:node or X.MSH works too
PROPS = {"doll": "I1_04B:doll", "sigil": "A0_000:sigil"}

def used_item_ids(skip_section):
    """Pickup ids used by the original levels and by every other installed custom level."""
    import levelbuild as lb
    ids = set()
    files = [os.path.join(DUMP, f) for f in os.listdir(DUMP) if f.upper().endswith(".SCN")]
    files += [os.path.join(MODS, f) for f in os.listdir(MODS)
              if f.upper().endswith(".SCN") and f.upper() != skip_section.upper() + ".SCN"]
    for p in files:
        try:
            d = lb._load(p)
            n, o = struct.unpack_from("<2I", d, 0)
            ids.update(struct.unpack_from("<I", d, o + 48 * i + 12)[0] for i in range(n))
        except Exception:
            pass
    return ids

def note_bytes(text):
    """Note text -> EXAMINE.nnn bytes: ASCII, CRLF line breaks, *word* -> \\x02word\\x01 (highlight)."""
    for a, b in {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                 "…": "...", "﻿": ""}.items():
        text = text.replace(a, b)
    text = re.sub(r"\*([^*\n]+)\*", "\x02\\1\x01", text)
    text = "\r\n".join(text.replace("\r\n", "\n").split("\n")).rstrip("\r\n") + "\r\n"
    b = text.encode("latin-1", "replace")
    if len(b) > 600:
        log(f"  warning: note text is {len(b)} bytes; the longest original is 543")
    return b
ALPHABET = set("abcdefghijklmnopqrstuvwxyz0123456789_")

def log(*a):
    print(*a)

# ------------------------------------------------------------------ textures
def find_png(stem):
    for root in (MODS, DUMP):
        for rel in (f"tex/{stem}.png", f"tex/{stem.upper()}.PNG", f"tex/en/{stem}.png"):
            p = os.path.join(root, rel)
            if os.path.exists(p):
                return p
    return None

_sizes = {}
def tex_size(stem):
    if stem not in _sizes:
        from PIL import Image
        p = find_png(stem)
        _sizes[stem] = Image.open(p).size if p else (64, 64)
    return _sizes[stem]

def settings_lines():
    src = os.path.join(MODS, "tex", "SETTINGS.TSV")
    if not os.path.exists(src):
        src = os.path.join(DUMP, "tex", "SETTINGS.TSV")
    raw = open(src, "rb").read().decode("latin-1")
    nl = "\r\n" if "\r\n" in raw else "\n"
    return [l for l in raw.split(nl) if l], nl

def install_png(path, want_stem):
    """Own image -> mods\\tex\\<STEM>.PNG at a DS size (powers of two, max 256) + SETTINGS.TSV row."""
    from PIL import Image
    stem = re.sub(r"[^a-z0-9_]", "", want_stem.lower())[:8] or "own"
    im = Image.open(path).convert("RGBA")
    p2 = lambda n: max(8, min(256, 2 ** round(math.log2(max(1, n)))))
    size = (p2(im.width), p2(im.height))
    if size != im.size:
        log(f"  {os.path.basename(path)}: resized {im.size} -> {size}")
        im = im.resize(size, Image.LANCZOS)
    os.makedirs(os.path.join(MODS, "tex"), exist_ok=True)
    im.save(os.path.join(MODS, "tex", stem.upper() + ".PNG"))
    clear = int(im.getchannel("A").getextrema()[0] < 128)
    lines, nl = settings_lines()
    lines = [l for l in lines if l.split("\t")[0] != stem] + [f"{stem}\t4\t3\t0\t{clear}\t0"]
    lines.sort(key=lambda l: l.split("\t")[0])
    with open(os.path.join(MODS, "tex", "SETTINGS.TSV"), "wb") as f:
        f.write((nl.join(lines) + nl).encode("latin-1"))
    _sizes[stem] = size
    log(f"  own texture {stem} installed ({size[0]}x{size[1]}{', transparent' if clear else ''})")
    return stem

# ------------------------------------------------------------------ OBJ / MTL
def parse_mtl(path):
    mats, cur = {}, None
    if not os.path.exists(path):
        return mats
    for line in open(path, encoding="utf-8", errors="replace"):
        s = line.strip()
        if s.startswith("newmtl "):
            cur = s[7:].strip(); mats[cur] = None
        elif s.startswith("map_Kd ") and cur is not None:
            t = s[7:].strip()
            while t.startswith("-"):              # drop options like -s 1 1 1
                parts = t.split(None, 2); t = parts[2] if len(parts) > 2 else ""
            if t and not os.path.isabs(t):
                t = os.path.join(os.path.dirname(path), t)
            if t and not os.path.exists(t):        # exported elsewhere (e.g. E:\...): look next to the MTL
                want = os.path.basename(t.replace("\\", "/")).lower()
                for f in os.listdir(os.path.dirname(path) or "."):
                    if f.lower() == want:
                        t = os.path.join(os.path.dirname(path), f); break
            mats[cur] = t
    return mats

def parse_obj(path):
    v, vt, objects, mtl = [], [], [], {}
    obj, mat = {"name": "default", "faces": []}, None
    objects.append(obj)
    for line in open(path, encoding="utf-8", errors="replace"):
        p = line.split()
        if not p:
            continue
        k = p[0]
        if k == "v":
            v.append(tuple(map(float, p[1:4])))
        elif k == "vt":
            vt.append(tuple(map(float, p[1:3])))
        elif k in ("o", "g") and len(p) > 1:
            name = line.strip()[2:].strip()
            if k == "g" and obj["faces"] == [] and obj["name"] != "default":
                continue                          # Blender writes o + g; keep the object name
            obj = {"name": name, "faces": []}; objects.append(obj)
        elif k == "usemtl":
            mat = line.strip()[7:].strip()
        elif k == "mtllib":
            mtl.update(parse_mtl(os.path.join(os.path.dirname(path), line.strip()[7:].strip())))
        elif k == "f":
            pts, uvs = [], []
            for c in p[1:]:
                idx = c.split("/")
                i = int(idx[0]); pts.append(v[i - 1 if i > 0 else i])
                if len(idx) > 1 and idx[1]:
                    j = int(idx[1]); uvs.append(vt[j - 1 if j > 0 else j])
            obj["faces"].append({"pts": pts, "uv": uvs if len(uvs) == len(pts) else None, "mat": mat})
    return [o for o in objects if o["faces"]], mtl

# ------------------------------------------------------------------ geometry
def nrm(pts):
    n = [0.0, 0.0, 0.0]
    for i in range(len(pts)):           # Newell normal (robust for quads/ngons)
        a, b = pts[i], pts[(i + 1) % len(pts)]
        n[0] += (a[1] - b[1]) * (a[2] + b[2]); n[1] += (a[2] - b[2]) * (a[0] + b[0]); n[2] += (a[0] - b[0]) * (a[1] + b[1])
    l = math.sqrt(sum(c * c for c in n)) or 1.0
    return [c / l for c in n]

def material(mat_name, mtl, own_cache):
    """-> (stem, attr, two_sided)"""
    name = re.sub(r"\.\d{3}$", "", mat_name or "snow01")
    flags = name.lower()
    two = "_2s" in flags
    m = re.search(r"_a(\d{1,2})", flags)
    alpha = min(31, int(m.group(1))) if m else 31
    img = mtl.get(mat_name)
    stem = None
    if img:
        base = os.path.splitext(os.path.basename(img))[0].lower()
        if find_png(base):
            stem = base
        elif os.path.exists(img):
            if img not in own_cache:
                own_cache[img] = install_png(img, base)
            stem = own_cache[img]
        else:
            log(f"  material {mat_name}: image {img} not found")
    if stem is None:
        base = re.sub(r"(_2s|_a\d{1,2})", "", flags)
        if find_png(base):
            stem = base
        else:
            log(f"  material {mat_name!r}: no game texture of that name -> snow01"); stem = "snow01"
    if len(stem) > 8 or set(stem) - ALPHABET:
        sys.exit(f"texture name {stem!r}: max 8 characters a-z 0-9 _ (rename the image file)")
    a0 = FRONT[0] | (0x40 if two else 0)
    a0 = (a0 & ~(0x1F << 16)) | (alpha << 16)
    return stem, (a0,) + FRONT[1:], two

def texels(stem, f, pts):
    w, h = tex_size(stem)
    if f["uv"]:
        st = [(u * w, (1 - v) * h) for u, v in f["uv"]]
    else:                                 # no UVs: project along the face's main axis, 32 texels/unit
        n = nrm(pts); ax = max(range(3), key=lambda i: abs(n[i]))
        a, b = [(1, 2), (0, 2), (0, 1)][ax]
        st = [(p[a] * 32, -p[b] * 32 if ax != 1 else p[b] * 32) for p in pts]
    # move whole texture repeats towards 0 (stored texels must stay within +-2048)
    du = math.floor(min(s for s, _ in st) / w) * w
    dv = math.floor(min(t for _, t in st) / h) * h
    st = [(s - du, t - dv) for s, t in st]
    if max(max(abs(s), abs(t)) for s, t in st) >= 2047:
        log(f"  warning: {stem} face repeats its texture too often (UVs span > 2048 texels), it will wrap wrong")
    return st

# ------------------------------------------------------------------ build
def cfg_path(arg):
    if os.path.isfile(arg):
        return os.path.abspath(arg)
    p = os.path.join(BL, arg, "level.cfg")
    if os.path.isfile(p):
        return p
    sys.exit(f"no level.cfg for {arg!r} (looked for {p})")

def read_cfg(path):
    c = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
    c.optionxform = str
    c.read(path, encoding="utf-8-sig")       # Notepad may add a BOM
    return c

def build(arg):
    import levelbuild as lb, scnkit, envtool
    cfgp = cfg_path(arg); here = os.path.dirname(cfgp)
    os.makedirs(MODS, exist_ok=True)
    try:
        c = read_cfg(cfgp)
    except configparser.Error as e:
        sys.exit(f"{cfgp}: can't be read ({e})")
    if not c.has_section("level"):
        sys.exit(f"{cfgp}: no [level] section")
    L = c["level"]
    section = (L.get("section") or "").strip().lower()
    if not re.fullmatch(r"[a-z]\d_\d{3}", section):
        sys.exit("section must look like t3_000 (letter, digit, _, three digits)")
    obj = os.path.join(here, L.get("obj", "level.obj"))
    exit_to = L.get("exit_to", "t0_000").strip().lower()
    for k_ in ("exit_to", "link_from", "lock_to"):          # these become file names / level strings: names only
        v_ = (L.get(k_, "") or "").split(";")[0].strip().lower()
        if v_ and not re.fullmatch(r"[a-z]\d_\d{3}", v_):
            sys.exit(f"[level] {k_} = {v_}: must be a section name like t3_000")
    log(f"== {section} from {os.path.relpath(obj, ROOT)}")
    objects, mtl = parse_obj(obj)

    markers, mbounds = {}, {}
    for o in objects:
        if o["name"].startswith("@"):
            ps = [p for f in o["faces"] for p in f["pts"]]
            lo = [min(p[i] for p in ps) for i in range(3)]; hi = [max(p[i] for p in ps) for i in range(3)]
            mk = o["name"][1:].split(".")[0].split("_mesh")[0].lower()
            markers[mk] = ((lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2)
            mbounds[mk] = (lo, hi)
    # optional [level] keys for imported maps: scale, rotate (degrees: turns the map so the player,
    # who always looks toward Blender -Y, faces where you want), spawn / exit = x y z (OBJ coordinates,
    # instead of @spawn / @exit objects), skip_textures, nocol_textures (space separated names)
    xyz = lambda k: tuple(float(v) for v in L.get(k).replace(",", " ").split()) if L.get(k, "").strip() else None
    if xyz("spawn"): markers["spawn"] = xyz("spawn")
    if xyz("exit"): markers["exit"] = xyz("exit")
    scale = L.getfloat("scale", 1.0)
    rot = math.radians(L.getfloat("rotate", 0.0))
    cr, sr = math.cos(rot), math.sin(rot)
    skip = set(L.get("skip_textures", "").lower().split())
    ghost = set(L.get("nocol_textures", "").lower().split())
    sp = markers.get("spawn", (0.0, 0.0, 0.0))
    def shift(p):
        x, y, z = (p[0] - sp[0]) * scale, (p[1] - sp[1]) * scale, (p[2] - sp[2]) * scale
        x, z = cr * x + sr * z, -sr * x + cr * z
        return (x + SPAWN[0], y + SPAWN[1], z + SPAWN[2])
    if scale != 1.0 or rot:
        log(f"  scale {scale}, rotate {L.getfloat('rotate', 0.0):g} degrees around the spawn point")

    faces, col, own = [], [], {}
    stats = Counter()
    for o in objects:
        name = o["name"].lower()
        words = [w for w in re.split(r"[_.\s-]+", name) if w]   # flags are whole words: col_x, x_nocol
        if name.startswith("@") or words[:1] == ["ref"]:
            continue
        visible = words[:1] != ["col"]
        solid = "nocol" not in words
        for f in o["faces"]:
            pts = [shift(p) for p in f["pts"]]
            if len(pts) < 3:
                continue
            n = nrm(pts)
            ctype = FLOOR if n[1] > 0.5 else WALL
            two = False
            mname = re.sub(r"\.\d{3}$", "", (f["mat"] or "")).lower()
            if mname in skip:
                stats["skipped"] += 1
                continue
            if visible:
                stem, attr, two = material(f["mat"], mtl, own)
                faces.append(lb.face(stem, attr, pts, texels(stem, f, pts)))
                stats["faces"] += 1
            if solid and mname not in ghost:
                col.append((ctype, pts)); stats["solid"] += 1
                if two:
                    col.append((WALL if ctype == WALL else FLOOR, pts[::-1]))
    if not faces:
        sys.exit("no visible faces in the OBJ")

    # spawn check: something to stand on under the spawn point
    under = [p for t, p in col if t == FLOOR and _inside_xz(p, 0.0, SPAWN[2])]
    tops = [sum(q[1] for q in p) / len(p) for p in under]
    if not any(-8 < y < -0.54 for y in tops):
        log("  WARNING: no floor just below the spawn point: model the floor at height 0 around the origin"
            " (or put @spawn on it), facing up")
    # safety floor far below everything
    lo = [min(p[i] for f in faces for p in f["pts"]) for i in range(3)]
    hi = [max(p[i] for f in faces for p in f["pts"]) for i in range(3)]
    yb = lo[1] - 6.0
    col.append((FLOOR, [(lo[0] - 2, yb, lo[2] - 2), (lo[0] - 2, yb, hi[2] + 2), (hi[0] + 2, yb, hi[2] + 2), (hi[0] + 2, yb, lo[2] - 2)]))
    if col[-1][1] and nrm(col[-1][1])[1] < 0:
        col[-1] = (FLOOR, col[-1][1][::-1])

    # Interaction spots are the template's TRIGGER BOXES (header word 15, notes 3.3l), not the nodes:
    # they are moved along with the nodes below (door box on @exit, shank box on the shank).
    nodes = {k: (0.0, HIDE_Y, 0.0) for k in NODES}
    # the A0 script may keep the exit door disabled until the shank is picked up: put it at the spawn
    nodes["pk_shank"] = (SPAWN[0], SPAWN[1] + 0.05, SPAWN[2] + 0.02)
    if "exit" in markers:
        m = shift(markers["exit"]); nodes["noexit"] = nodes["sigil"] = (m[0], m[1] + 1.44, m[2])
        nodes["glow"] = (m[0], m[1], m[2])     # the spinning portal itself (A0: glow on the pit floor)
    else:
        log("  note: no @exit marker -> the level has no way out")
    for k in NODES:
        if k in markers:
            m = shift(markers[k]); nodes[k] = (m[0], m[1] + (1.44 if k in ("noexit", "sigil") else 0.08), m[2])
    # trigger boxes (A0: door box 3 x 2 x 4 starting 1.1 above the floor, shank box 2.5 x 4 x 2.7 from the floor)
    far = (-1.0, HIDE_Y - 2, -1.0, 1.0, HIDE_Y + 2, 1.0)
    trig = {"h20": far, "door": far}
    facing = {}
    if "exit" in markers:
        m = shift(markers["exit"])
        trig["door"] = (m[0] - 1.5, m[1] + 1.1, m[2] - 1.5, m[0] + 1.5, m[1] + 5.1, m[2] + 1.5)
        # the prompt only shows while looking at the exit from this side (notes 3.3l): from the spawn,
        # or from the @exit_from marker if there is one
        src = shift(markers["exit_from"]) if "exit_from" in markers else SPAWN
        if math.hypot(src[0] - m[0], src[2] - m[2]) > 0.1:
            facing["door"] = (src[0] - m[0], src[2] - m[2])
    s = nodes["pk_shank"]
    trig["shank"] = (s[0] - 1.25, s[1] - 0.05, s[2] - 1.3, s[0] + 1.25, s[1] + 4.0, s[2] + 1.3)
    # @save: save point (the H20 pickup record becomes EnableSave; original boxes ~1.7 x 4 x 2,
    # starting 1 above the floor). Used from the spawn side, or from @save_from.
    save = "save" in markers
    if save:
        m = shift(markers["save"])
        del trig["h20"]
        trig["save"] = (m[0] - 1.2, m[1] + 0.9, m[2] - 1.2, m[0] + 1.2, m[1] + 5.0, m[2] + 1.2)
        src = shift(markers["save_from"]) if "save_from" in markers else SPAWN
        if math.hypot(src[0] - m[0], src[2] - m[2]) > 0.1:
            facing["save"] = (src[0] - m[0], src[2] - m[2])
        log(f"  save point at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})")
    # @note_901 (+ note_901.txt here): readable spot, EnableExamine '901' -> EN\EXAMINE.901 (notes 3.3l-2).
    # New trigger records are appended to the file (levelbuild.add_triggers).
    extra, texts = [], {}
    for key in sorted(markers):
        mt = re.fullmatch(r"note_?(\d{1,3})", key)
        if not mt:
            continue
        num = f"{int(mt.group(1)):03d}"
        m = shift(markers[key])
        src = shift(markers[key + "_from"]) if key + "_from" in markers else SPAWN
        fac = (src[0] - m[0], src[2] - m[2]) if math.hypot(src[0] - m[0], src[2] - m[2]) > 0.1 else None
        extra.append(dict(name=key, action="EnableExamine", arg=num, undo="DisableExamine", facing=fac,
                          box=(m[0] - 1.3, m[1] - 1.5, m[2] - 1.3, m[0] + 1.3, m[1] + 3.0, m[2] + 1.3)))
        tp = os.path.join(here, f"note_{num}.txt")
        if not os.path.exists(tp):
            with open(tp, "w", encoding="utf-8") as f:
                f.write(f"A note.\n\nWrite your text in levels\\{os.path.basename(here)}\\note_{num}.txt\n"
                        "*Stars* around a word highlight it.\n")
            log(f"  note {num}: created {os.path.relpath(tp, ROOT)} (placeholder text, edit it)")
        texts[num] = note_bytes(open(tp, encoding="utf-8").read())
        log(f"  note {num} at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f}), {len(texts[num])} bytes of text")
    # @locked / @locked_N: door that never opens, EnableLockedDoor with argument '' / 'N' (notes 3.3l-2).
    # Marker = floor spot in front of the door on the player's side. locked_N.txt (optional) -> OPEN.N
    # (🟡 the argument may pick the OPEN.nnn message; originals use '' and '2').
    open_texts = {}
    for key in sorted(markers):
        mt = re.fullmatch(r"locked(?:_?(\d{1,3}))?", key)
        if not mt:
            continue
        arg = str(int(mt.group(1))) if mt.group(1) else ""
        m = shift(markers[key])
        src = shift(markers[key + "_from"]) if key + "_from" in markers else SPAWN
        fac = (src[0] - m[0], src[2] - m[2]) if math.hypot(src[0] - m[0], src[2] - m[2]) > 0.1 else None
        extra.append(dict(name=key, action="EnableLockedDoor", arg=arg, undo="DisableLockedDoor", facing=fac,
                          box=(m[0] - 1.3, m[1] - 0.05, m[2] - 1.3, m[0] + 1.3, m[1] + 4.0, m[2] + 1.3)))
        tp = os.path.join(here, f"{key}.txt")
        if arg and os.path.exists(tp):
            open_texts[f"{int(arg):03d}"] = note_bytes(open(tp, encoding="utf-8").read())
        log(f"  locked door {arg!r} at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})"
            + (f", message from {key}.txt" if arg and os.path.exists(tp) else ""))
    # [items] in level.cfg:  <node name> = <model>, <id>   with a marker @<node name> on the floor.
    # model: X.MSH (output_files, e.g. PK_ANTDOTE.MSH) or LEVEL:node (copy a level's pickup model, e.g.
    # A0_000:h20_pk01). Each item gets a GivePickup trigger around it (notes 3.3m).
    new_nodes = []
    def load_block(model):
        """model block from X.MSH (output_files) or LEVEL:node (an installed custom level first, then the dump)"""
        if model.lower().endswith(".msh"):
            return lb.model_block(os.path.join(DUMP, model.upper()))
        lvl, node = model.split(":")
        p = os.path.join(MODS, lvl.upper() + ".SCN")
        return lb.model_block(p if os.path.exists(p) else os.path.join(DUMP, lvl.upper() + ".SCN"), name=node.lower())
    if c.has_section("items"):
        taken = used_item_ids(section)
        for nname, spec in c["items"].items():
            nname = nname.strip().lower()
            parts_ = [p.strip() for p in spec.split(",")]
            kind = parts_[0].lower()
            if kind in ITEMS:                       # catalogue: model + id (consumables get a free id)
                model, base = ITEMS[kind]
                if base <= 10 or base in KEY_IDS:
                    pid = base                      # weapons / key items: the id IS the weapon / key
                else:
                    top = 73 if base < 100 else base + 100      # postcards: free ids 54..72 only
                    pid = next((i for i in range(base, top) if i not in taken), None)
                    if pid is None:
                        sys.exit(f"[items] {nname}: no free id left for {kind}")
                    taken.add(pid)
                parts_ = [model, str(pid)] + parts_[1:]
            elif len(parts_) < 2:
                sys.exit(f"[items] {nname}: unknown kind {kind!r}; choose from {', '.join(ITEMS)} or write  model, id")
            model, pid = parts_[0], int(parts_[1], 0)
            if nname not in markers:
                sys.exit(f"[items] {nname}: no @{nname} marker in the OBJ")
            blk = load_block(model)
            m = shift(markers[nname])
            yaw = float(parts_[2]) if len(parts_) > 2 else 0.0
            new_nodes.append(dict(name=nname, id=pid, pos=(m[0], m[1], m[2]), block=blk, yaw=yaw))
            if 10 < pid < 100:  # readable pickup (postcards, keys): text EXAMINE.<id>, kept in the inventory
                tp = os.path.join(here, f"{nname}.txt")
                if pid in KEY_IDS and not os.path.exists(tp):
                    pass                            # key item: the game's own EXAMINE.<id> text
                elif not os.path.exists(tp):
                    with open(tp, "w", encoding="utf-8") as f:
                        f.write(f"It's a postcard from nowhere. It reads:\n\n\"Write your text in {nname}.txt\"\n")
                    log(f"  {nname}: created {os.path.relpath(tp, ROOT)} (placeholder text, edit it)")
                if os.path.exists(tp):
                    texts[f"{pid:03d}"] = note_bytes(open(tp, encoding="utf-8").read())
                extra.append(dict(name=nname, action="EnableExaminePickup", arg=nname, undo="DisableExaminePickup",
                                  facing=(SPAWN[0] - m[0], SPAWN[2] - m[2]) if math.hypot(SPAWN[0] - m[0], SPAWN[2] - m[2]) > 0.1 else None, word=0xFF022000, box=(m[0] - 1.25, m[1] - 0.05, m[2] - 1.25,
                                                                           m[0] + 1.25, m[1] + 4.0, m[2] + 1.25)))
            elif pid < 100:     # weapons: "take" prompt like the originals (EnablePickup, box ~2.5 wide)
                extra.append(dict(name=nname, action="EnablePickup", arg=nname, undo="DisablePickup", facing=(1.0, 0.0),
                                  word=0xFF008000, box=(m[0] - 1.25, m[1] - 0.05, m[2] - 1.25,
                                                        m[0] + 1.25, m[1] + 4.0, m[2] + 1.25)))
            else:               # ammo / health: picked up by walking over it (GivePickup)
                extra.append(dict(name=nname, action="GivePickup", arg=nname, undo="", facing=(1.0, 0.0), word=0xFF008000,
                                  box=(m[0] - 0.8, m[1] - 0.05, m[2] - 0.8, m[0] + 0.8, m[1] + 3.0, m[2] + 0.8)))
            log(f"  item {nname} (id {pid}, model {model}, {len(blk[0])} B) at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})")
    # [props] in level.cfg:  <name> = <model>[, yaw]  with a marker @<name>: a game model that is only shown
    # (no pickup, no prompt, no trigger), written like the game's own static nodes (id -1, e.g. I1_04B doll,
    # A0_000 sigil, pipes03). The model's origin goes to the marker's lowest point (float the marker to lift it).
    if c.has_section("props"):
        reserved = {"spawn", "exit", "exit_from", "noexit", "sigil", "glow", "pk_shank", "save", "locked"}
        prefixes = ("note_", "locked_", "ladder_", "lift_", "enemy_", "sound_", "door_", "kdoor_", "rdoor_", "flag_", "cam_", "warp_", "grav_", "hell_", "chap_")
        used = {t["name"] for t in new_nodes}
        for pname, spec in c["props"].items():
            pname = pname.strip().lower()
            parts_ = [p.strip() for p in spec.split(",")]
            model = PROPS.get(parts_[0].lower(), parts_[0])
            if pname in reserved or pname.startswith(prefixes) or pname in used:
                sys.exit(f"[props] {pname}: name already has a meaning (pick another, e.g. bait_{pname[:7]})")
            if len(pname) > 12:
                sys.exit(f"[props] {pname}: name too long (max 12 characters)")
            if ":" not in model and not model.lower().endswith(".msh"):
                sys.exit(f"[props] {pname}: unknown model {parts_[0]!r}; choose from {', '.join(PROPS)} or write LEVEL:node / X.MSH")
            if pname not in markers:
                sys.exit(f"[props] {pname}: no @{pname} marker in the OBJ")
            blk = load_block(model)
            m = shift(markers[pname])
            yaw = float(parts_[1]) if len(parts_) > 1 else 0.0
            new_nodes.append(dict(name=pname, id=0xFFFFFFFF, pos=(m[0], m[1], m[2]), block=blk, yaw=yaw))
            used.add(pname)
            log(f"  prop {pname} (model {model}, {len(blk[0])} B{f', turned {yaw:g}' if yaw else ''}) at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})")
    # [sounds] in level.cfg:  <name> = LEVEL:record  copies a sound record of a game level (header words 16/17,
    # notes 3.3g-3) under <name>. A marker @sound_<name> plays it once when the player walks in (PlaySound);
    # without a marker it is only added (looping ambience plays by itself, like A0's hellmachine).
    new_sounds = []
    if c.has_section("sounds"):
        for sname, spec in c["sounds"].items():
            sname = sname.strip().lower()
            lvl, rec = [p.strip() for p in spec.split(":")]
            p = os.path.join(MODS, lvl.upper() + ".SCN")
            srcp = p if os.path.exists(p) else os.path.join(DUMP, lvl.upper() + ".SCN")
            new_sounds.append((sname, lb.sound_record(srcp, rec)))
            word = lb.sound_trigger_word(srcp, rec)          # keeps the original trigger's flag byte
            key = f"sound_{sname}"
            if key in markers:
                m = shift(markers[key])
                extra.append(dict(name=key[:12], action="PlaySound", arg=sname, undo="", facing=(0.0, 1.0),
                                  word=word, box=(m[0] - 1.5, m[1] - 0.05, m[2] - 1.5, m[0] + 1.5, m[1] + 4.0, m[2] + 1.5)))
                log(f"  sound {sname} ({spec}) plays at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})")
            else:
                log(f"  sound {sname} ({spec}) added, no @{key} marker")
    # [enemies] in level.cfg:  <name> = LEVEL:record  copies a story-level enemy record (type/count kept, notes
    # 3.3n). Marker @enemy_<name> = pad that spawns it (EnableGenerator), @enemy_<name>_at = where it appears
    # (facing the pad; default 6 units beyond the pad).
    new_enemies = []
    event_enemies = {m_.group(1).lower() for v in (c["events"].values() if c.has_section("events") else [])
                     for m_ in re.finditer(r"(?:^|[|:])\s*enemy\s+(\w+)", v, re.I)}
    if c.has_section("enemies"):
        for ename, spec in c["enemies"].items():
            ename = ename.strip().lower()
            parts_ = [p.strip() for p in spec.split(",")]
            if parts_[0].lower() in ENEMIES:
                parts_[0] = str(ENEMIES[parts_[0].lower()])
            if parts_[0].isdigit():         # a type number: arena record (pad-triggered, 0x15/0xff) with that type
                rec40 = bytearray(lb.enemy_record(os.path.join(DUMP, "ARENA.SCN"), "a_nme_01"))
                rec40[16] = rec40[17] = int(parts_[0])
                rec40[18] = int(parts_[1]) if len(parts_) > 1 and parts_[1].isdigit() else 1   # how many at once
                if "start" in [x.lower() for x in parts_[1:]]:
                    rec40[8] = 0x14                 # spawns when the level loads (no pad needed)
                # +28: u16 count + u16 delay (frames) = respawns (notes 3.3n). ARENA 0x00F00063 = 99 respawns every
                # 240 frames (endless survival); story levels H0/H1 use 0. Default 0 = dead stays dead; `respawn` keeps it.
                if "respawn" not in [x.lower() for x in parts_[1:]]:
                    rec40[28:32] = bytes(4)
                rec40 = bytes(rec40)
            else:
                lvl, rec = [p.strip() for p in parts_[0].split(":")]
                p = os.path.join(MODS, lvl.upper() + ".SCN")
                rec40 = lb.enemy_record(p if os.path.exists(p) else os.path.join(DUMP, lvl.upper() + ".SCN"), rec)
            pad = f"enemy_{ename}"
            if rec40[8] == 0x14:            # spawns at level load: @enemy_<name> (or _at) is where it stands
                if pad not in markers and pad + "_at" not in markers:
                    sys.exit(f"[enemies] {ename}: no @{pad} marker (where it stands)")
                at = shift(markers.get(pad + "_at", markers.get(pad)))
                ang = math.degrees(math.atan2(-(SPAWN[0] - at[0]), SPAWN[2] - at[2]))   # facing the player start
                new_enemies.append(dict(name=ename, rec=rec40, spawns=[(at[0], at[1], at[2], ang)]))
                log(f"  enemy {ename} ({spec}, type {rec40[16]}) waiting at ({at[0]:.1f}, {at[2]:.1f}) from the start")
                continue
            if pad not in markers and ename in event_enemies:   # spawned by an [events] action, no pad
                if pad + "_at" not in markers:
                    sys.exit(f"[enemies] {ename}: used by [events]: put a marker @{pad}_at where it appears")
                at = shift(markers[pad + "_at"])
                ang = math.degrees(math.atan2(-(SPAWN[0] - at[0]), SPAWN[2] - at[2]))
                new_enemies.append(dict(name=ename, rec=rec40, spawns=[(at[0], at[1], at[2], ang)]))
                log(f"  enemy {ename} ({spec}, type {rec40[16]}) appears at ({at[0]:.1f}, {at[2]:.1f}) when an event calls it")
                continue
            if pad not in markers:
                sys.exit(f"[enemies] {ename}: no @{pad} marker")
            m = shift(markers[pad])
            at = shift(markers[pad + "_at"]) if pad + "_at" in markers else (m[0], m[1], m[2] + 6.0)
            ang = math.degrees(math.atan2(-(m[0] - at[0]), m[2] - at[2]))
            new_enemies.append(dict(name=ename, rec=rec40, spawns=[(at[0], at[1], at[2], ang)]))
            extra.append(dict(name=pad[:12], action="EnableGenerator", arg=ename, undo="", facing=(0.0, 1.0),
                              word=0xFF008000, box=(m[0] - 1.5, m[1] - 0.05, m[2] - 1.5, m[0] + 1.5, m[1] + 4.0, m[2] + 1.5)))
            log(f"  enemy {ename} ({spec}, type {rec40[16]}) pad ({m[0]:.1f}, {m[2]:.1f}) -> appears at ({at[0]:.1f}, {at[2]:.1f})")
    # @gen_<enemy record>: walking in spawns that enemy record (EnableGenerator, notes 3.3n; test)
    for key in sorted(markers):
        if key.startswith("gen_") and not key.endswith("_from"):
            m = shift(markers[key])
            extra.append(dict(name=key[:12], action="EnableGenerator", arg=key[4:], undo="", facing=(0.0, 1.0),
                              word=0xFF008000, box=(m[0] - 1.5, m[1] - 0.05, m[2] - 1.5, m[0] + 1.5, m[1] + 4.0, m[2] + 1.5)))
            log(f"  enemy generator {key[4:]} at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})")
    # Ladders / elevators: marker pairs @ladder_<x>a + @ladder_<x>b (or @lift_...): each end is a trigger NAMED
    # after its marker whose action takes you to the other end ("<section> <other name>", notes 3.3l-3).
    # Marker on the floor where the player stands; @<marker>_from = side it is used from (default: spawn).
    for key in sorted(markers):
        mt = re.fullmatch(r"(ladder|lift)_?(\w*?)([ab])", key)
        if not mt:
            continue
        other = key[:-1] + ("b" if mt.group(3) == "a" else "a")
        if other not in markers:
            sys.exit(f"@{key}: its other end @{other} is missing")
        m = shift(markers[key])
        src = shift(markers[key + "_from"]) if key + "_from" in markers else SPAWN
        fac = (src[0] - m[0], src[2] - m[2]) if math.hypot(src[0] - m[0], src[2] - m[2]) > 0.1 else None
        act = "Ladder" if mt.group(1) == "ladder" else "Elevator"
        extra.append(dict(name=key, action=f"Enable{act}", arg=f"{section} {other}", undo=f"Disable{act}",
                          facing=fac, word=0xFF004000,
                          box=(m[0] - 1.0, m[1] - 0.05, m[2] - 1.0, m[0] + 1.0, m[1] + 2.5, m[2] + 1.0)))
        log(f"  {act.lower()} {key} -> {other} at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})")
    # @door_<name>: an extra door; [doors] <name> = <section> [entry] (default entry start). Same action as the
    # exit (EnableDoor '<section> <entry>', prompt), but no portal model: put your own door geometry behind it.
    # `self` as section = this level (a door that brings you back to the start: loops, fake doors).
    doors = dict(c["doors"].items()) if c.has_section("doors") else {}
    for dname, spec in doors.items():
        key = f"door_{dname}"
        if len(key) > 12:
            sys.exit(f"[doors] {dname}: name too long (max 7 characters, door_<name> is the entry name)")
        if key not in markers:
            sys.exit(f"[doors] {dname}: no @{key} marker in the OBJ")
        parts_ = spec.split(";")[0].split()
        to = section if parts_[0].lower() == "self" else parts_[0].lower()
        entry = parts_[1] if len(parts_) > 1 else "start"
        m = shift(markers[key])
        src = shift(markers[key + "_from"]) if key + "_from" in markers else SPAWN
        fac = (src[0] - m[0], src[2] - m[2]) if math.hypot(src[0] - m[0], src[2] - m[2]) > 0.1 else None
        extra.append(dict(name=key[:12], action="EnableDoor", arg=f"{to} {entry}", undo="DisableDoor", facing=fac,
                          word=0xFF002000, box=(m[0] - 1.3, m[1] - 0.05, m[2] - 1.3, m[0] + 1.3, m[1] + 4.0, m[2] + 1.3)))
        log(f"  door {dname} -> {to} {entry} at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})")
    # ---- runtime actions (2026-12-23, TEST): exist only while the private devhook / a future runtime DLL is
    # loaded; without it these spots do nothing. Notes "Script actions, key items, debug menu".
    # @kdoor_<name> + [keydoors] <name> = <key> <section|self> [entry] [lock N] [consume [unlock N]]
    #   <key> = a KEY_ITEMS kind, an item id, or flag:<n> (story flag n set = open).
    #   keep (default): the key opens the door while it is in the inventory (a master key).
    #   consume: examining the door uses the key up, shows the unlock text (kdoor_<name>_unlock.txt, default the
    #   game's UNLOCK.000 "The keycard unlocked the gate.") and the door stays open (an automatic story flag).
    #   lock N: OPEN.N from kdoor_<name>.txt (no N = "It's locked.").
    def used_runtime_flags():
        used = set()
        for f in os.listdir(MODS):
            if f.upper().endswith(".SCN") and f.upper() != section.upper() + ".SCN":
                try:
                    d = lb._load(os.path.join(MODS, f))
                except Exception:
                    continue
                used.update(int(x) for x in re.findall(rb" consume (\d+) ", d))
        if os.path.isdir(EV_DIR):
            for f in os.listdir(EV_DIR):
                if f.upper() != section.upper() + ".TXT":
                    used.update(int(x) for x in re.findall(r"(?m)^once (\d+)", open(os.path.join(EV_DIR, f), encoding="utf-8").read()))
        return used
    taken_nums = set(texts) | set(open_texts)
    kdoors = dict(c["keydoors"].items()) if c.has_section("keydoors") else {}
    # numbers written in [keydoors] (lock / unlock texts) are never handed out automatically
    reserved_nums = {f"{int(x):03d}" for v in kdoors.values() for x in re.findall(r"\b(\d{1,3})\b", v.split(";")[0])}
    if c.has_section("events"):
        reserved_nums |= {f"{int(x):03d}" for v in c["events"].values() for x in re.findall(r"(?i)\bmessage\s+(\d{1,3})\b", v)}
    def free_num():
        """a text number 905..999 unused by this build and by every OTHER installed level (stable between rebuilds)"""
        others = set()
        if os.path.isdir(MAN_DIR):
            for mf in os.listdir(MAN_DIR):
                if mf.upper() != section.upper() + ".TXT":
                    others.update(re.findall(r"(?i)(?:OPEN|EXAMINE)\.(\d{3})",
                                             open(os.path.join(MAN_DIR, mf), errors="replace").read()))
        for i in range(905, 1000):
            n = f"{i:03d}"
            if n not in taken_nums and n not in others and n not in reserved_nums:
                taken_nums.add(n)
                return n
        sys.exit("no free text number 905..999 left")
    rt_flags = None
    for dname, spec in kdoors.items():
        key = f"kdoor_{dname}"
        if len(key) > 12:
            sys.exit(f"[keydoors] {dname}: name too long (max 6 characters)")
        if key not in markers:
            sys.exit(f"[keydoors] {dname}: no @{key} marker in the OBJ")
        parts_ = spec.split(";")[0].split()
        if len(parts_) < 2:
            sys.exit(f"[keydoors] {dname}: write  <key> <section> [entry] [lock N] [consume], e.g. keycard t3_001 start 950 consume")
        k = parts_[0].lower()
        to = section if parts_[1].lower() == "self" else parts_[1].lower()
        rest = [x for x in parts_[2:] if x.lower() != "lock"]     # "lock N" and a bare N mean the same
        consume = "consume" in rest
        unlock = None
        if consume:
            i = rest.index("consume")
            if i + 1 < len(rest) and rest[i + 1].isdigit():
                unlock = rest.pop(i + 1)
            rest.pop(i)
        msg = rest.pop() if rest and rest[-1].isdigit() else ""
        entry = rest[0] if rest else "start"
        if msg:
            tp = os.path.join(here, f"{key}.txt")
            if os.path.exists(tp):
                open_texts[f"{int(msg):03d}"] = note_bytes(open(tp, encoding="utf-8").read())
            msg = str(int(msg))
        m = shift(markers[key])
        src = shift(markers[key + "_from"]) if key + "_from" in markers else SPAWN
        fac = (src[0] - m[0], src[2] - m[2]) if math.hypot(src[0] - m[0], src[2] - m[2]) > 0.1 else None
        box = (m[0] - 1.3, m[1] - 0.05, m[2] - 1.3, m[0] + 1.3, m[1] + 4.0, m[2] + 1.3)
        if k.startswith("flag:") or k.startswith("noflag:"):
            inv = k.startswith("noflag:") or k[5:].startswith("!")
            ntxt = k.split(":", 1)[1].lstrip("!")
            if not ntxt.isdigit() or not 0 <= int(ntxt) < 100:
                sys.exit(f"[keydoors] {dname}: write flag:N, flag:!N or noflag:N (N = 0..99)")
            n = int(ntxt)
            extra.append(dict(name=key, action="FlagDoor", arg=f"{'!' if inv else ''}{n} {to} {entry} {msg or '-'}", undo="KeyDoorOff",
                              facing=fac, word=0xFF002000, box=box))
            log(f"  flag door {dname}: {'open UNTIL' if inv else 'open while'} flag {n} is set -> {to} {entry}"
                f" at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})  [needs the runtime]")
            continue
        kid = KEY_ITEMS[k][1] if k in KEY_ITEMS else int(k) if re.fullmatch(r"[0-9]{1,4}", k) else None
        if kid is None:
            sys.exit(f"[keydoors] {dname}: unknown key {k!r}; choose from {', '.join(KEY_ITEMS)}, an item id or flag:<n>")
        arg = f"{kid} {to} {entry} {msg or '-'}"
        if consume:
            if rt_flags is None:
                rt_flags = used_runtime_flags()
            flag = next((f for f in range(99, 49, -1) if f not in rt_flags), None)   # auto flags 99..50
            if flag is None:
                sys.exit("[keydoors] no free automatic flag (99..50) left")
            rt_flags.add(flag)
            unlock = f"{int(unlock):03d}" if unlock else free_num()
            tp = os.path.join(here, f"{key}_unlock.txt")
            if os.path.exists(tp):
                open_texts[unlock] = note_bytes(open(tp, encoding="utf-8").read())
            else:                        # the game's own "The keycard unlocked the gate.", per language (dump)
                unl_texts = {l: open(os.path.join(DUMP, l, "UNLOCK.000"), "rb").read() for l in LANGS
                       if os.path.exists(os.path.join(DUMP, l, "UNLOCK.000"))}
                open_texts[unlock] = unl_texts or note_bytes("The key unlocked the door.")
            arg += f" consume {flag} {int(unlock)}"
        extra.append(dict(name=key, action="KeyDoor", arg=arg, undo="KeyDoorOff", facing=fac, word=0xFF002000, box=box))
        log(f"  key door {dname}: item {kid} -> {to} {entry}, else locked "
            f"{'OPEN.' + msg if msg else '(It is locked.)'}"
            + (f", consume (flag {flag}, unlock text OPEN.{unlock})" if consume else ", keep")
            + f" at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})  [needs the runtime]")
    # @rdoor_<name> + [randomdoors] <name> = <section> [entry] | <section> [entry] | ...  (self allowed):
    # a door that leads to one of the targets, picked at random every time the player walks up to it.
    rdoors = dict(c["randomdoors"].items()) if c.has_section("randomdoors") else {}
    for dname, spec in rdoors.items():
        key = f"rdoor_{dname}"
        if len(key) > 12:
            sys.exit(f"[randomdoors] {dname}: name too long (max 6 characters)")
        if key not in markers:
            sys.exit(f"[randomdoors] {dname}: no @{key} marker in the OBJ")
        opts = []
        for o in spec.split(";")[0].split("|"):
            w = o.split()
            if w:
                opts.append(f"{section if w[0].lower() == 'self' else w[0].lower()} {w[1] if len(w) > 1 else 'start'}")
        if not opts:
            sys.exit(f"[randomdoors] {dname}: give targets, e.g.  t3_001 | t3_002 start | self")
        m = shift(markers[key])
        src = shift(markers[key + "_from"]) if key + "_from" in markers else SPAWN
        fac = (src[0] - m[0], src[2] - m[2]) if math.hypot(src[0] - m[0], src[2] - m[2]) > 0.1 else None
        extra.append(dict(name=key, action="RandomDoor", arg=" | ".join(opts), undo="DisableDoor", facing=fac,
                          word=0xFF002000, box=(m[0] - 1.3, m[1] - 0.05, m[2] - 1.3, m[0] + 1.3, m[1] + 4.0, m[2] + 1.3)))
        log(f"  random door {dname}: {' | '.join(opts)} at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})  [needs the runtime]")
    # @hell_<name>: walk-in HellTransition zone (no prompt, like the originals M1_004 -> M0_004, V0_000 -> V1_000).
    # [hell] <name> = <section> [entry]; originals mostly give only the section (normal <-> hell twin of the same
    # room, 🟡 position kept), P1_000 gives 'P0_000 start2'. The marker's floor extent IS the zone (min 1 x 1).
    def zone(cfg_sec, prefix, name):
        """walk-in box from the floor extent of marker @<prefix>_<name> (min 1 x 1, 4 high)"""
        key = f"{prefix}_{name}"
        if len(key) > 12:
            sys.exit(f"[{cfg_sec}] {name}: name too long (max {11 - len(prefix)} characters)")
        if key not in markers:
            sys.exit(f"[{cfg_sec}] {name}: no @{key} marker in the OBJ")
        lo, hi = mbounds[key]
        cx, cz = (lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2
        hx, hz = max((hi[0] - lo[0]) / 2, 0.5), max((hi[2] - lo[2]) / 2, 0.5)
        cs = [shift((cx + sx * hx, lo[1], cz + sz * hz)) for sx in (-1, 1) for sz in (-1, 1)]
        y = cs[0][1]
        return key, (min(p[0] for p in cs), y - 0.05, min(p[2] for p in cs), max(p[0] for p in cs), y + 4.0,
                     max(p[2] for p in cs))
    hells = dict(c["hell"].items()) if c.has_section("hell") else {}
    for hname, spec in hells.items():
        key, box = zone("hell", "hell", hname)
        parts_ = spec.split(";")[0].split()
        to = section if parts_[0].lower() == "self" else parts_[0].lower()
        arg = to if len(parts_) == 1 else f"{to} {parts_[1]}"
        extra.append(dict(name=key, action="HellTransition", arg=arg, undo="", facing=(0.0, 1.0),
                          word=0xFF208000, box=box))
        log(f"  hell transition {hname} -> '{arg}' zone x {box[0]:.1f}..{box[3]:.1f} z {box[2]:.1f}..{box[5]:.1f}")
    # @flag_<name> + [flags] <name> = set N | clear N: walk-in zone that sets / clears story flag N (0..49 yours,
    # 50..99 automatic for consume doors). Runtime action (devhook); a [keydoors] flag:N door checks it.
    fl = dict(c["flags"].items()) if c.has_section("flags") else {}
    for fname_, spec in fl.items():
        key, box = zone("flags", "flag", fname_)
        w = spec.split(";")[0].split()
        if len(w) != 2 or w[0].lower() not in ("set", "clear") or not w[1].isdigit() or not 0 <= int(w[1]) < 50:
            sys.exit(f"[flags] {fname_}: write  set N  or  clear N  (N = 0..49; 50..99 are used automatically)")
        extra.append(dict(name=key, action="SetFlag" if w[0].lower() == "set" else "ClearFlag", arg=str(int(w[1])),
                          undo="", facing=(0.0, 1.0), word=0xFF208000, box=box))
        log(f"  flag zone {fname_}: {w[0].lower()} flag {int(w[1])} zone x {box[0]:.1f}..{box[3]:.1f} z {box[2]:.1f}..{box[5]:.1f}  [needs the runtime]")
    # @cam_<name> + [camera] <name> = fov|roll|height <value> [seconds] [while]  or  fov|roll|height default:
    # walk-in zone that changes the camera: fov in degrees (game 54, running 62), roll in degrees (tilted view),
    # height in metres (negative = lower). "while" = back to normal when the player leaves. Runtime (devhook).
    CAM_ACT = {"fov": "CameraFov", "roll": "CameraRoll", "height": "CameraHeight",
               "sway": "Sway", "shake": "Shake", "turn": "Turn", "probe": "Probe"}
    # also: sway <roll deg> [height m] [period s] [while] | shake <1..255> [decay] | turn <deg>  (bizarre, 2026-12-23)
    cams = dict(c["camera"].items()) if c.has_section("camera") else {}
    for cname, spec in cams.items():
        key, box = zone("camera", "cam", cname)
        w = spec.split(";")[0].split()
        if not w or w[0].lower() not in CAM_ACT or (len(w) < 2 and w[0].lower() != "probe"):
            sys.exit(f"[camera] {cname}: write  fov|roll|height <value> [seconds] [while]   or   fov default")
        hold = "while" in [x.lower() for x in w]
        w = [x for x in w if x.lower() != "while"]
        act = CAM_ACT[w[0].lower()]
        if w[0].lower() in ("sway", "shake", "turn", "probe"):
            arg = " ".join(f"{float(x):g}" for x in w[1:4])
        else:
            arg = "default" if w[1].lower() == "default" else f"{float(w[1]):g} {float(w[2]) if len(w) > 2 else 0:g}"
        if hold and act in ("Shake", "Turn", "Probe"):
            hold = False
        extra.append(dict(name=key, action=act, arg=arg, undo=act + "Off" if hold else "",
                          facing=(0.0, 1.0), word=0xFF208000, box=box))
        log(f"  camera zone {cname}: {w[0].lower()} {arg}{' (while inside)' if hold else ''}  [needs the runtime]")
    # @warp_<name> + target marker @warp_<name>_to + [warps] <name> = keep|drop [turn <deg>]: walk-in zone that moves
    # the player to the target (same level). keep = your offset to the zone centre is kept (seamless: build two
    # identical spots), drop = you land on the target. turn spins the view (and a keep offset). Runtime (devhook).
    # Put the target OUTSIDE every warp zone (else you bounce back).
    warps = dict(c["warps"].items()) if c.has_section("warps") else {}
    for wname, spec in warps.items():
        key, box = zone("warps", "warp", wname)
        if key + "_to" not in markers:
            sys.exit(f"[warps] {wname}: no @{key}_to target marker in the OBJ")
        w = spec.split(";")[0].lower().split()
        mode = "drop" if "drop" in w else "keep"
        turn = float(w[w.index("turn") + 1]) if "turn" in w and w.index("turn") + 1 < len(w) else 0.0
        sx, sy, sz = (box[0] + box[3]) / 2, box[1] + 0.05, (box[2] + box[5]) / 2
        d = shift(markers[key + "_to"])
        extra.append(dict(name=key, action="Warp", arg=f"{sx:.3f} {sy:.3f} {sz:.3f} {d[0]:.3f} {d[1]:.3f} {d[2]:.3f} {turn:g} {mode}",
                          undo="", facing=(0.0, 1.0), word=0xFF208000, box=box))
        log(f"  warp {wname}: ({sx:.1f}, {sy:.1f}, {sz:.1f}) -> ({d[0]:.1f}, {d[1]:.1f}, {d[2]:.1f}) {mode}, turn {turn:g}  [needs the runtime]")
    # @grav_<name> + [gravity] <name> = <scale> [while] [high <m>]: gravity inside the zone (1 normal, 0.3 moon,
    # 2 heavy, 0 drift, negative = updraft that lifts you). The zone reaches 12 m up (high <m> to change), so jumps stay
    # inside. [level] gravity = <scale>: the whole level. Reset to normal in every other section. Runtime (devhook).
    gz = dict(c["gravity"].items()) if c.has_section("gravity") else {}
    for gname, spec in gz.items():
        key, box = zone("gravity", "grav", gname)
        w = spec.split(";")[0].lower().split()
        high = float(w[w.index("high") + 1]) if "high" in w else 12.0
        box = (box[0], box[1], box[2], box[3], box[1] + 0.05 + high, box[5])
        hold = "while" in w
        if w and w[0] == "flip":
            # <name> = flip [seconds] [eye <m>] [while] [high <m>]: walk on the ceiling (gravity -1, view rolled 180).
            # Make the zone exactly as high as the room (high = ceiling height), so a missing ceiling can't fling you.
            nums = [x for x in w[1:] if re.fullmatch(r"-?\d+(\.\d+)?", x) and (w.index(x) == 0 or w[w.index(x) - 1] not in ("eye", "high"))]
            secs = float(nums[0]) if nums else 1.2
            eye = float(w[w.index("eye") + 1]) if "eye" in w else -1.6
            extra.append(dict(name=key, action="Flip", arg=f"{secs:g} {eye:g}", undo="Unflip" if hold else "",
                              facing=(0.0, 1.0), word=0xFF208000, box=box))
            log(f"  gravity zone {gname}: FLIP over {secs:g} s, eye {eye:g}{' (while inside)' if hold else ''}, {high:g} m high  [needs the runtime]")
            continue
        try:
            scale = float(w[0])
        except (IndexError, ValueError):
            sys.exit(f"[gravity] {gname}: write  <scale> [while] [high <metres>]  or  flip [seconds] [eye <m>] [while]")
        extra.append(dict(name=key, action="Gravity", arg=f"{scale:g}", undo="GravityOff" if hold else "",
                          facing=(0.0, 1.0), word=0xFF208000, box=box))
        log(f"  gravity zone {gname}: {scale:g}{' (while inside)' if hold else ''}, {high:g} m high  [needs the runtime]")
    if L.get("gravity", "").split(";")[0].strip():
        g = float(L.get("gravity").split(";")[0].strip())
        extra.append(dict(name="grav_level", action="Gravity", arg=f"{g:g}", undo="", facing=(0.0, 1.0), word=0xFF208000,
                          box=(-1500.0, -1500.0, -1500.0, 1500.0, 1500.0, 1500.0)))
        log(f"  level gravity {g:g}  [needs the runtime]")
    # ---- [events] (runtime): <name> = [once] [onload] [if <cond> [and <cond>]] : <action> | <action> | leave: <action> ...
    # Compiled into <game>\D2Events\<SECTION>.txt (the runtime reads it; not a game file, not in ~INDEX). A zone
    # @ev_<name> (floor size, 4 m high) runs Event '<name>' (+ EventOff for the leave part); onload = the whole level;
    # neither = only reachable with "event <name>" from another event. GUIDE 5d has the full list.
    events_txt = None
    evs = {k.strip().lower(): v for k, v in c["events"].items()} if c.has_section("events") else {}
    if evs:
        if rt_flags is None:
            rt_flags = used_runtime_flags()
        sounds_ = {k.strip().lower() for k in c["sounds"]} if c.has_section("sounds") else set()
        enemies_ = {k.strip().lower() for k in c["enemies"]} if c.has_section("enemies") else set()
        pickups_ = {t["name"]: t["id"] for t in new_nodes if t["id"] != 0xFFFFFFFF}
        HEAD = {"once", "onload", "if", "and", "not", "flag", "has", "held", "picked", "chance"}
        GIVE = dict({k: v[1] for k, v in KEY_ITEMS.items()}, pills=100, healthpack=200, antidote=300, adrenaline=400)
        ENVK = {"rgb": "r", "dist": "i", "density": "h", "int32": "i", "int": "h"}
        def num(x, what):
            try:
                return float(x)
            except ValueError:
                sys.exit(f"[events] {ename}: {what}: {x!r} is not a number")
        def item_id(x, what, keys_only=False):
            x = x.lower()
            if x.isdigit():
                return int(x)
            if x in GIVE and (not keys_only or x in KEY_ITEMS):
                return GIVE[x]
            if not keys_only and x in pickups_:
                return pickups_[x]
            sys.exit(f"[events] {ename}: {what}: unknown item {x!r} (keys: {', '.join(KEY_ITEMS)}"
                     + ("" if keys_only else ", pills, healthpack, antidote, adrenaline, your [items] names") + ", or a number)")
        def text_num(t):
            n_ = free_num(); open_texts[n_] = note_bytes(t); return int(n_)
        def compile_act(a):
            w = a.split()
            v = w[0].lower(); r = w[1:]
            if v == "wait":
                return f"wait {num(r[0] if r else '', 'wait'):g}"
            if v == "message":
                rest = a.split(None, 1)[1].strip() if len(w) > 1 else ""
                if rest.isdigit():
                    tp = os.path.join(here, f"message_{int(rest)}.txt")
                    if os.path.exists(tp):
                        open_texts[f"{int(rest):03d}"] = note_bytes(open(tp, encoding="utf-8").read())
                    elif not os.path.exists(os.path.join(DUMP, "EN", f"OPEN.{int(rest):03d}")):
                        log(f"  WARNING [events] {ename}: message {rest}: no message_{int(rest)}.txt and no game text OPEN.{int(rest):03d}")
                    return f"message {int(rest)}"
                if not rest:
                    sys.exit(f"[events] {ename}: message needs a number or a text in quotes")
                return f"message {text_num(rest.strip().strip(chr(34)))}"
            if v == "flag" and len(r) == 2 and r[0].lower() in ("set", "clear", "toggle") and r[1].isdigit() and int(r[1]) < 50:
                return f"flag {r[0].lower()} {int(r[1])}"
            if v == "flag":
                sys.exit(f"[events] {ename}: write  flag set N / flag clear N / flag toggle N  (N = 0..49; 50..99 are automatic)")
            if v in ("give", "take") and r:
                return f"{v} {item_id(r[0], v)}"
            if v in ("fov", "roll", "height"):
                if not r:
                    sys.exit(f"[events] {ename}: {v} <value> [seconds]  or  {v} default [seconds]")
                return f"{v} {'default' if r[0].lower() == 'default' else f'{num(r[0], v):g}'} {num(r[1], v) if len(r) > 1 else 0:g}"
            if v in ("sway", "shake", "turn", "gravity"):
                if v == "sway" and r and r[0].lower() == "off":
                    return "sway off"
                if v == "gravity" and r and r[0].lower() == "default":
                    return "gravity default"
                if not r:
                    sys.exit(f"[events] {ename}: {v} needs a value")
                return v + " " + " ".join(f"{num(x, v):g}" for x in r[:3])
            if v in ("flip", "unflip"):
                return v + "".join(f" {num(x, v):g}" for x in r[:1])
            if v == "tp":
                if len(r) == 1:
                    k_ = r[0].lower().lstrip("@")
                    if k_ in ("spawn", "start") and k_ not in markers:
                        return f"tp {SPAWN[0]:.3f} {SPAWN[1] + 1.7:.3f} {SPAWN[2]:.3f}"
                    if k_ not in markers:
                        sys.exit(f"[events] {ename}: tp {r[0]}: no @{k_} marker in the OBJ")
                    m_ = shift(markers[k_])
                    return f"tp {m_[0]:.3f} {m_[1] + 1.7:.3f} {m_[2]:.3f}"
                if len(r) == 3:
                    return "tp " + " ".join(f"{num(x, 'tp'):.3f}" for x in r)
                sys.exit(f"[events] {ename}: tp <marker>  or  tp x y z")
            if v == "hud" and r and r[0].lower() in ("on", "off"):
                return f"hud {r[0].lower()}"
            if v == "env":
                if not r:
                    sys.exit(f"[events] {ename}: env <seconds> fog=r,g,b fog_far=8 ...  or  env <seconds> default")
                secs = num(r[0], "env"); out = [f"env {secs:g}"]
                for kv in r[1:]:
                    if kv.lower() == "default":
                        out.append("default"); continue
                    if "=" not in kv or kv.split("=")[0] not in envtool.FIELDS:
                        sys.exit(f"[events] {ename}: env {kv}: write field=value, fields: {', '.join(envtool.FIELDS)}")
                    fk, fv = kv.split("=", 1); off, kind = envtool.FIELDS[fk]
                    buf = bytearray(88); envtool.put(buf, 0, fk, fv)
                    raw = struct.unpack_from("<i" if kind in ("dist", "int32") else "<H", buf, off)[0]
                    out.append(f"{off - 20}:{ENVK[kind]}:{raw}")
                if len(out) == 1:
                    sys.exit(f"[events] {ename}: env {secs:g}: give fields or default")
                return " ".join(out)
            if v in ("sound", "stopsound") and r:
                if r[0].lower() not in sounds_:
                    sys.exit(f"[events] {ename}: {v} {r[0]}: not in [sounds] (add it there, no marker needed)")
                return f"{v} {r[0].lower()}"
            if v == "enemy" and r:
                if r[0].lower() not in enemies_:
                    sys.exit(f"[events] {ename}: enemy {r[0]}: not in [enemies]")
                return f"enemy {r[0].lower()}"
            if v == "music" and r:
                # PlayBGMusic '<slot> <fade frames>': slot 0 = this level's own [level] music (slot 1 = its battle
                # music, the game switches that itself). Other tracks can't be loaded by a script (sub_1400B4B10).
                if r[0].lower() == "stop":
                    return "music stop"
                if r[0].lower() in ("level", "start", "play"):
                    if (L.get("music", "none") or "none").split(";")[0].strip().lower() in ("", "none", "off", "silent"):
                        log(f"  WARNING [events] {ename}: music level: this level has no music ([level] music = none)")
                    secs = num(r[1], "music") if len(r) > 1 else 0
                    return f"music 0 {min(65000, int(secs * 60))}"
                sys.exit(f"[events] {ename}: write  music level [fade seconds]  or  music stop  (an event can only start/stop"
                         " the level's own music: set it with [level] music = <track>)")
            if v in ("hide", "show") and r:
                return f"{v} {r[0].lower()}"
            if v == "trigger" and len(r) == 2 and r[0].lower() in ("on", "off"):
                return f"trigger {r[0].lower()} {r[1].lower()}"
            if v == "event" and r:
                if r[0].lower() not in evs:
                    sys.exit(f"[events] {ename}: event {r[0]}: no such event in [events]")
                return f"event {r[0].lower()}"
            if v == "load" and r:
                to_ = section if r[0].lower() == "self" else r[0].lower()
                if not re.fullmatch(r"[a-z]\d_\d{3}", to_):
                    sys.exit(f"[events] {ename}: load {r[0]}: not a section name")
                return f"load {to_} {r[1] if len(r) > 1 else 'start'}"
            if v == "log":
                return "log " + a.split(None, 1)[1] if len(w) > 1 else "log"
            if v == "game" and r:
                return "game " + " ".join(r)
            sys.exit(f"[events] {ename}: unknown action {a!r} (GUIDE 5d lists them)")
        lines = [f"; D2ModKit events for {section.upper()} - written by the kit from levels\\{os.path.basename(here)}\\level.cfg [events]."
                 " Do not edit: change level.cfg and build again."]
        for ename, spec in evs.items():
            if not re.fullmatch(r"[a-z0-9_]{1,24}", ename):
                sys.exit(f"[events] {ename}: letters, digits, _ only")
            head, body = "", spec.strip()
            if ":" in body:
                h_, rest_ = body.split(":", 1)
                hw = h_.lower().split()
                if all(x in HEAD or x.isdigit() or x in ITEMS or x in pickups_ for x in hw):
                    head, body = h_, rest_
            hw = head.lower().split()
            once = "once" in hw; onload = "onload" in hw
            conds, i_ = [], (hw.index("if") + 1 if "if" in hw else len(hw))
            while i_ < len(hw):
                neg = hw[i_] == "not"; i_ += neg
                if i_ + 1 >= len(hw):
                    sys.exit(f"[events] {ename}: unfinished condition after 'if' (e.g. if flag 3 and has keycard)")
                k_, x_ = hw[i_], hw[i_ + 1]
                if k_ == "flag" and x_.isdigit() and int(x_) < 100:
                    conds.append(f"if {'not ' if neg else ''}flag {int(x_)}")
                elif k_ in ("has", "held"):
                    conds.append(f"if {'not ' if neg else ''}held {item_id(x_, 'if has', keys_only=True)}")
                elif k_ == "picked":
                    conds.append(f"if {'not ' if neg else ''}picked {item_id(x_, 'if picked')}")
                elif k_ == "chance" and x_.isdigit():
                    conds.append(f"if chance {min(100, int(x_))}")
                else:
                    sys.exit(f"[events] {ename}: unknown condition {' '.join(hw[i_:i_ + 2])!r} (flag N, has <key>, picked <item>, chance N)")
                i_ += 2
                if i_ < len(hw):
                    if hw[i_] != "and":
                        sys.exit(f"[events] {ename}: join conditions with 'and'")
                    i_ += 1
            acts, leave = [], []
            cur = acts
            for part in body.split("|"):
                part = " ".join(part.split())                   # no line breaks / tabs into the events file
                if part.lower().startswith("leave:"):
                    cur = leave; part = part[6:].strip()
                if part:
                    cur.append(compile_act(part))
            if not acts and not leave:
                sys.exit(f"[events] {ename}: no actions after ':'")
            lines.append(f"event {ename}")
            if once:
                fl_ = next((f for f in range(99, 49, -1) if f not in rt_flags), None)
                if fl_ is None:
                    sys.exit("[events] no free automatic flag (99..50) left for 'once'")
                rt_flags.add(fl_); lines.append(f"once {fl_}")
            lines += conds + [f"do {x}" for x in acts] + [f"leave {x}" for x in leave] + ["end"]
            key = f"ev_{ename}"
            if onload:
                extra.append(dict(name=key[:12], action="Event", arg=ename, undo="", facing=(0.0, 1.0), word=0xFF208000,
                                  box=(-1500.0, -1500.0, -1500.0, 1500.0, 1500.0, 1500.0)))
                where = "when the level loads"
            elif key in markers:
                if len(key) > 12:
                    sys.exit(f"[events] {ename}: name too long for a zone marker (max 9 characters)")
                key, box = zone("events", "ev", ename)
                extra.append(dict(name=key, action="Event", arg=ename, undo="EventOff" if leave else "", facing=(0.0, 1.0),
                                  word=0xFF208000, box=box))
                where = f"zone x {box[0]:.1f}..{box[3]:.1f} z {box[2]:.1f}..{box[5]:.1f}"
            else:
                where = "no zone (only via 'event " + ename + "' from another event)"
            log(f"  event {ename}: {len(acts)} action(s){f', {len(leave)} on leave' if leave else ''}{', once' if once else ''}"
                f"{f', {len(conds)} condition(s)' if conds else ''}, {where}  [needs the runtime]")
        events_txt = "\n".join(lines) + "\n"
    # @chap_<name>: walk-in chapter change (TEST 2026-12-15, notes 3.3l-5). [chapters] <name> = chapterN <section> [entry]
    # -> LoadEpisodeCinemaSection 'chapterN <section> <entry>' (the exe's own form: 'chapter2 v0_000 start' = chapter
    # card from CHAPTERS.TBL, then the section); <section> [entry] alone -> LoadEpisodeSection '<section> <entry>'.
    # [movies] <name> = card TITLE | subtitle [| seconds]   or   <name> = file in the level folder [, seconds]
    # (video, image or DS .mo). Rendered by movietool.py on THIS PC (from the player's own game files: a pack ships
    # only the spec / your own video), again only when the line or the file changed.
    if c.has_section("movies") and len(c["movies"]):
        import json, movietool
        stamp_p = os.path.join(ROOT, "_movie_stamps.json")   # not in _installed (the kit lists that folder as levels)
        stamps = json.load(open(stamp_p)) if os.path.exists(stamp_p) else {}
        for mname, spec in c["movies"].items():
            mname, spec = mname.strip().upper(), spec.split(";")[0].strip()
            if not re.fullmatch(r"[A-Z0-9_]{1,15}", mname):
                sys.exit(f"[movies] {mname}: letters, digits, _ only (max 15)")
            if spec.lower().startswith("card "):
                bits = [b.strip() for b in spec[5:].split("|")]
                key = spec
            else:
                bits = [b.strip() for b in spec.split(",")]
                src = os.path.join(here, bits[0])
                if not os.path.exists(src):
                    sys.exit(f"[movies] {mname}: {bits[0]} not found in the level folder")
                key = f"{spec} @{os.path.getmtime(src):.0f}"
            have = os.path.exists(os.path.join(MODS, "MOVIES", mname + ".AVI.IVF"))
            if have and stamps.get(mname) == key:
                log(f"  movie {mname}: up to date"); continue
            log(f"  movie {mname}: rendering ({spec}) ...")
            if spec.lower().startswith("card "):
                movietool.card(mname, bits[0], bits[1] if len(bits) > 1 else "", float(bits[2]) if len(bits) > 2 else 5)
            else:
                movietool.make(mname, src, float(bits[1]) if len(bits) > 1 else None)
            stamps[mname] = key
            json.dump(stamps, open(stamp_p, "w"), indent=1)
    movies = set()                 # own cinemas (movietool.py) used here: installed with the level
    chaps = dict(c["chapters"].items()) if c.has_section("chapters") else {}
    for cname, spec in chaps.items():
        key, box = zone("chapters", "chap", cname)
        parts_ = spec.split(";")[0].split()
        if re.fullmatch(r"[a-z]\d_\d{3}|self", parts_[0].lower()):
            card, rest = None, parts_
        else:
            card, rest = parts_[0].lower(), parts_[1:]
        if not rest:
            sys.exit(f"[chapters] {cname}: give a section, e.g.  {cname} = chapter6 t6_000 start")
        to = section if rest[0].lower() == "self" else rest[0].lower()
        target = f"{to} {rest[1] if len(rest) > 1 else 'start'}"
        act, arg = ("LoadEpisodeCinemaSection", f"{card} {target}") if card else ("LoadEpisodeSection", target)
        if card:
            movies.add(card)
        extra.append(dict(name=key, action=act, arg=arg, undo="", facing=(0.0, 1.0), word=0xFF008000, box=box))
        log(f"  chapter {cname}: {act} '{arg}' zone x {box[0]:.1f}..{box[3]:.1f} z {box[2]:.1f}..{box[5]:.1f}")
    # @lock: keycard door (EnableLock '<section> start', as V0_001's keycard gate; test, notes 3.3l-2).
    # Leads to [level] lock_to (default exit_to).
    if "lock" in markers:
        m = shift(markers["lock"])
        to = L.get("lock_to", exit_to).strip().lower()
        src = shift(markers["lock_from"]) if "lock_from" in markers else SPAWN
        fac = (src[0] - m[0], src[2] - m[2]) if math.hypot(src[0] - m[0], src[2] - m[2]) > 0.1 else None
        extra.append(dict(name="lock", action="EnableLock", arg=f"{to} start", undo="DisableLock", facing=fac,
                          box=(m[0] - 1.3, m[1] - 0.05, m[2] - 1.3, m[0] + 1.3, m[1] + 4.0, m[2] + 1.3)))
        log(f"  keycard door -> {to} at ({m[0]:.1f}, {m[1]:.1f}, {m[2]:.1f})")

    reach = max(max(abs(p[0]), abs(p[2])) for f in faces for p in f["pts"])
    sector = max(18.0, reach * 1.15 + 2.0)
    out_scn = os.path.join(MODS, section.upper() + ".SCN")
    out_col = os.path.join(MODS, section.upper() + ".COL")
    silent = L.getboolean("silent", True)
    lb.write_scn(TEMPLATE, faces, out_scn, sector=sector, nodes=nodes, env_from=VILLAGE_ENV,
                 strings={"a0_001 start": f"{exit_to} start"}, mute=(16, 18) if silent else (), log=log,
                 origin_box=True, triggers=trig, facing=facing, save=save, extra_triggers=extra,
                 extra_nodes=new_nodes, extra_sounds=new_sounds, extra_enemies=new_enemies)
    coltool_build(lb, col, out_col)
    note_files = []
    files = [(f"EXAMINE.{n}", b) for n, b in texts.items()] + [(f"OPEN.{n}", b) for n, b in open_texts.items()]
    for fname, b in files:              # same text for every language folder the game may read
        for lang in LANGS:
            p = os.path.join(MODS, lang, fname)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(b.get(lang, b.get("EN", next(iter(b.values())))) if isinstance(b, dict) else b)
            note_files.append(p)
    # [chapter_titles] N = TITLE | subtitle  -> <LANG>\CHAPTERS.TBL = the game's 5 lines (per language) + yours.
    # Line format (notes 3.3l-5): \x03TITLE|\x02subtitle, CRLF between lines. N may also replace 1-5.
    if c.has_section("chapter_titles") and len(c["chapter_titles"]):
        own_t = {}
        for k, v in c["chapter_titles"].items():
            if not k.strip().isdigit():
                sys.exit(f"[chapter_titles] {k}: use the chapter number, e.g. 6 = CHAPTER SIX | Taken again")
            title, _, sub = v.split(";")[0].partition("|")
            own_t[int(k)] = b"\x03" + title.strip().encode("latin-1") + b"|\x02" + sub.strip().encode("latin-1")
        for lang in LANGS:
            src = os.path.join(DUMP, lang, "CHAPTERS.TBL")
            lines = open(src, "rb").read().split(b"\r\n") if os.path.exists(src) else []
            for n in sorted(own_t):
                while len(lines) < n:
                    lines.append(b"\x03CHAPTER " + str(len(lines) + 1).encode() + b"|\x02")
                lines[n - 1] = own_t[n]
            p = os.path.join(MODS, lang, "CHAPTERS.TBL")
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(b"\r\n".join(lines)); note_files.append(p)
        log(f"chapter titles: {', '.join(str(n) for n in sorted(own_t))} -> CHAPTERS.TBL ({len(LANGS)} languages)")
    # [episodes] N = <cinema> <section>  -> CONFIG\VILLAGE.INI StartCinemaN / StartSectionN (5-9 are free)
    if c.has_section("episodes") and len(c["episodes"]):
        p = os.path.join(MODS, "CONFIG", "VILLAGE.INI")
        if not os.path.exists(p):
            shutil.copyfile(os.path.join(DUMP, "CONFIG", "VILLAGE.INI"), p)
        b = open(p, "rb").read()
        for k, v in c["episodes"].items():
            ws_ = v.split(";")[0].split()
            if len(ws_) < 2 or not k.strip().isdigit() or not re.fullmatch(r"[a-z]\d_\d{3}", ws_[1].lower()):
                sys.exit(f"[episodes] {k} = {v}: write  N = <cinema> <section>, e.g. 6 = chapter6 t6_000")
            cin, sec = ws_[:2]
            for key_, val in ((f"StartCinema{k.strip()}", cin), (f"StartSection{k.strip()}", sec)):
                if re.search(rb"^" + re.escape(key_.encode()) + rb"\s*=", b, re.M):
                    b = re.sub(rb"^(" + re.escape(key_.encode()) + rb"\s*=\s*)\S+", lambda m: m.group(1) + val.encode(), b, flags=re.M)
                else:
                    b = re.sub(rb"(\r\n\r\n; Survivor)", lambda m: f"\r\n{key_} = {val}".encode() + m.group(1), b, count=1)
        open(p, "wb").write(b); note_files.append(p)
        log(f"episodes {', '.join(c['episodes'].keys())} -> VILLAGE.INI")

    # environment colours
    if c.has_section("environment") and len(c["environment"]):
        args = [f"{k}={v}" for k, v in c["environment"].items()]
        d = lb._load(out_scn); base = envtool.records(d)[0]
        for a in args:
            k, v = a.split("=", 1)
            if k not in envtool.FIELDS:
                sys.exit(f"[environment] {k}: unknown, choose from {', '.join(envtool.FIELDS)}")
            envtool.put(d, base, k, v)
        open(out_scn, "wb").write(lb.lz10_encode(bytes(d)))
        log(f"environment: {len(args)} values set")

    # music (notes 3.3g-2): [level] music = number | track name | your.wav | none ; battle_music likewise
    music_files = []
    import musictool as mt
    def music_value(key, default):
        v = L.get(key, default).strip()
        if not v or v.lower() in ("none", "off", "silent"):
            return 0xFF
        if v.isdigit():
            return int(v)
        if v.lower().endswith(".wav"):
            src = v if os.path.isabs(v) else os.path.join(here, v)
            if not os.path.exists(src):
                src = os.path.join(ROOT, v)
            if not os.path.exists(src):
                sys.exit(f"[level] {key} = {v}: file not found (put it in the level folder)")
            slot = mt.free_slots(skip_section=section)[0]
            dst = os.path.join(MODS, "MUSIC", mt.track_name(slot) + ".FLAC")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            peak = None if L.get("music_normalize", "true").strip().lower() in ("false", "no", "0") else 0.98
            size, secs, ch = mt.wav_to_flac(src, dst, peak=peak)
            music_files.append(dst)
            log(f"  {key}: {os.path.basename(src)} -> MUSIC\\{os.path.basename(dst)} (slot {slot}, {secs:.0f} s,"
                f" {ch} ch, {size:,} bytes{', volume raised to the game level' if peak else ''})")
            return slot
        n = mt.track_number(v.upper().replace(".FLAC", ""))
        if n is None:
            sys.exit(f"[level] {key} = {v}: not a track (python musictool.py list)")
        return n
    mus, bat = music_value("music", "none"), music_value("battle_music", "29")
    d = lb._load(out_scn)
    cnt, off = struct.unpack_from("<2I", d, 20 * 4)
    if cnt:
        d[off + 8] = mus; d[off + 9] = bat
        open(out_scn, "wb").write(lb.lz10_encode(bytes(d)))
        log(f"music: {mt.track_name(mus) or 'none'} ({mus if mus != 0xFF else '-'}), battle: "
            f"{mt.track_name(bat) or 'none'}")

    # section INI
    ini = {"DrawDistance": "60", "DrawMaxSectors": "false", "Sky": "true", "Sun": "false", "Snow": "false",
           "LandColor": "27,27,26", "SkyColor0": "27,27,26", "SkyColor1": "27,27,26",
           "SkyColor2": "27,27,26", "SkyColor3": "27,27,26"}
    if c.has_section("ini"):
        ini.update(dict(c["ini"].items()))
    os.makedirs(os.path.join(MODS, "CONFIG"), exist_ok=True)
    with open(os.path.join(MODS, "CONFIG", section.upper() + ".INI"), "wb") as f:
        f.write("".join(f"{k} = {v}\r\n" for k, v in ini.items()).encode("latin-1"))

    changed = [out_scn, out_col, os.path.join(MODS, "CONFIG", section.upper() + ".INI")]
    changed += [os.path.join(MODS, "tex", s.upper() + ".PNG") for s in own.values()]
    changed += note_files + music_files
    for mv in sorted(movies):            # own movies from modsMOVIES (movietool.py); game movies need nothing
        own_mv = [os.path.join(MODS, "MOVIES", f) for f in sorted(os.listdir(os.path.join(MODS, "MOVIES")))
                  if f.upper().startswith(mv.upper() + ".AVI.")] if os.path.isdir(os.path.join(MODS, "MOVIES")) else []
        if own_mv:
            changed += own_mv; log(f"movie {mv.upper()}: " + ", ".join(os.path.basename(p) for p in own_mv))
        elif not os.path.exists(os.path.join(DUMP, "MOVIES", mv.upper() + ".AVI.IVF")):
            log(f"  WARNING: movie {mv} not found (add it to [movies], e.g.  {mv} = card CHAPTER SIX | subtitle);"
                " the level change still works")
    if own:
        changed.append(os.path.join(MODS, "tex", "SETTINGS.TSV"))

    # link another level's exit here
    link = L.get("link_from", "").strip().lower()
    if link:
        p = os.path.join(MODS, link.upper() + ".SCN")
        if not os.path.exists(p):
            sys.exit(f"link_from {link}: {p} not found")
        d = lb._load(p)
        hits = [m for m in re.finditer(rb"(?<![a-z0-9_])[a-z]\d_\d{3} start\x00", bytes(d))]
        if len(hits) != 1:
            log(f"  link_from {link}: found {len(hits)} exit strings, not changed")
        else:
            i = hits[0].start(); d[i:i + 6] = section.encode()
            open(p, "wb").write(lb.lz10_encode(bytes(d))); changed.append(p)
            log(f"{link} exit now leads to {section}")
    if L.getboolean("start_here", False):
        p = os.path.join(MODS, "CONFIG", "VILLAGE.INI")
        if not os.path.exists(p):
            shutil.copyfile(os.path.join(DUMP, "config", "village.ini") if os.path.exists(os.path.join(DUMP, "config", "village.ini")) else os.path.join(DUMP, "CONFIG", "VILLAGE.INI"), p)
        b = open(p, "rb").read()
        b = re.sub(rb"(StartSection0\s*=\s*)\S+", lambda m: m.group(1) + section.encode(), b)
        open(p, "wb").write(b); changed.append(p)
        log(f"New Game starts in {section}")

    # previews
    prev = os.path.join(here, "preview"); os.makedirs(prev, exist_ok=True)
    import scn2obj
    _f = scn2obj.find_png
    scn2obj.find_png = lambda root, name: (_f(MODS, name) or _f(root, name))
    faces = [dict(f, attr=f["attr"][0]) for f in faces]    # previews want the first material word only
    try:
        scnkit.draw_top(faces, os.path.join(prev, "top.png"), DUMP)
        cx, cz = (lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2
        size = max(hi[0] - lo[0], hi[2] - lo[2])
        scnkit.draw_view(faces, os.path.join(prev, "view_overview.png"), (cx, hi[1] + size * 0.6, cz - size * 0.9), (cx, lo[1], cz), DUMP, 60, 1100, 700)
        scnkit.draw_view(faces, os.path.join(prev, "view_spawn.png"), (SPAWN[0], SPAWN[1] + 2.2, SPAWN[2]), (SPAWN[0], SPAWN[1] + 1.5, SPAWN[2] + 10), DUMP, 75, 960, 540)
    except Exception as e:
        log(f"  previews skipped: {e}")
    scn2obj.find_png = _f

    # install
    if L.getboolean("install", True):
        for p in changed:                                    # files first, then the index of what is really there
            dst = os.path.join(GAME, os.path.relpath(p, MODS))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(p, dst)
        subprocess.run([sys.executable, os.path.join(TOOLS, "index_tool.py"), "update",
                        os.path.join(DUMP, "~INDEX"), MODS, os.path.join(MODS, "~INDEX"), "--game", GAME],
                       check=True, stdout=subprocess.DEVNULL)
        shutil.copyfile(os.path.join(MODS, "~INDEX"), os.path.join(GAME, "~INDEX"))
        ev_rel = os.path.join(EV_GAME, section.upper() + ".TXT")
        ev_src, ev_dst = os.path.join(EV_DIR, section.upper() + ".TXT"), os.path.join(GAME, ev_rel)
        if events_txt:                                       # runtime events: outside mods\ (never in ~INDEX)
            os.makedirs(EV_DIR, exist_ok=True); os.makedirs(os.path.dirname(ev_dst), exist_ok=True)
            for p_ in (ev_src, ev_dst):
                with open(p_, "w", encoding="utf-8", newline="\r\n") as f:
                    f.write(events_txt)
        else:                                                # no [events] (any more): no stale file
            for p_ in (ev_src, ev_dst):
                if os.path.exists(p_):
                    os.remove(p_)
        log("installed: " + ", ".join(os.path.relpath(p, MODS) for p in changed) + (f", {ev_rel}" if events_txt else "") + ", ~INDEX")
        os.makedirs(MAN_DIR, exist_ok=True)                  # what this level installed (for remove)
        with open(os.path.join(MAN_DIR, section.upper() + ".txt"), "w", encoding="utf-8") as f:
            f.write("".join(os.path.relpath(p, MODS) + "\n" for p in changed) + (ev_rel + "\n" if events_txt else ""))
        rt_used = sorted({e["action"] for e in extra if e.get("action") in RUNTIME_ACTIONS})
        if rt_used:
            st = runtime_status(GAME)
            if st is None:
                log("  WARNING: this level uses runtime features (" + ", ".join(rt_used) + ") but the game folder has no"
                    " D2ModKit Runtime: they do nothing in game.  python d2mod.py runtime install")
            elif st == "other":
                log("  WARNING: the game folder has an avrt.dll that is not the D2ModKit Runtime: runtime features ("
                    + ", ".join(rt_used) + ") may do nothing")
        if "--reload" in sys.argv:
            reload_game()
    nf = stats["faces"]
    log(f"done: {nf} faces{'  (WARNING: the DS budget is ~2,048 per frame incl. enemies; keep it lower)' if nf > 1500 else ''},"
        f" {len(col)} collision polygons, visibility radius {sector:.1f}, previews in {os.path.relpath(prev, ROOT)}")
    log(f"restart the game; reach it via {'New Game' if L.getboolean('start_here', False) else (link or 'StartSection0 / a linked exit')}")

# Script actions that only exist while the D2ModKit Runtime (public avrt.dll) or the private devhook is loaded.
RUNTIME_ACTIONS = {"KeyDoor", "FlagDoor", "RandomDoor", "SetFlag", "ClearFlag", "CameraFov", "CameraRoll", "CameraHeight",
                   "Warp", "Turn", "Sway", "Shake", "Gravity", "Flip", "Unflip", "Probe", "Event", "Message"}

def runtime_status(game):
    """None = no avrt.dll, 'runtime' = D2ModKit Runtime, 'devhook' = the private dev hook, 'other' = something else."""
    p = os.path.join(game, "avrt.dll")
    if not os.path.exists(p):
        return None
    b = open(p, "rb").read()
    return "runtime" if b"D2ModKit Runtime" in b else "devhook" if b"devhook for Dementium II" in b else "other"

def reload_game():
    """Hot reload: the runtime (or devhook) runs commands written to its commands.txt while the game is running."""
    st = runtime_status(GAME)
    if st == "runtime":
        p = os.path.join(GAME, "D2Runtime", "commands.txt")
    elif st == "devhook":
        p = os.path.join(ROOT, "devhook", "commands.txt")
    else:
        log("  --reload: no runtime in the game folder (python d2mod.py runtime install), restart the game instead"); return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write("reload\n")
    log("  --reload: sent 'reload' to the running game (only works for files the game knew at startup; a NEW level"
        " or new textures/texts still need a restart)")

def _inside_xz(pts, x, z):
    s = 0
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        cr = (b[0] - a[0]) * (z - a[2]) - (b[2] - a[2]) * (x - a[0])
        if abs(cr) > 1e-9:
            if s == 0: s = 1 if cr > 0 else -1
            elif (cr > 0) != (s > 0): return False
    return True

def coltool_build(lb, col, out):
    lb.coltool.build_faces(col, out)

# ------------------------------------------------------------------ parts export
def find_level(name):
    for cand in (name, name + ".scn", name + ".SCN"):
        for root in (ROOT, DUMP):
            for n in (cand, cand.lower(), cand.upper()):
                p = os.path.join(root, n)
                if os.path.isfile(p):
                    return p
    sys.exit(f"level {name!r} not found in output_files")

def parts(name, only_set=None):
    import scnkit
    path = find_level(name)
    lv = scnkit.read(path)
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    seen, faces = set(), []
    for f in lv["faces"]:
        if only_set is not None and f["set"] != only_set:
            continue
        key = (f["tex"], tuple(sorted(tuple(round(c, 3) for c in p) for p in f["pts"])))
        if key in seen:
            continue
        seen.add(key); faces.append(f)
    # connected pieces = Blender objects
    parent = list(range(len(faces)))
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    first = {}
    for i, f in enumerate(faces):
        for p in f["pts"]:
            k = tuple(round(c * 8) for c in p)
            if k in first:
                a, b = find(i), find(first[k])
                if a != b: parent[a] = b
            else:
                first[k] = i
    groups = {}
    for i in range(len(faces)):
        groups.setdefault(find(i), []).append(i)
    out_dir = os.path.join(BL, "parts"); os.makedirs(out_dir, exist_ok=True)
    obj_p, mtl_p = os.path.join(out_dir, stem + ".obj"), os.path.join(out_dir, stem + ".mtl")
    mats = {}
    for f in faces:
        attr = lv["mats"][f["mat"]]["attr"]
        two = bool(attr[0] & 0x40); alpha = (attr[0] >> 16) & 31
        name = f["tex"] + ("_2s" if two else "") + (f"_a{alpha}" if alpha < 31 else "")
        f["mname"] = name; mats[name] = f["tex"]
    with open(mtl_p, "w", encoding="utf-8") as m:
        for name, tex in sorted(mats.items()):
            png = find_png(tex)
            m.write(f"newmtl {name}\nKd 0.8 0.8 0.8\n" + (f"map_Kd {png.replace(os.sep, '/')}\n" if png else "") + "\n")
    names = Counter()
    with open(obj_p, "w", encoding="utf-8") as o:
        o.write(f"# {stem} exported by blender_level.py parts: one object per connected piece\nmtllib {stem}.mtl\n")
        vi = 1
        for g, idx in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            tex = Counter(faces[i]["tex"] for i in idx).most_common(1)[0][0]
            names[tex] += 1
            o.write(f"o {stem}_{tex}_{names[tex]:02d}\n")
            cur = None
            for i in idx:
                f = faces[i]
                w, h = tex_size(f["tex"])
                for p in f["pts"]:
                    o.write(f"v {p[0]:.5f} {p[1]:.5f} {p[2]:.5f}\n")
                for s, t in f["uv"]:
                    o.write(f"vt {s / w:.5f} {1 - t / h:.5f}\n")
                if f["mname"] != cur:
                    cur = f["mname"]; o.write(f"usemtl {cur}\n")
                n = len(f["pts"])
                o.write("f " + " ".join(f"{vi + k}/{vi + k}" for k in range(n)) + "\n"); vi += n
    nsets = lv["sets"]
    note = "" if nsets == 1 or only_set is not None else f" (level has {nsets} geometry sets, merged; --set N for one)"
    log(f"{os.path.relpath(obj_p, ROOT)}: {len(faces)} faces in {len(groups)} objects, {len(mats)} materials{note}")
    log("Blender: File > Import > Wavefront (.obj), Forward -Z, Up Y. Copy the pieces you want into your level.")

# ------------------------------------------------------------------ new
CFG = """; Level settings for d2mod.py build {name}
[level]
section    = {section}      ; new section name: letter digit _ three digits (t3_000, t4_000 ...)
obj        = {name}.obj      ; your Blender export, in this folder
exit_to    = t0_000          ; where the exit portal (@exit) leads
link_from  =                 ; e.g. t2_000: that level's exit then leads here
start_here = true            ; New Game starts in this level
silent     = true            ; no hell machine / speaker sound
music      = none            ; none | a number / track name (python musictool.py list) | your.wav in this folder
battle_music = 29            ; 29 = the game's random battle music, none = silence
install    = true            ; copy into the game folder + update ~INDEX

[environment]                ; fog / light colours (0-31 per channel), see notes 3.3k
fog          = 27,27,26
ambient      = 11,12,14
hw_ambient   = 22,24,25
fog_near     = 0
fog_far      = 50
near_density = 0.2
far_density  = 1.0
fl_light0    = 27,27,26
fl_ambient   = 11,12,14

[ini]                        ; copied into CONFIG\\{SECTION}.INI
Sky          = true
Snow         = true
SnowParticles = 250
DrawDistance = 60
SkyColor0    = 27,27,26
SkyColor1    = 27,27,26
SkyColor2    = 27,27,26
SkyColor3    = 27,27,26
LandColor    = 27,27,26
"""

BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"

def _free_text_number():
    """Smallest 9xx not used by any installed EXAMINE.9xx / OPEN.9xx (note and locked-door texts)."""
    used = set()
    for lang in LANGS:
        p = os.path.join(MODS, lang)
        if os.path.isdir(p):
            used.update(f.split(".")[1] for f in os.listdir(p) if re.fullmatch(r"(?i)(examine|open)\.9\d\d", f))
    return next(f"{i}" for i in range(902, 1000) if f"{i}" not in used)

ITEMS_CFG = """
[items]                      ; pickups: <name> = <kind>, plus a marker object @<name> on the floor in Blender
                             ; weapons: revolver shotgun rifle flamethrower nailgun buzzsaw sledgehammer relic
                             ;          flashlight shank dynamite (dynamite gives 255 sticks: prefer dynamite_ammo)
                             ; items:   pills healthpack antidote adrenaline revolver_ammo rifle_ammo nails
                             ;          shells aerosol dynamite_ammo
                             ; postcard: readable, kept in the inventory; text from <name>.txt
                             ; optional ", 90" after the kind turns the model 90 degrees
gun1   = revolver
ammo1  = revolver_ammo
pills1 = pills
card1  = postcard
"""

def new(name, section):
    """A complete example level: every confirmed feature placed with a stand-in model (2026-12-13)."""
    d = os.path.join(BL, name)
    if os.path.exists(os.path.join(d, "level.cfg")):
        sys.exit(f"{d} already exists")
    os.makedirs(d, exist_ok=True)
    num = _free_text_number()
    open(os.path.join(d, "level.cfg"), "w", encoding="utf-8").write(
        CFG.format(name=name, section=section, SECTION=section.upper()).replace("exit_to    = t0_000 ", f"exit_to    = {fallback_section()} ") + ITEMS_CFG)
    texts = {
        f"note_{num}.txt": f"*{name}* - a note on the table.\n\nEdit note_{num}.txt to change this text.\n"
                           "Stars around a word *highlight* it.\n",
        f"locked_{num}.txt": "The door is chained shut.\nEdit locked_" + num + ".txt for your own message.\n",
        "card1.txt": "It's a postcard. It reads:\n\n\"Edit card1.txt to write your own postcard. - You.\"\n",
    }
    for fn, t in texts.items():
        open(os.path.join(d, fn), "w", encoding="utf-8").write(t)
    mats = ["snow01", "wood_06", "mirror01", "door_01", "door_04", "elevptcl", "elevqrtr", "paper_01"]
    with open(os.path.join(d, f"{name}.mtl"), "w") as m:
        for t in mats:
            m.write(f"newmtl {t}\nKd 0.8 0.8 0.8\nmap_Kd {find_png(t).replace(os.sep, '/')}\n\n")
        m.write("newmtl marker\nKd 1 0 1\n\nnewmtl ref\nKd 0.2 0.6 1\n")
    AX = {"+x": ((0, 0, -1), (0, 1, 0)), "-x": ((0, 0, 1), (0, 1, 0)), "+z": ((1, 0, 0), (0, 1, 0)),
          "-z": ((-1, 0, 0), (0, 1, 0)), "+y": ((1, 0, 0), (0, 0, -1)), "-y": ((1, 0, 0), (0, 0, 1))}
    o = open(os.path.join(d, f"{name}.obj"), "w")
    o.write(f"mtllib {name}.mtl\n")
    cnt = {"v": 0, "vt": 0}
    def quad(c, u, v, hu, hv, mat, fit, tile=2.0):
        """quad centred on c, half sizes hu/hv along unit axes u/v (u x v = outward normal)"""
        pts = [tuple(c[i] + su * hu * u[i] + sv * hv * v[i] for i in range(3)) for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        uu, vv = (1.0, 1.0) if fit else (2 * hu / tile, 2 * hv / tile)
        o.write(f"usemtl {mat}\n" + "".join(f"v {x:.4f} {y:.4f} {z:.4f}\n" for x, y, z in pts))
        o.write("".join(f"vt {a:.4f} {b:.4f}\n" for a, b in ((0, 0), (uu, 0), (uu, vv), (0, vv))))
        b, t = cnt["v"], cnt["vt"]; cnt["v"] += 4; cnt["vt"] += 4
        o.write("f " + " ".join(f"{b + k}/{t + k}" for k in (1, 2, 3, 4)) + "\n")
    def box(obj, x0, x1, y0, y1, z0, z1, mat, faces="+x -x +y -y +z -z", per=None, fit=()):
        o.write(f"o {obj}\n")
        c = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2); h = ((x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2)
        for f in faces.split():
            u, v = AX[f]
            ax = "xyz".index(f[1]); sg = 1 if f[0] == "+" else -1
            fc = list(c); fc[ax] += sg * h[ax]
            hu = sum(abs(u[i]) * h[i] for i in range(3)); hv = sum(abs(v[i]) * h[i] for i in range(3))
            quad(fc, u, v, hu, hv, (per or {}).get(f, mat), f in fit)
    def marker(obj, x, y, z):
        box(obj, x - 0.3, x + 0.3, y, y + 0.6, z - 0.3, z + 0.3, "marker")
    # ground 24 x 32 (x -12..12, z -6..26), 2-unit quads
    o.write("o ground\n")
    for j in range(16):
        for i in range(12):
            quad((-11 + 2 * i, 0, -5 + 2 * j), (1, 0, 0), (0, 0, -1), 1, 1, "snow01", False)
    box("ref_player", -0.3, 0.3, 0, 1.8, -0.3, 0.3, "ref")
    marker("@pk_shank", 1.5, 0, 2.0)                                        # the shank, off the spawn
    # note on a table
    box("note_table", 2.5, 3.5, 0, 0.9, 3.0, 3.7, "wood_06")
    box("note_paper_nocol", 2.65, 3.35, 0.9, 0.92, 3.1, 3.6, "paper_01", faces="+y", fit=("+y",))
    marker(f"@note_{num}", 3.0, 0, 2.2)
    # save point: mirror stand-in + spot in front of it
    box("save_mirror", -4.7, -3.3, 0, 2.4, 4.0, 4.15, "wood_06", per={"-z": "mirror01"}, fit=("-z",))
    marker("@save", -4.0, 0, 3.2)
    # pickups ([items] in level.cfg)
    marker("@gun1", 4.5, 0, 7.0); marker("@ammo1", 5.5, 0, 8.5); marker("@pills1", 6.5, 0, 7.0)
    marker("@card1", -4.5, 0, 8.5)
    # locked door (message from locked_<num>.txt)
    box("locked_door", -8.2, -8.0, 0, 3.4, 12.2, 13.8, "wood_06", per={"+x": "door_01"}, fit=("+x",))
    marker(f"@locked_{num}", -7.0, 0, 13.0)
    # tower with a ladder (left) and an elevator (right); a/b = bottom/top, *_from = side used from
    box("tower", -3, 3, 0, 4, 18, 21, "wood_06", faces="+x -x +y +z -z", per={"+y": "elevqrtr"})
    box("ladder_rungs_nocol", -2.2, -0.8, 0, 4, 17.95, 17.97, "door_04", faces="-z", fit=("-z",))
    box("lift_plate_nocol", 0.7, 2.3, 0, 0.03, 15.7, 17.3, "elevptcl", faces="+y", fit=("+y",))
    box("lift_plate_top_nocol", 0.7, 2.3, 4.0, 4.03, 18.7, 20.3, "elevptcl", faces="+y", fit=("+y",))
    marker("@ladder_1a", -1.5, 0, 17.0); marker("@ladder_1b", -1.5, 4, 19.5); marker("@ladder_1b_from", -1.5, 4, 20.8)
    marker("@lift_1a", 1.5, 0, 16.5); marker("@lift_1b", 1.5, 4, 19.5); marker("@lift_1b_from", 1.5, 4, 20.8)
    # exit portal
    marker("@exit", 8.0, 0, 22.0)
    o.close()
    log(f"created {os.path.relpath(d, ROOT)}: level.cfg, {name}.obj/.mtl, note_{num}.txt, locked_{num}.txt, card1.txt")
    make_blend(d, name)
    log(f"next: python d2mod.py build {name}")

def make_blend(d, name):
    """Import <name>.obj into a fresh .blend (Forward -Z, Up Y), markers drawn as wireframe."""
    exe = KIT.get("blender") or BLENDER
    if not os.path.exists(exe):
        log("  (Blender not found: open the OBJ in Blender yourself)"); return
    obj = os.path.join(d, f"{name}.obj").replace("\\", "/"); out = os.path.join(d, f"{name}.blend").replace("\\", "/")
    script = ("import bpy\n"
              "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
              f"bpy.ops.wm.obj_import(filepath=r'{obj}', forward_axis='NEGATIVE_Z', up_axis='Y')\n"
              "for ob in bpy.data.objects:\n"
              "    if ob.name.startswith('@') or ob.name.startswith('ref'):\n"
              "        ob.display_type = 'WIRE'\n"
              # pivot of every object at its own centre (import puts them all at the world origin, so
              # scaling/rotating a door would swing it around the spawn); the OBJ export bakes it back
              "    ob.select_set(True)\n"
              "    bpy.context.view_layer.objects.active = ob\n"
              "bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')\n"
              "bpy.ops.object.select_all(action='DESELECT')\n"
              f"bpy.ops.wm.save_as_mainfile(filepath=r'{out}')\n")
    r = subprocess.run([exe, "-b", "--factory-startup", "--disable-autoexec", "--python-expr", script], capture_output=True, text=True)
    if os.path.exists(out):
        log(f"  {name}.blend made (open it in Blender; export OBJ with Forward -Z, Up Y over {name}.obj)")
    else:
        log("  .blend not made: " + (r.stderr or r.stdout)[-400:])

# ------------------------------------------------------------------ remove a level
EXIT_RE = rb"(?<![a-z0-9_])([a-z]\d_\d{3}) start\x00"

def fallback_section():
    """Where exits / New Game go when nothing else is known: t0_000 if that custom level exists (dev space),
    else the game's original StartSection0 (p0_000)."""
    if os.path.exists(os.path.join(GAME, "T0_000.SCN")):     # installed, not only built (built-only = crash, 2026-12-23)
        return "t0_000"
    for p in (os.path.join(DUMP, "CONFIG", "VILLAGE.INI"), os.path.join(DUMP, "config", "village.ini")):
        if os.path.exists(p):
            m = re.search(rb"StartSection0\s*=\s*(\S+)", open(p, "rb").read())
            if m:
                return m.group(1).decode().lower()
    return "p0_000"

def remove(section):
    """Uninstall a built level: its SCN/COL/INI, the own textures only it uses (+ SETTINGS.TSV rows),
    re-link levels whose exit led into it to where it led, fix StartSection0, rebuild ~INDEX.
    Source files (levels\\<folder>) are left alone."""
    import glob, levelbuild as lb, scnkit
    section = section.lower(); S = section.upper()
    scn = os.path.join(MODS, S + ".SCN")
    if not os.path.exists(scn):
        sys.exit(f"{scn} not found: nothing to remove")
    if section in ("a0_000", "p0_000", "v0_000") or os.path.exists(os.path.join(DUMP, section + ".scn")) \
            and not section.startswith("t"):
        sys.exit(f"{section} is (a mod of) an original level: delete its loose files by hand if you mean it")
    d = bytes(lb._load(scn))
    m = re.findall(EXIT_RE, d)
    target = m[0].decode() if len(m) == 1 else fallback_section()
    mine = {x["tex"] for x in scnkit.read(scn)["mats"]}
    others = set()
    for p in glob.glob(os.path.join(MODS, "*.SCN")):
        if os.path.basename(p).upper() != S + ".SCN":
            try: others |= {x["tex"] for x in scnkit.read(p)["mats"]}
            except Exception: pass
    own = sorted(t for t in mine - others
                 if not os.path.exists(os.path.join(DUMP, "tex", t.upper() + ".PNG"))
                 and not os.path.exists(os.path.join(DUMP, "tex", t + ".png"))
                 and os.path.exists(os.path.join(MODS, "tex", t.upper() + ".PNG")))
    gone = [S + ".SCN", S + ".COL", os.path.join("CONFIG", S + ".INI")] + [os.path.join("tex", t.upper() + ".PNG") for t in own]
    man = os.path.join(MAN_DIR, S + ".txt")                   # texts / music this level installed (build manifest)
    if os.path.exists(man):
        for l in open(man, encoding="utf-8"):
            rel = l.strip()
            if not rel or rel in gone or rel.upper().endswith((".SCN", ".COL", ".INI")) or rel.lower().startswith("tex" + os.sep):
                continue
            if os.path.isabs(rel) or os.path.splitdrive(rel)[0] or ".." in re.split(r"[\\/]", rel):
                log(f"  skipped a strange line in {os.path.basename(man)}: {rel!r} (not inside the game folder)"); continue
            gone.append(rel)
        os.remove(man)
    changed = []
    # levels whose exit led here now lead where this one led
    linked = []
    for p in glob.glob(os.path.join(MODS, "*.SCN")):
        if os.path.basename(p).upper() == S + ".SCN":
            continue
        b = lb._load(p)
        hits = [h for h in re.finditer(EXIT_RE, bytes(b)) if h.group(1).decode() == section]
        for h in hits:
            b[h.start():h.start() + 6] = target.encode()
        if hits:
            open(p, "wb").write(lb.lz10_encode(bytes(b))); changed.append(os.path.basename(p))
            linked.append(os.path.basename(p)[:-4].lower())
            log(f"{os.path.basename(p)[:-4].lower()} exit: {section} -> {target}")
    # New Game start
    vi = os.path.join(MODS, "CONFIG", "VILLAGE.INI")
    if os.path.exists(vi):
        b = open(vi, "rb").read()
        mm = re.search(rb"StartSection0\s*=\s*(\S+)", b)
        if mm and mm.group(1).decode().lower() == section:
            new = (linked[0] if linked else fallback_section()).encode()
            b = b[:mm.start(1)] + new + b[mm.end(1):]
            open(vi, "wb").write(b); changed.append(os.path.join("CONFIG", "VILLAGE.INI"))
            log(f"New Game start: {section} -> {new.decode()}")
    # SETTINGS.TSV rows of the removed textures
    st = os.path.join(MODS, "tex", "SETTINGS.TSV")
    if own and os.path.exists(st):
        raw = open(st, "rb").read().decode("latin-1"); nl = "\r\n" if "\r\n" in raw else "\n"
        lines = [l for l in raw.split(nl) if l and l.split("\t")[0] not in own]
        open(st, "wb").write((nl.join(lines) + nl).encode("latin-1")); changed.append(os.path.join("tex", "SETTINGS.TSV"))
    # delete from mods\ and the game folder (+ the compiled [events] copy in the kit)
    ev_src = os.path.join(EV_DIR, S + ".TXT")
    if os.path.exists(ev_src):
        os.remove(ev_src)
    gone.append(os.path.join(EV_GAME, S + ".TXT"))
    n = 0
    for rel in gone:
        for root in (MODS, GAME):
            p = os.path.join(root, rel)
            if os.path.exists(p):
                os.remove(p); n += 1
    for rel in changed:
        shutil.copyfile(os.path.join(MODS, rel), os.path.join(GAME, rel))
    subprocess.run([sys.executable, os.path.join(TOOLS, "index_tool.py"), "update", os.path.join(DUMP, "~INDEX"),
                    MODS, os.path.join(MODS, "~INDEX"), "--game", GAME], check=True, stdout=subprocess.DEVNULL)
    shutil.copyfile(os.path.join(MODS, "~INDEX"), os.path.join(GAME, "~INDEX"))
    log(f"removed {section}: {n} files deleted ({len(own)} own textures), updated {', '.join(changed + ['~INDEX'])}")
    log("source files in levels\\ were kept")

# ------------------------------------------------------------------ trace the level chain
def chain():
    """Follow New Game start -> exit -> exit ... through the installed sections and check each portal
    (glow node) stands on a floor polygon of the section's collision."""
    import glob, struct, levelbuild as lb, scn2obj, coltool
    def node_pos(d, name):
        n, o = struct.unpack_from("<2I", d, 0)
        for i in range(n):
            r = o + 48 * i
            if scn2obj.tex_name(*struct.unpack_from("<2I", d, r)) == name:
                return tuple(v / 4096 for v in struct.unpack_from("<3i", d, r + 0x20))
    def floor_under(colpath, p):
        best = None
        for typ, pts in coltool.read_polys(coltool.load(colpath)):
            if len(pts) < 3 or not _inside_xz(pts, p[0], p[2]) or nrm(pts)[1] < 0.5:
                continue
            y = sum(q[1] for q in pts) / len(pts)
            if y <= p[1] + 0.6 and (best is None or y > best):
                best = y
        return best
    vi = os.path.join(GAME, "CONFIG", "VILLAGE.INI")
    start = re.search(rb"StartSection0\s*=\s*(\S+)", open(vi, "rb").read()).group(1).decode().lower() \
        if os.path.exists(vi) else "p0_000"
    log(f"New Game -> {start}")
    seen, cur = [], start
    while cur and cur not in seen:
        seen.append(cur)
        scn = os.path.join(GAME, cur.upper() + ".SCN")
        if not os.path.exists(scn):
            log(f"  {cur}: original level (not a loose file) - chain leaves the mods here"); return
        d = bytes(lb._load(scn))
        exits = [m.decode() for m in re.findall(EXIT_RE, d)]
        # the exit works inside the 'door' trigger box (header word 15, notes 3.3l), not at the portal model
        col = os.path.join(GAME, cur.upper() + ".COL")
        g = node_pos(d, "glow")
        portal = f"portal model at ({g[0]:.1f}, {g[1]:.1f}, {g[2]:.1f})" if g else "no glow node"
        _, trig = lb.read_triggers(bytearray(d))
        if "door" not in trig:
            state = f"NO door trigger; {portal}"
        else:
            b = trig["door"][2]
            c = ((b[0] + b[3]) / 2, b[4], (b[2] + b[5]) / 2)
            fy = floor_under(col, c) if os.path.exists(col) else None
            reach = fy is not None and fy > b[1] - 2.0      # A0: box bottom 1.1 above the floor
            spot = f"exit trigger x {b[0]:.1f}..{b[3]:.1f}, y {b[1]:.1f}..{b[4]:.1f}, z {b[2]:.1f}..{b[5]:.1f}"
            state = ("OK: " if reach else "UNREACHABLE: ") + spot + (f" (floor {fy:.2f})" if fy is not None else " (no floor)") + f"; {portal}"
        log(f"  {cur}: exit -> {', '.join(exits) or 'none'};  {state}")
        cur = exits[0] if len(exits) == 1 else None
    if cur in seen:
        log(f"  ... back to {cur}: closed loop of {len(seen)} levels")

# ------------------------------------------------------------------ texture catalogue
def textures():
    """levels\\textures.html: every usable texture with name, size, transparency, levels using it."""
    import glob, html, struct, scn2obj
    from PIL import Image
    used = {}
    for p in sorted(glob.glob(os.path.join(DUMP, "*.scn")) + glob.glob(os.path.join(DUMP, "*.SCN"))):
        try:
            import levelbuild as lb
            d = lb._load(p)
            _, count = struct.unpack_from("<2I", d, 0xC0)
            for i in range(min(count, 512)):
                t = scn2obj.tex_name(*struct.unpack_from("<2I", d, 0xC8 + 24 * i))[:-4]
                used.setdefault(t, set()).add(os.path.splitext(os.path.basename(p))[0].lower())
        except Exception:
            pass
    entries = []
    for group, folder, pick in (("Dementium II", os.path.join(DUMP, "tex"), lambda s: True),
                                ("Dementium 1 (The Ward) + own", os.path.join(MODS, "tex"), lambda s: True)):
        for p in sorted(glob.glob(os.path.join(folder, "*.png")) + glob.glob(os.path.join(folder, "*.PNG"))):
            stem = os.path.splitext(os.path.basename(p))[0].lower()
            if group.startswith("Dementium 1") and os.path.exists(os.path.join(DUMP, "tex", stem + ".png")) \
                    or group.startswith("Dementium 1") and os.path.exists(os.path.join(DUMP, "tex", stem.upper() + ".PNG")):
                continue
            im = Image.open(p)
            alpha = im.mode in ("RGBA", "LA", "P") and im.convert("RGBA").getchannel("A").getextrema()[0] < 128
            entries.append((group, stem, p, im.size, alpha, sorted(used.get(stem, ()))))
    seen, uniq = set(), []
    for e in entries:
        if e[1] not in seen:
            seen.add(e[1]); uniq.append(e)
    cards = []
    for group, stem, p, (w, h), alpha, lv in uniq:
        url = "file:///" + os.path.abspath(p).replace(os.sep, "/").replace(" ", "%20")
        levels = ", ".join(lv[:6]) + (f" +{len(lv) - 6}" if len(lv) > 6 else "") if lv else "not in any level"
        cards.append(f'<figure data-k="{html.escape(stem + " " + " ".join(lv) + " " + group.lower())}" data-g="{"d2" if group.startswith("Dementium II") else "d1"}">'
                     f'<div class="img{" alpha" if alpha else ""}"><img loading="lazy" src="{url}" alt=""></div>'
                     f'<figcaption><b>{stem}</b><span>{w}×{h}{" · transparent" if alpha else ""}</span>'
                     f'<small>{html.escape(levels)}</small></figcaption></figure>')
    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>Dementium textures</title>
<style>
body{{background:#141416;color:#ddd;font:13px system-ui,sans-serif;margin:0}}
header{{position:sticky;top:0;background:#1d1d21;padding:12px 16px;display:flex;gap:12px;align-items:center;border-bottom:1px solid #333;z-index:1}}
input{{flex:1;max-width:420px;padding:7px 10px;background:#0e0e10;color:#eee;border:1px solid #444;border-radius:6px}}
select{{padding:6px;background:#0e0e10;color:#eee;border:1px solid #444;border-radius:6px}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px;padding:16px}}
figure{{margin:0;background:#1d1d21;border-radius:6px;overflow:hidden;cursor:pointer}}
.img{{aspect-ratio:1;display:flex;align-items:center;justify-content:center;background:#0c0c0e}}
.img.alpha{{background:repeating-conic-gradient(#333 0 25%,#222 0 50%) 0 0/16px 16px}}
img{{max-width:100%;max-height:100%;image-rendering:pixelated}}
figcaption{{padding:6px 8px;display:flex;flex-direction:column;gap:2px}}
figcaption b{{font-family:ui-monospace,monospace;color:#fff}} span{{color:#999}} small{{color:#777}}
#n{{color:#999}}
</style></head><body><header><b>Dementium textures</b>
<input id="q" placeholder="search: name or level (wall, snow, blood, v0_000 ...)" autofocus>
<select id="g"><option value="">all</option><option value="d2">Dementium II</option><option value="d1">D1 + own</option></select>
<span id="n"></span><span style="color:#777">click = copy name</span></header><main>
{''.join(cards)}
</main><script>
const q=document.getElementById('q'),g=document.getElementById('g'),n=document.getElementById('n'),f=[...document.querySelectorAll('figure')];
function run(){{const t=q.value.toLowerCase().trim().split(/\\s+/).filter(Boolean);let k=0;
for(const e of f){{const ok=(!g.value||e.dataset.g==g.value)&&t.every(w=>e.dataset.k.includes(w));e.style.display=ok?'':'none';k+=ok}}n.textContent=k+' textures'}}
q.oninput=g.onchange=run;run();
f.forEach(e=>e.onclick=()=>{{navigator.clipboard&&navigator.clipboard.writeText(e.querySelector('b').textContent)}});
</script></body></html>"""
    out = os.path.join(BL, "textures.html")
    open(out, "w", encoding="utf-8").write(page)
    log(f"{os.path.relpath(out, ROOT)}: {len(uniq)} textures (open it in your browser)")

def main():
    a = sys.argv[1:]
    if a[:1] == ["textures"]:
        textures(); return
    if a[:1] == ["chain"]:
        chain(); return
    if a[:1] == ["remove"] and len(a) == 2:
        remove(a[1]); return
    if not a or a[0] not in ("new", "parts", "build"):
        print(__doc__); return
    if a[0] == "new":
        sec = a[a.index("--section") + 1] if "--section" in a else "t3_000"
        new(a[1], sec)
    elif a[0] == "parts":
        parts(a[1], int(a[a.index("--set") + 1]) if "--set" in a else None)
    else:
        build(a[1])

if __name__ == "__main__":
    main()
