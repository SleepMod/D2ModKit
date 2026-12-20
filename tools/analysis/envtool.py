r"""envtool.py - read / patch the 88-byte environment record(s) of a section (header words 22/23).

    python tools\analysis\envtool.py show X.SCN
    python tools\analysis\envtool.py set  X.SCN out.SCN [--rec N] field=value ...

Fields (offsets inside the record; names follow the in-game debug menu, see notes 3.3k):
    colours  r,g,b  (DS 0-31 each, stored RGB15)
    dist     float  (world units, 20.12 fixed s32)
    density  float  (0.0-1.0, stored *4096 as u16)
    int      plain u16
Unknown slots keep their offset as name (e.g. u20, c26, c42).
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # tools\
import levelbuild as lb
from obj2scn import lz10_encode

FIELDS = {  # name: (offset, kind); confirmed against the debug menu 2026-12-11 unless marked ?
    "u20": (20, "int"),           # ? not shown in the menu (32 in village/A0, 0 or 8 in P0)
    "ambient": (22, "rgb"),
    "c24": (24, "rgb"),           # ? not shown in the menu (likely the normal Light0)
    "fog": (26, "rgb"),
    "fog_near": (28, "dist"),     "fog_far": (32, "dist"),
    "near_density": (36, "density"), "far_density": (38, "density"),
    "fl_intensity": (40, "int32"),  # s32 (the menu printed +40..43 as one number)
    "fl_light0": (44, "rgb"),     "fl_ambient": (46, "rgb"),
    "fl_fog_near": (48, "dist"),  "fl_fog_far": (52, "dist"),
    "fl_near_density": (56, "density"), "fl_far_density": (58, "density"),
    "hw_ambient": (60, "rgb"),    # "HW Ambient" in the menu
}

def get(r, off, kind):
    if kind == "rgb":
        v = struct.unpack_from("<H", r, off)[0]
        return f"{v & 31},{(v >> 5) & 31},{(v >> 10) & 31}" + (" +bit15" if v & 0x8000 else "")
    if kind == "dist": return f"{struct.unpack_from('<i', r, off)[0] / 4096:.4f}"
    if kind == "density": return f"{struct.unpack_from('<H', r, off)[0] / 4096:.4f}"
    if kind == "int32": return str(struct.unpack_from("<i", r, off)[0])
    return str(struct.unpack_from("<H", r, off)[0])

def put(d, base, name, text):
    off, kind = FIELDS[name]
    if kind == "rgb":
        r, g, b = (int(x) for x in text.split(","))
        assert all(0 <= c <= 31 for c in (r, g, b)), "colour channels are 0-31"
        struct.pack_into("<H", d, base + off, r | g << 5 | b << 10)
    elif kind == "dist": struct.pack_into("<i", d, base + off, round(float(text) * 4096))
    elif kind == "density": struct.pack_into("<H", d, base + off, round(float(text) * 4096))
    elif kind == "int32": struct.pack_into("<i", d, base + off, int(text))
    else: struct.pack_into("<H", d, base + off, int(text))

def records(d):
    n, o = struct.unpack_from("<2I", d, 22 * 4)
    return [o + 88 * i for i in range(n)]

def main():
    import scn2obj
    cmd, src = sys.argv[1], sys.argv[2]
    d = lb._load(src)
    if cmd == "show":
        for i, b in enumerate(records(d)):
            print(f"record {i}: {scn2obj.tex_name(*struct.unpack_from('<2I', d, b))}")
            for name, (off, kind) in FIELDS.items():
                print(f"  +{off:2}  {name:16} {get(d, b, off, kind) if False else get(d[b:b + 88], off, kind)}")
        return
    out, args, rec = sys.argv[3], sys.argv[4:], 0
    if args[:1] == ["--rec"]: rec, args = int(args[1]), args[2:]
    base = records(d)[rec]
    for a in args:
        k, v = a.split("=", 1); put(d, base, k, v)
    data = lz10_encode(bytes(d))
    open(out, "wb").write(data)
    print(f"{out}: {len(data)} bytes, {len(args)} fields set")

if __name__ == "__main__":
    main()
