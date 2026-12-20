r"""scnkit.py - read every geometry set of a Dementium II .SCN and draw previews.

    python scnkit.py info  X.SCN
    python scnkit.py top   X.SCN out.png [--texdir output_files] [--set N] [--box x0 z0 x1 z1] [--grid 4]
    python scnkit.py view  X.SCN out.png --eye x y z --at x y z [--texdir output_files] [--fov 70]

Faces come back as dicts: set, mat, tex (texture name), pts (world xyz), uv (texels,
s/t as stored / 16), nrm (stored normal word). Used by blender_level.py and the preview / parts tools.
"""
import os, struct, sys, math

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from obj2scn import lz10_decode, decode_faces, sx
import scn2obj

def load(path):
    raw = open(path, "rb").read()
    return bytearray(lz10_decode(raw) if raw[0] == 0x10 else raw)

def read(path):
    d = load(path)
    m = struct.unpack_from("<12i", d, 0x8C)
    scale = (m[0] / 4096, m[4] / 4096, m[8] / 4096)
    trans = (m[9] / 4096, m[10] / 4096, m[11] / 4096)
    mat_end, count = struct.unpack_from("<2I", d, 0xC0)
    mats = []
    for i in range(count):
        r = struct.unpack_from("<6I", d, 0xC8 + 24 * i)
        mats.append({"tex": scn2obj.tex_name(r[0], r[1])[:-4], "attr": r[2:]})
    sets, o = [], mat_end
    while o + 12 <= len(d):
        t, a, b = struct.unpack_from("<3I", d, o)
        if a or b or not (0 < t < len(d)):
            break
        sets.append(t); o += 12
    vis_count, vis_off = struct.unpack_from("<2I", d, 31 * 4)
    set_blocks = {struct.unpack_from("<I", d, struct.unpack_from("<I", d, vis_off + 4 * i)[0] + 0x18)[0]
                  for i in range(vis_count)}
    sets = sets[:max(1, len(set_blocks))]
    faces = []
    for si, table in enumerate(sets):
        offs = struct.unpack_from(f"<{count}I", d, table)
        for mi, off in enumerate(offs):
            if not off:
                continue
            for f in decode_faces(d, off):
                pts = [tuple(c[0][k] / 4096 * scale[k] + trans[k] for k in range(3)) for c in f]
                uv = [(sx(c[2], 16) / 16, sx(c[2] >> 16, 16) / 16) for c in f]
                faces.append({"set": si, "mat": mi, "tex": mats[mi]["tex"], "pts": pts,
                              "uv": uv, "nrm": f[0][1]})
    return {"data": d, "scale": scale, "trans": trans, "mats": mats, "faces": faces,
            "sets": len(sets)}

# ---------------- previews ----------------
_colour_cache = {}
def tex_colour(texdir, name):
    if (texdir, name) in _colour_cache:
        return _colour_cache[(texdir, name)]
    col = None
    p = scn2obj.find_png(texdir, name + ".tex") if texdir else None
    if p:
        from PIL import Image
        im = Image.open(p).convert("RGBA").resize((1, 1), Image.BOX)
        col = im.getpixel((0, 0))[:3]
    if col is None:
        h = sum(map(ord, name)) * 2654435761
        col = (80 + h % 150, 80 + (h >> 8) % 150, 80 + (h >> 16) % 150)
    _colour_cache[(texdir, name)] = col
    return col

def normal(pts):
    a, b, c = pts[0], pts[1], pts[2]
    u = [b[i] - a[i] for i in range(3)]; v = [c[i] - a[i] for i in range(3)]
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    l = math.sqrt(sum(x * x for x in n)) or 1
    return tuple(x / l for x in n)

def shade(col, n):
    light = (0.4, 0.8, 0.45)
    k = 0.45 + 0.55 * abs(sum(n[i] * light[i] for i in range(3)))
    return tuple(min(255, int(c * k)) for c in col)

def draw_top(faces, out, texdir=None, box=None, grid=4, size=900, labels=None):
    from PIL import Image, ImageDraw
    xs = [p[0] for f in faces for p in f["pts"]]; zs = [p[2] for f in faces for p in f["pts"]]
    x0, z0, x1, z1 = box or (min(xs), min(zs), max(xs), max(zs))
    k = size / max(x1 - x0, z1 - z0, 1e-6)
    W, H = int((x1 - x0) * k) + 1, int((z1 - z0) * k) + 1
    im = Image.new("RGB", (W, H), (20, 20, 24)); dr = ImageDraw.Draw(im)
    for f in sorted(faces, key=lambda f: max(p[1] for p in f["pts"])):   # low first
        col = shade(tex_colour(texdir, f["tex"]), normal(f["pts"]))
        dr.polygon([((p[0] - x0) * k, (p[2] - z0) * k) for p in f["pts"]], fill=col, outline=(0, 0, 0))
    if grid:
        g = math.floor(x0 / grid) * grid
        while g <= x1:
            dr.line([((g - x0) * k, 0), ((g - x0) * k, H)], fill=(255, 255, 255) if g == 0 else (70, 70, 90))
            dr.text(((g - x0) * k + 2, 2), f"{g:g}", fill=(255, 255, 0)); g += grid
        g = math.floor(z0 / grid) * grid
        while g <= z1:
            dr.line([(0, (g - z0) * k), (W, (g - z0) * k)], fill=(255, 255, 255) if g == 0 else (70, 70, 90))
            dr.text((2, (g - z0) * k + 2), f"{g:g}", fill=(0, 255, 255)); g += grid
    for (x, z, text) in labels or []:
        dr.text(((x - x0) * k, (z - z0) * k), text, fill=(255, 80, 80))
    im.save(out)
    return out

def draw_view(faces, out, eye, at, texdir=None, fov=70, W=960, H=600, textured=True):
    """Perspective view; painter's algorithm, textured by per-face affine texture warp."""
    from PIL import Image, ImageDraw
    fwd = [at[i] - eye[i] for i in range(3)]; l = math.sqrt(sum(x * x for x in fwd)); fwd = [x / l for x in fwd]
    right = [fwd[2], 0, -fwd[0]]; l = math.sqrt(sum(x * x for x in right)) or 1; right = [x / l for x in right]
    up = [right[1] * fwd[2] - right[2] * fwd[1], right[2] * fwd[0] - right[0] * fwd[2], right[0] * fwd[1] - right[1] * fwd[0]]
    if up[1] < 0:
        up = [-x for x in up]; right = [-x for x in right]
    f = (W / 2) / math.tan(math.radians(fov) / 2)
    def cam(p):
        v = [p[i] - eye[i] for i in range(3)]
        return (sum(v[i] * right[i] for i in range(3)), sum(v[i] * up[i] for i in range(3)), sum(v[i] * fwd[i] for i in range(3)))
    near = 0.1
    def clip(poly):   # poly of (cam xyz, uv); clip against z = near
        out = []
        for i in range(len(poly)):
            (a, ua), (b, ub) = poly[i], poly[(i + 1) % len(poly)]
            if a[2] >= near: out.append((a, ua))
            if (a[2] >= near) != (b[2] >= near):
                t = (near - a[2]) / (b[2] - a[2])
                out.append((tuple(a[k] + t * (b[k] - a[k]) for k in range(3)),
                            tuple(ua[k] + t * (ub[k] - ua[k]) for k in range(2))))
        return out
    im = Image.new("RGB", (W, H), (12, 12, 16))
    items = []
    for fc in faces:
        c = [cam(p) for p in fc["pts"]]
        n = normal(fc["pts"])
        view = [fc["pts"][0][i] - eye[i] for i in range(3)]
        facing = sum(n[i] * view[i] for i in range(3)) < 0
        attr = fc.get("attr", 0x80)
        if not facing and not (attr & 0x40):
            continue
        poly = clip(list(zip(c, fc["uv"])))
        if len(poly) < 3:
            continue
        depth = max(p[0][2] for p in poly)
        items.append((depth, fc, poly, n))
    tex_cache = {}
    for depth, fc, poly, n in sorted(items, key=lambda t: -t[0]):
        scr = [(W / 2 + p[0][0] * f / p[0][2], H / 2 - p[0][1] * f / p[0][2]) for p in poly]
        k = 0.5 + 0.5 * abs(n[1]) * 0.6 + 0.2 * abs(n[0])
        fog = max(0.25, min(1.0, 1.4 - depth / 40))
        if textured and texdir:
            img = tex_cache.get(fc["tex"])
            if img is None:
                p = scn2obj.find_png(texdir, fc["tex"] + ".tex")
                img = Image.open(p).convert("RGBA") if p else False
                tex_cache[fc["tex"]] = img
            if img:
                _warp(im, img, scr, [p[1] for p in poly], k * fog)
                continue
        col = shade(tex_colour(texdir, fc["tex"]), n)
        ImageDraw.Draw(im).polygon(scr, fill=tuple(int(c * fog) for c in col))
    im.save(out)
    return out

def _warp(im, tex, scr, uv, k):
    """Affine-map the texture over each triangle of the polygon (fan)."""
    from PIL import Image, ImageDraw
    tw, th = tex.size
    for i in range(1, len(scr) - 1):
        tri = [scr[0], scr[i], scr[i + 1]]; tuv = [uv[0], uv[i], uv[i + 1]]
        xs = [p[0] for p in tri]; ys = [p[1] for p in tri]
        bx0, by0 = max(0, int(min(xs))), max(0, int(min(ys)))
        bx1, by1 = min(im.width, int(max(xs)) + 2), min(im.height, int(max(ys)) + 2)
        if bx1 <= bx0 or by1 <= by0:
            continue
        # solve screen -> uv affine
        (x0, y0), (x1, y1), (x2, y2) = tri
        det = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(det) < 1e-6:
            continue
        def coef(a0, a1, a2):
            A = ((a1 - a0) * (y2 - y0) - (a2 - a0) * (y1 - y0)) / det
            B = ((a2 - a0) * (x1 - x0) - (a1 - a0) * (x2 - x0)) / det
            return A, B, a0 - A * x0 - B * y0
        su = coef(*[t[0] for t in tuv]); sv = coef(*[t[1] for t in tuv])
        w, h = bx1 - bx0, by1 - by0
        if w * h > 4_000_000:
            continue
        # tile the texture enough to cover the uv range of this triangle
        us = [t[0] for t in tuv]; vs = [t[1] for t in tuv]
        u0, v0 = math.floor(min(us) / tw), math.floor(min(vs) / th)
        nu = min(16, math.floor(max(us) / tw) - u0 + 1); nv = min(16, math.floor(max(vs) / th) - v0 + 1)
        big = Image.new("RGBA", (tw * nu, th * nv))
        for a in range(nu):
            for b in range(nv):
                big.paste(tex, (a * tw, b * th))
        A, B, C = su; D, E, F = sv
        C2 = C + A * bx0 + B * by0 - u0 * tw; F2 = F + D * bx0 + E * by0 - v0 * th
        patch = big.transform((w, h), Image.AFFINE, (A, B, C2, D, E, F2), resample=Image.NEAREST)
        if k < 0.999:
            patch = Image.eval(patch, lambda c, k=k: int(c * k))
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).polygon([(p[0] - bx0, p[1] - by0) for p in tri], fill=255)
        alpha = patch.getchannel("A")
        from PIL import ImageChops
        mask = ImageChops.multiply(mask, alpha.point(lambda a: 255 if a > 0 else 0))
        im.paste(patch.convert("RGB"), (bx0, by0), mask)

def main():
    a = sys.argv[1:]
    def opt(flag, n=1, conv=float):
        if flag in a:
            k = a.index(flag); v = [conv(x) for x in a[k + 1:k + 1 + n]]; del a[k:k + 1 + n]
            return v if n > 1 else v[0]
    texdir = opt("--texdir", conv=str); only = opt("--set", conv=int); box = opt("--box", 4)
    grid = opt("--grid"); eye = opt("--eye", 3); at = opt("--at", 3); fov = opt("--fov") or 70
    lv = read(a[1])
    faces = [f for f in lv["faces"] if only is None or f["set"] == only]
    for f in faces:
        f["attr"] = lv["mats"][f["mat"]]["attr"][0]
    if a[0] == "info":
        print(f"{len(lv['mats'])} materials, {lv['sets']} sets, {len(lv['faces'])} faces, scale {lv['scale']}, trans {lv['trans']}")
        for s in range(lv["sets"]):
            fs = [f for f in lv["faces"] if f["set"] == s]
            xs = [p[0] for f in fs for p in f["pts"]]; ys = [p[1] for f in fs for p in f["pts"]]; zs = [p[2] for f in fs for p in f["pts"]]
            print(f"  set {s}: {len(fs)} faces  x {min(xs):.1f}..{max(xs):.1f}  y {min(ys):.1f}..{max(ys):.1f}  z {min(zs):.1f}..{max(zs):.1f}")
    elif a[0] == "top":
        print(draw_top(faces, a[2], texdir, box, 4 if grid is None else grid))
    elif a[0] == "view":
        print(draw_view(faces, a[2], eye, at, texdir, fov))
    else:
        sys.exit(__doc__)

if __name__ == "__main__":
    main()
