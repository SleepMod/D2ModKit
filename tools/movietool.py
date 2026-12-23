r"""movietool.py - own cinemas for Dementium II (MOVIES\<NAME>.AVI.IVF + .DAT + .FLAC), notes 3.3l-6.

    python movietool.py card <NAME> "CHAPTER SIX" "Taken again" [--seconds 5]
        a chapter card like the game's: BACKGROUNDS\CHAPTER.PNG ornaments, title between them, subtitle
        below, fade in/out, the game's chapter jingle (SFX\CHAPTER\CHAPTER_8BIT_8HZ.FLAC)
    python movietool.py make <NAME> <video or image> [--seconds 5] [--mute]
        any video Blender can read (mp4, mkv, avi, webm ...) or a still image -> a cinema
    python movietool.py info <NAME or path to .AVI.IVF>

Output goes to mods\MOVIES\ (game layout). A level plays it with [chapters] <name> = <NAME> <section> [entry]
(LoadEpisodeCinemaSection '<name> <section> <entry>'); the level build installs the movie files it uses.

Format (decoded 2026-12-15 from the game's 22 movies):
  .IVF  standard IVF, VP9 ('VP90'), 256 x 144, rate 2997 / scale 100, frame pts = index
  .DAT  frame index: '<4Id' (1, frames, largest frame, 0, 30.0) + per frame '<dIIQ'
        (time = i * 1001/30000, offset of the frame header in the IVF, 0x80000000 if keyframe, size)
  .FLAC 22050 Hz mono 16-bit (LOCKED/UNLOCKED use .OGG); the game only REQUIRES .dat and .ivf
Rendering: Blender (headless) encodes VP9 WebM with its own FFmpeg; this script repacks the WebM frames to IVF.
"""
import json, os, struct, subprocess, sys, tempfile

TOOLS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TOOLS)
import blender_level as bl                       # ROOT / DUMP / MODS / kit.cfg blender path
W, H, FPS_NUM, FPS_DEN = 256, 144, 30000, 1001
OUT = os.path.join(bl.MODS, "MOVIES")

# ---------------------------------------------------------------- Blender side (runs inside blender -b)
BLENDER_SCRIPT = r'''
import bpy, json, sys
a = json.load(open(sys.argv[sys.argv.index("--") + 1]))
sc = bpy.context.scene
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = a["w"], a["h"], 100
sc.render.fps, sc.render.fps_base = 30, 1.001
n = a["frames"]; sc.frame_start, sc.frame_end = 1, n
ed = sc.sequence_editor_create()
S = ed.strips if hasattr(ed, "strips") else ed.sequences
def length(st, n):
    if hasattr(st, "length"):
        try: st.length = n; return
        except Exception: pass
    st.frame_final_duration = n
def fade(st, frames):
    st.blend_alpha = 0.0; st.keyframe_insert("blend_alpha", frame=1)
    st.blend_alpha = 1.0; st.keyframe_insert("blend_alpha", frame=1 + frames)
    st.keyframe_insert("blend_alpha", frame=n - frames)
    st.blend_alpha = 0.0; st.keyframe_insert("blend_alpha", frame=n)
black = S.new_effect(name="black", type="COLOR", channel=1, frame_start=1, length=n)
black.color = (0, 0, 0)
ch = 2
sc.view_settings.view_transform = "Standard"            # no AgX/Filmic tint: colours as drawn
if a["kind"] == "card":
    import numpy as np
    # text in the game's own bitmap font (FONTS\D2FONT_12X15: white glyphs, black outline, advance logw + 1)
    fimg = bpy.data.images.load(a["font_png"])
    fw, fh = fimg.size
    atlas = np.array(fimg.pixels[:], dtype=np.float32).reshape(fh, fw, 4)[::-1]     # top-down
    glyphs = json.load(open(a["font_json"]))["glyphs"]
    def width(s):
        return sum((4 if c == " " else glyphs[str(ord(c))]["logw"] + 1) for c in s if str(ord(c)) in glyphs or c == " ")
    W, H = a["w"], a["h"]
    canvas = np.zeros((H, W, 4), np.float32)
    def draw(s, top, col):
        x = (W - width(s)) // 2
        for c in s:
            g = glyphs.get(str(ord(c)))
            if c == " " or not g:
                x += 4; continue
            src = atlas[g["ty"]:g["ty"] + g["h"], g["tx"]:g["tx"] + g["w"]].copy()
            src[..., :3] *= np.array(col, np.float32)              # tint the white, keep the black outline
            y0, x0 = top + g["yo"], x + g["xo"]
            ys, xs = slice(max(y0, 0), min(y0 + g["h"], H)), slice(max(x0, 0), min(x0 + g["w"], W))
            part = src[ys.start - y0:ys.stop - y0, xs.start - x0:xs.stop - x0]
            al = part[..., 3:4]
            canvas[ys, xs, :3] = canvas[ys, xs, :3] * (1 - al) + part[..., :3] * al
            canvas[ys, xs, 3:4] = np.maximum(canvas[ys, xs, 3:4], al)
            x += g["logw"] + 1
    # ornaments: CHAPTER.PNG (428 x 240, gap 114 between the ornaments). Measured 2026-12-15: strip scale 1.0 gives a
    # 96.7 px gap in the 256 x 144 frame -> scale so the gap = title width + 24 (clamped)
    tw = width(a["title"])
    k = max(0.8, min(1.6, (tw + 24) / 96.7))
    orn_y = H // 2 - 1                                       # ornament centre row (from the top)
    draw(a["title"], orn_y - 8, a["title_col"])               # caps are rows 3..13 of a 15-high cell
    if a["sub"]:
        draw(a["sub"], orn_y + 12, a["sub_col"])
    timg = bpy.data.images.new("cardtext", W, H, alpha=True)
    timg.pixels = canvas[::-1].ravel()
    timg.filepath_raw = a["text_png"]; timg.file_format = "PNG"; timg.save()
    bg = S.new_image(name="bg", filepath=a["bg"], channel=ch, frame_start=1); length(bg, n)
    bg.blend_type = "ALPHA_OVER"
    try: bg.transform.scale_x = bg.transform.scale_y = k
    except Exception as e: print("scale:", e)
    fade(bg, a["fade"]); ch += 1
    t = S.new_image(name="text", filepath=a["text_png"], channel=ch, frame_start=1); length(t, n)
    t.blend_type = "ALPHA_OVER"; fade(t, a["fade"]); ch += 1
else:
    src = a["src"]
    if a["still"]:
        st = S.new_image(name="img", filepath=src, channel=ch, frame_start=1); length(st, n)
    else:
        st = S.new_movie(name="mov", filepath=src, channel=ch, frame_start=1)
        if a.get("auto_length"):
            n = st.frame_final_duration; sc.frame_end = n; length(black, n)
        if not a["mute"]:
            a["audio"] = src                                 # the video's own sound track
    try: st.transform.filter = "BILINEAR"
    except Exception: pass
    for k in ("fit_method",):
        if hasattr(st, k): setattr(st, k, "FIT")
r = sc.render
ims = r.image_settings
if hasattr(ims, "media_type"): ims.media_type = "VIDEO"
ims.file_format = "FFMPEG"
r.ffmpeg.format = "WEBM"; r.ffmpeg.codec = "WEBM"
r.ffmpeg.constant_rate_factor = "HIGH"; r.ffmpeg.gopsize = 60; r.ffmpeg.max_b_frames = 0
r.ffmpeg.audio_codec = "NONE"
r.filepath = a["webm"]
bpy.ops.render.render(animation=True)
# sound: read with aud directly (a VSE mixdown in background mode keeps ~1 frame of a sound strip)
has_sound = False
if a.get("audio"):
    import aud
    try:
        snd = aud.Sound(a["audio"]).rechannel(1)
        try: snd = snd.resample(22050, True)
        except TypeError: snd = snd.resample(22050)
        snd = snd.limit(0, n * 1.001 / 30)
        snd.write(a["wav"], 22050, 1, aud.FORMAT_S16, aud.CONTAINER_WAV, aud.CODEC_PCM)
        has_sound = True
    except Exception as e:
        print("no sound:", e)
print("D2MOVIE_DONE", has_sound)
'''

# ---------------------------------------------------------------- WebM -> frames
def _vint(d, o, keep_marker):
    b = d[o]; n = 1; m = 0x80
    while n <= 8 and not b & m:
        n += 1; m >>= 1
    v = b if keep_marker else b & (m - 1)
    for i in range(1, n):
        v = (v << 8) | d[o + i]
    unknown = not keep_marker and v == (1 << (7 * n)) - 1
    return v, o + n, unknown

def webm_frames(path):
    """Video frames of track 1 as (data, keyframe) in order (SimpleBlocks and BlockGroups, no lacing)."""
    d = open(path, "rb").read()
    frames = []
    CONTAINERS = {0x18538067, 0x1F43B675, 0xA0}               # Segment, Cluster, BlockGroup
    def walk(o, end):
        while o < end:
            eid, o2, _ = _vint(d, o, True)
            size, o3, unknown = _vint(d, o2, False)
            body_end = end if unknown else o3 + size
            if eid in CONTAINERS:
                if eid == 0xA0:                                 # BlockGroup: keyframe = no ReferenceBlock
                    sub = []
                    walk_group(o3, body_end, sub)
                    frames.extend(sub)
                else:
                    walk(o3, body_end)
            elif eid == 0xA3:                                   # SimpleBlock
                _block(o3, body_end, d[o3 + (_vint(d, o3, False)[1] - o3) + 2] & 0x80 != 0, frames)
            o = body_end
    def walk_group(o, end, out):
        blk, ref = None, False
        while o < end:
            eid, o2, _ = _vint(d, o, True)
            size, o3, _ = _vint(d, o2, False)
            if eid == 0xA1: blk = (o3, o3 + size)
            if eid == 0xFB: ref = True
            o = o3 + size
        if blk: _block(blk[0], blk[1], not ref, out)
    def _block(o, end, key, out):
        track, p, _ = _vint(d, o, False)
        flags = d[p + 2]
        if track != 1: return
        if flags & 0x06: sys.exit("laced WebM blocks are not supported")
        out.append((d[p + 3:end], key))
    walk(0, len(d))
    return frames

# ---------------------------------------------------------------- IVF + DAT
def write_movie(frames, name):
    os.makedirs(OUT, exist_ok=True)
    ivf = bytearray(b"DKIF" + struct.pack("<HH", 0, 32) + b"VP90" + struct.pack("<HHIIII", W, H, 2997, 100, len(frames), 0))
    dat = bytearray(struct.pack("<4Id", 1, len(frames), max(len(f) for f, _ in frames), 0, 30.0))
    for i, (f, key) in enumerate(frames):
        dat += struct.pack("<dIIQ", i * FPS_DEN / FPS_NUM, len(ivf), 0x80000000 if key else 0, len(f))
        ivf += struct.pack("<IQ", len(f), i) + f
    base = os.path.join(OUT, name.upper() + ".AVI")
    open(base + ".IVF", "wb").write(ivf); open(base + ".DAT", "wb").write(dat)
    return base

def wav_to_movie_flac(wav, dst, total=None):
    """mono 22050 Hz FLAC; padded with silence (or cut) to total samples = the video length"""
    import wave, numpy as np, musictool
    w = wave.open(wav); ch, n = w.getnchannels(), w.getnframes()
    a = np.frombuffer(w.readframes(n), "<i2").reshape(-1, ch).astype(np.float64).mean(axis=1)
    sr = w.getframerate()
    if sr != 22050:
        t = np.arange(int(len(a) * 22050 / sr)) * (sr / 22050)
        a = np.interp(t, np.arange(len(a)), a)
    if total:
        a = np.concatenate([a[:total], np.zeros(max(0, total - len(a)))])
    musictool.write_flac(np.clip(np.round(a), -32768, 32767).astype(np.int16).reshape(-1, 1), 22050, dst)

def render(args, name):
    exe = bl.KIT.get("blender") or bl.BLENDER
    tmp = tempfile.mkdtemp(prefix="d2movie_")
    args.update(w=W, h=H, webm=os.path.join(tmp, "out.webm"), wav=os.path.join(tmp, "out.wav"),
                text_png=os.path.join(tmp, "text.png"))
    jp = os.path.join(tmp, "args.json"); json.dump(args, open(jp, "w"))
    sp = os.path.join(tmp, "render.py"); open(sp, "w").write(BLENDER_SCRIPT)
    r = subprocess.run([exe, "-b", "--factory-startup", "--disable-autoexec", "--python", sp, "--", jp], capture_output=True, text=True)
    if "D2MOVIE_DONE" not in r.stdout:
        print(r.stdout[-3000:], r.stderr[-2000:]); sys.exit("Blender render failed (output above)")
    webm = args["webm"] if os.path.exists(args["webm"]) else next(
        (os.path.join(tmp, f) for f in os.listdir(tmp) if f.endswith(".webm")), None)
    if not webm:
        sys.exit("Blender wrote no .webm")
    frames = webm_frames(webm)
    if not frames or not frames[0][1]:
        sys.exit(f"bad WebM: {len(frames)} frames, first is not a keyframe")
    base = write_movie(frames, name)
    if os.path.exists(args["wav"]):
        wav_to_movie_flac(args["wav"], base + ".FLAC", round(len(frames) * FPS_DEN / FPS_NUM * 22050))
    else:                          # no sound: a silent track (every game movie has one; safer for the timing)
        import numpy as np, musictool
        musictool.write_flac(np.zeros((round(len(frames) * FPS_DEN / FPS_NUM * 22050), 1), np.int16), 22050, base + ".FLAC")
    keys = sum(k for _, k in frames)
    print(f"wrote {base}.IVF/.DAT{'/.FLAC' if os.path.exists(base + '.FLAC') else ''}: {len(frames)} frames "
          f"({len(frames) * FPS_DEN / FPS_NUM:.1f} s), {keys} keyframes, {os.path.getsize(base + '.IVF'):,} bytes")
    return base

def info(arg):
    p = arg if os.path.exists(arg) else next((os.path.join(d, "MOVIES", arg.upper() + ".AVI.IVF")
                                              for d in (bl.MODS, bl.DUMP) if os.path.exists(os.path.join(d, "MOVIES", arg.upper() + ".AVI.IVF"))), None)
    if not p:
        sys.exit(f"{arg}: not found in mods\\MOVIES or the dump")
    f = open(p, "rb").read(32)
    fourcc, w, h, rate, scale, n = f[8:12], *struct.unpack_from("<HHIII", f, 12)
    print(f"{p}: {fourcc.decode()} {w}x{h} {rate}/{scale} fps, {n} frames ({n * scale / max(rate, 1):.1f} s)")
    dat = p[:-4] + ".DAT"
    if os.path.exists(dat):
        print("  dat:", struct.unpack_from("<4Id", open(dat, "rb").read(), 0))

def opt(a, k, default=None, flag=False):
    if k in a:
        i = a.index(k)
        if flag:
            a.pop(i); return True
        v = a[i + 1]; del a[i:i + 2]; return v
    return default

def _frames(secs):
    return max(30, round(float(secs) * FPS_NUM / FPS_DEN))

def card(name, title, sub="", seconds=5, mute=False):
    """fake chapter card (game font, CHAPTER.PNG ornaments, chapter jingle) -> mods\\MOVIES\\<NAME>.AVI.*"""
    jingle = os.path.join(bl.DUMP, "SFX", "CHAPTER", "CHAPTER_8BIT_8HZ.FLAC")
    fonts = os.path.join(bl.DUMP, "FONTS")
    return render(dict(kind="card", frames=_frames(seconds), fade=20, title=title, sub=sub,
                       title_col=(0.92, 0.90, 0.86), sub_col=(0.80, 0.10, 0.07),
                       font_png=os.path.join(fonts, "D2FONT_12X15.PNG"), font_json=os.path.join(fonts, "D2FONT_12X15.JSON"),
                       bg=os.path.join(bl.DUMP, "BACKGROUNDS", "CHAPTER.PNG"),
                       audio=None if mute or not os.path.exists(jingle) else jingle), name)

def make(name, src, seconds=None, mute=False):
    """any video Blender reads (incl. DS .mo Mobiclip) or a still image -> mods\\MOVIES\\<NAME>.AVI.*;
    seconds: length (a still: default 5; a video: default its own length)"""
    src = os.path.abspath(src)
    if not os.path.exists(src):
        sys.exit(f"{src}: not found")
    if src.lower().endswith(".mo"):                      # DS Mobiclip: Blender wants a known name, FFmpeg probes it
        import shutil
        tmp_mo = os.path.join(tempfile.mkdtemp(prefix="d2mo_"), os.path.basename(src)[:-3] + ".mods")
        shutil.copyfile(src, tmp_mo); src = tmp_mo
    still = src.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".tga", ".tif", ".tiff"))
    frames = _frames(seconds if seconds else 5) if (still or seconds) else 0
    return render(dict(kind="make", frames=frames or 1, src=src, still=still, mute=mute, audio=None,
                       auto_length=not frames), name)

def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__); return
    cmd = a.pop(0)
    secs = opt(a, "--seconds")
    mute = opt(a, "--mute", flag=True)
    if cmd == "card":
        if len(a) < 2: sys.exit('usage: movietool.py card <NAME> "TITLE" ["subtitle"]')
        card(a[0], a[1], a[2] if len(a) > 2 else "", secs or 5, mute)
    elif cmd == "make":
        if len(a) < 2: sys.exit("usage: movietool.py make <NAME> <video or image>")
        make(a[0], a[1], secs, mute)
    elif cmd == "info":
        info(a[0])
    else:
        sys.exit(__doc__)

if __name__ == "__main__":
    main()
