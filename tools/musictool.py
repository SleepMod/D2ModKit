r"""musictool.py - music for Dementium II levels (notes 3.3g-2).

    python musictool.py list                      every music number, its file and which levels use it
    python musictool.py flac in.wav out.flac      WAV (8/16-bit, mono/stereo, any rate) -> game FLAC
                                                  (16-bit, 32728 Hz like the originals)

A level's music is one byte in its bgmusic record (header words 20/21, 16 bytes: name, then
u32 0xFFFF<battle><music>): exe sub_1400A46B0 turns the number into a file name in MUSIC\
  1 SEQ_STARTTHUNDER  2 SEQ_STARTRAIN  3-28 SEQ_THEME02-27  29 random SEQ_ENEMYMUSIC01_1..8 (battle)
  30 SEQ_VILLAGEMUSIC01  31-53 SEQ_VILLAGETHEME<01..11,16..27>  54-76 SEQ_MINETHEME<same>
  77-80 SEQ_BOSSTHEME1-4  anything else (0xFF) = silence
Numbers whose file does not exist and that no level uses are free slots for your own tracks.
The FLAC writer stores uncompressed (VERBATIM) frames: valid FLAC, about the size of the WAV.
"""
import os, struct, sys, wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # tools\ -> project root
DUMP = os.path.join(ROOT, "output_files")
RATE = 32728
SUFFIX = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "16", "17", "18", "19", "20",
          "21", "22", "23", "24", "25", "26", "27"]

def track_name(n):
    """Music number -> file stem in MUSIC\\ (None = silence / no track)."""
    if n == 1: return "SEQ_STARTTHUNDER"
    if n == 2: return "SEQ_STARTRAIN"
    if 3 <= n <= 28: return f"SEQ_THEME{n - 1:02d}"
    if n == 29: return "SEQ_ENEMYMUSIC01"           # random _1.._8
    if n == 30: return "SEQ_VILLAGEMUSIC01"
    if 31 <= n <= 53: return "SEQ_VILLAGETHEME" + SUFFIX[n - 31]
    if 54 <= n <= 76: return "SEQ_MINETHEME" + SUFFIX[n - 54]
    if 77 <= n <= 80: return f"SEQ_BOSSTHEME{n - 76}"
    return None

def track_number(name):
    for n in range(1, 81):
        if track_name(n) and track_name(n).lower() == name.lower():
            return n
    return None

def has_file(n, extra_dirs=()):
    stem = track_name(n)
    if not stem:
        return False
    if n == 29:
        return True
    for d in (os.path.join(DUMP, "MUSIC"),) + tuple(extra_dirs):
        if os.path.exists(os.path.join(d, stem + ".FLAC")) or os.path.exists(os.path.join(d, stem + ".flac")):
            return True
    return False

def level_music(path):
    """[(music, battle)] of a level's bgmusic records."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import levelbuild as lb
    d = lb._load(path)
    n, o = struct.unpack_from("<2I", d, 20 * 4)
    return [(d[o + 16 * i + 8], d[o + 16 * i + 9]) for i in range(n)]

def used_numbers(dirs):
    used = {}
    for dd in dirs:
        if not os.path.isdir(dd):
            continue
        for f in os.listdir(dd):
            if f.upper().endswith(".SCN"):
                try:
                    for m, b in level_music(os.path.join(dd, f)):
                        for v in (m, b):
                            used.setdefault(v, set()).add(f[:-4].upper())
                except Exception:
                    pass
    return used

def free_slots(skip_section=None):
    """Numbers with no original file and no user in the game or in mods (except skip_section)."""
    mods = os.path.join(ROOT, "mods")
    used = used_numbers([DUMP, mods])
    out = []
    for n in range(3, 81):
        users = used.get(n, set()) - ({skip_section.upper()} if skip_section else set())
        if n != 29 and not has_file(n) and not users:
            out.append(n)
    return out

# ------------------------------------------------------------------ FLAC writer (verbatim frames)
def _crc8(b):
    c = 0
    for x in b:
        c ^= x
        for _ in range(8):
            c = ((c << 1) ^ 0x07) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c

_T16 = []
for i in range(256):
    c = i << 8
    for _ in range(8):
        c = ((c << 1) ^ 0x8005) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    _T16.append(c)

def _crc16(b):
    c = 0
    for x in b:
        c = ((c << 8) & 0xFFFF) ^ _T16[(c >> 8) ^ x]
    return c

def _utf8(n):
    if n < 0x80:
        return bytes([n])
    out = []
    lim = 0x3F
    while n > lim:
        out.insert(0, 0x80 | (n & 0x3F)); n >>= 6; lim >>= 1
    k = len(out) + 1
    return bytes([((0xFF << (8 - k)) & 0xFF) | n] + out)

def write_flac(samples, rate, path, block=4096):
    """samples: numpy int16 array (frames, channels)."""
    import numpy as np
    frames, ch = samples.shape
    si = struct.pack(">HH", block, block) + b"\0" * 6
    x = (rate << 44) | ((ch - 1) << 41) | (15 << 36) | frames
    si += x.to_bytes(8, "big") + b"\0" * 16
    out = bytearray(b"fLaC" + bytes([0x80, 0, 0, 34]) + si)
    be = samples.astype(">i2")
    for k, start in enumerate(range(0, frames, block)):
        n = min(block, frames - start)
        hdr = bytearray([0xFF, 0xF8, (0x7 << 4) | 0x0, ((ch - 1) << 4) | (0x4 << 1)])
        hdr += _utf8(k) + struct.pack(">H", n - 1)
        hdr.append(_crc8(hdr))
        body = bytearray(hdr)
        for c in range(ch):
            body.append(0x02)                         # subframe: VERBATIM, no wasted bits
            body += be[start:start + n, c].tobytes()
        body += struct.pack(">H", _crc16(body))
        out += body
    open(path, "wb").write(out)
    return len(out)

def wav_to_flac(src, dst, rate=RATE, peak=None):
    """peak: scale so the loudest sample is this fraction of full scale (the game's tracks peak at 1.0)."""
    import numpy as np
    w = wave.open(src)
    ch, sw, sr, nf = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
    raw = w.readframes(nf)
    if sw == 2:
        a = np.frombuffer(raw, "<i2").reshape(-1, ch).astype(np.float64)
    elif sw == 1:
        a = (np.frombuffer(raw, np.uint8).reshape(-1, ch).astype(np.float64) - 128) * 256
    else:
        sys.exit(f"{src}: {sw * 8}-bit WAV not supported (save it as 16-bit)")
    if ch > 2:
        a = a[:, :2]; ch = 2
    if sr != rate:                                   # linear resampling
        t = np.arange(int(len(a) * rate / sr)) * (sr / rate)
        a = np.stack([np.interp(t, np.arange(len(a)), a[:, c]) for c in range(ch)], axis=1)
    if peak and abs(a).max() > 0:
        a = a * (peak * 32767 / abs(a).max())
    pcm = np.clip(np.round(a), -32768, 32767).astype(np.int16)
    size = write_flac(pcm, rate, dst)
    return size, len(pcm) / rate, ch

def main():
    a = sys.argv[1:]
    if a[:1] == ["list"]:
        used = used_numbers([DUMP, os.path.join(ROOT, "mods")])
        for n in range(1, 81):
            print(f"{n:3d}  {track_name(n):22s} {'file' if has_file(n, (os.path.join(ROOT, 'MUSIC'),)) else 'no file':8s}"
                  f" {', '.join(sorted(used.get(n, ())))[:70] or '-'}")
        print("free slots for own tracks:", free_slots())
    elif a[:1] == ["flac"] and len(a) == 3:
        size, secs, ch = wav_to_flac(a[1], a[2])
        print(f"{a[2]}: {secs:.1f} s, {ch} channel(s), {RATE} Hz, {size:,} bytes")
    else:
        print(__doc__)

if __name__ == "__main__":
    main()
