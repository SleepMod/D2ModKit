r"""d2sign.py - signed file lists for the D2 Mod Kit (Ed25519, pure Python: nothing to install).

    python d2mod.py verify          (in the kit) checks the kit against its signed list SHA256SUMS.txt

How it works: every official kit release has SHA256SUMS.txt (the SHA-256 of every file in the kit) and
SHA256SUMS.sig (an Ed25519 signature of that list, made with the kit author's private key, which never leaves
the author's PC). PUBLIC_KEY below is the matching public key. If one byte of any listed kit file changes, or
code-type files (scripts, programs, cached bytecode) appear anywhere in the kit - also in levels\ and the other
user folders - `verify` says so. The kit's start scripts keep Python from loading cached bytecode from the kit. Ed25519 = RFC 8032 (the reference algorithm, section 6), checked
against the RFC test vectors and against OpenSSL.

Honest limit: someone who changes the kit can also change this file. So the real check is from outside:
download only from the official pages, and/or check the release ZIP's own signature (D2ModKit_<v>.zip.sig)
with OpenSSL and the public key published on those pages (RUNTIME.txt / README "CHECKING YOUR DOWNLOAD").
"""
import base64, hashlib, os, re

# The kit author's public signing key (hex). Its fingerprint (first 16 hex of SHA-256) is printed by `verify`
# and published on the official download pages.
PUBLIC_KEY = "1196a533fe2b4c59f7ad85c4cf69a4bd7481d336ac94da11a3abc3d0980690cd"

# ---------------------------------------------------------------- Ed25519 (RFC 8032, section 6)
_p = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_d = -121665 * pow(121666, _p - 2, _p) % _p
_I = pow(2, (_p - 1) // 4, _p)

def _H(m):
    return hashlib.sha512(m).digest()

def _inv(x):
    return pow(x, _p - 2, _p)

def _add(P, Q):
    A = (P[1] - P[0]) * (Q[1] - Q[0]) % _p
    B = (P[1] + P[0]) * (Q[1] + Q[0]) % _p
    C = 2 * P[3] * Q[3] * _d % _p
    D = 2 * P[2] * Q[2] % _p
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _p, G * H % _p, F * G % _p, E * H % _p)

def _mul(s, P):
    Q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            Q = _add(Q, P)
        P = _add(P, P)
        s >>= 1
    return Q

def _equal(P, Q):
    return (P[0] * Q[2] - Q[0] * P[2]) % _p == 0 and (P[1] * Q[2] - Q[1] * P[2]) % _p == 0

def _recover_x(y, sign):
    if y >= _p:
        return None
    x2 = (y * y - 1) * _inv(_d * y * y + 1) % _p
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_p + 3) // 8, _p)
    if (x * x - x2) % _p != 0:
        x = x * _I % _p
    if (x * x - x2) % _p != 0:
        return None
    if (x & 1) != sign:
        x = _p - x
    return x

_gy = 4 * _inv(5) % _p
_gx = _recover_x(_gy, 0)
_G = (_gx, _gy, 1, _gx * _gy % _p)

def _compress(P):
    zi = _inv(P[2])
    x, y = P[0] * zi % _p, P[1] * zi % _p
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")

def _decompress(s):
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % _p)

def _expand(seed):
    h = _H(seed)
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]

def public_key(seed):
    return _compress(_mul(_expand(seed)[0], _G))

def sign(seed, msg):
    a, prefix = _expand(seed)
    A = _compress(_mul(a, _G))
    r = int.from_bytes(_H(prefix + msg), "little") % _L
    R = _compress(_mul(r, _G))
    h = int.from_bytes(_H(R + A + msg), "little") % _L
    return R + int.to_bytes((r + h * a) % _L, 32, "little")

def verify(pub, msg, sig):
    if len(pub) != 32 or len(sig) != 64:
        return False
    A, R = _decompress(pub), _decompress(sig[:32])
    if A is None or R is None:
        return False
    s = int.from_bytes(sig[32:], "little")
    if s >= _L:
        return False
    h = int.from_bytes(_H(sig[:32] + pub + msg), "little") % _L
    return _equal(_mul(s, _G), _add(R, _mul(h, A)))

def pem_public(pub):
    der = bytes.fromhex("302a300506032b6570032100") + pub
    return "-----BEGIN PUBLIC KEY-----\n" + base64.b64encode(der).decode() + "\n-----END PUBLIC KEY-----\n"

def fingerprint(pub):
    return hashlib.sha256(pub).hexdigest()[:16].upper()

# ---------------------------------------------------------------- the kit's signed file list
LIST, SIG = "SHA256SUMS.txt", "SHA256SUMS.sig"
# never part of the list (the user's own work and data, made on their PC)
SKIP_DIRS = {"levels", "packs", "output_files", "backup", "mods", "_installed", "_events", "__pycache__", "release"}
SKIP_FILES = {LIST, SIG, "kit.cfg", "_movie_stamps.json"}
# file types that can run code (scripts, programs, Python modules incl. compiled ones)
CODE = (".py", ".pyw", ".pyc", ".pyo", ".pyd", ".pyz", ".pyzw", ".so", ".dll", ".exe", ".bat", ".cmd", ".ps1", ".psm1",
        ".vbs", ".vbe", ".js", ".jse", ".wsf", ".ws", ".hta", ".scr", ".com", ".msi", ".msc", ".lnk", ".url", ".reg",
        ".jar", ".sh", ".cpl", ".ocx", ".sys", ".drv")

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def kit_files(kit):
    """the kit's own files (what the signed list covers): everything except the user folders / files"""
    out = []
    for r, ds, fs in os.walk(kit):
        rel_r = os.path.relpath(r, kit)
        if rel_r == ".":
            ds[:] = [d for d in ds if d not in SKIP_DIRS]
        else:
            ds[:] = [d for d in ds if d != "__pycache__"]
        for f in fs:
            rel = os.path.normpath(os.path.join(rel_r, f)).replace("\\", "/")
            if rel not in SKIP_FILES:
                out.append(rel)
    return sorted(out)

def all_code_files(kit):
    """every code-type file ANYWHERE in the kit (user folders and __pycache__ included)"""
    out = []
    for r, ds, fs in os.walk(kit):
        for f in fs:
            if f.lower().endswith(CODE):
                out.append(os.path.normpath(os.path.join(os.path.relpath(r, kit), f)).replace("\\", "/"))
    return sorted(out)

def write_list(kit, title, seed=None):
    """SHA256SUMS.txt for every kit file; signed with `seed` (32 bytes) if given. Returns the list bytes."""
    lines = [f"# {title} - signed list of the kit's files. Check them with:  python d2mod.py verify"]
    for rel in kit_files(kit):
        lines.append(f"{sha256(os.path.join(kit, rel))}  {rel}")
    data = ("\n".join(lines) + "\n").encode("utf-8")
    open(os.path.join(kit, LIST), "wb").write(data)
    sp = os.path.join(kit, SIG)
    if seed:
        open(sp, "w", encoding="ascii").write(sign(seed, data).hex() + "\n")
    elif os.path.exists(sp):
        os.remove(sp)
    return data

def check(kit, pub_hex=None):
    """-> (signature_ok: bool|None, problems: [(kind, path)], n_ok). kind: CHANGED / MISSING / UNKNOWN CODE."""
    pub = bytes.fromhex(pub_hex or PUBLIC_KEY) if re.fullmatch(r"[0-9a-fA-F]{64}", pub_hex or PUBLIC_KEY) else None
    lp, sp = os.path.join(kit, LIST), os.path.join(kit, SIG)
    if not os.path.exists(lp):
        return None, [("MISSING", LIST)], 0
    data = open(lp, "rb").read()
    sig_ok = None
    if pub and os.path.exists(sp):
        try:
            sig_ok = verify(pub, data, bytes.fromhex(open(sp, encoding="ascii").read().strip()))
        except ValueError:
            sig_ok = False
    elif os.path.exists(sp):
        sig_ok = False
    listed, problems, n_ok = {}, [], 0
    for line in data.decode("utf-8").splitlines():
        m = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if m:
            listed[m.group(2)] = m.group(1)
    for rel, h in listed.items():
        p = os.path.join(kit, rel)
        if ".." in re.split(r"[\\/]", rel) or os.path.isabs(rel) or os.path.splitdrive(rel)[0] or rel.startswith(("/", "\\")):
            problems.append(("BAD ENTRY", rel)); continue
        if not os.path.exists(p):
            problems.append(("MISSING", rel)); continue
        if not os.path.isfile(p):
            problems.append(("BAD ENTRY", rel)); continue
        try:
            good = sha256(p) == h
        except OSError:
            problems.append(("UNREADABLE", rel)); continue
        if good:
            n_ok += 1
        else:
            problems.append(("CHANGED", rel))
    lower = {k.lower() for k in listed}
    for rel in all_code_files(kit):
        if rel.lower() not in lower:
            problems.append(("UNKNOWN CODE", rel))
    return sig_ok, problems, n_ok

def listed_hash(kit, rel):
    """SHA-256 the signed list gives for `rel`, or None (also None if the list's signature is not valid)."""
    sig_ok, _, _ = check(kit)
    if not sig_ok:
        return None
    for line in open(os.path.join(kit, LIST), encoding="utf-8"):
        m = re.fullmatch(r"([0-9a-f]{64})  (.+)", line.rstrip("\n"))
        if m and m.group(2) == rel:
            return m.group(1)
    return None
