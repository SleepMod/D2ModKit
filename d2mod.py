r"""D2 Mod Kit - make and play custom levels for Dementium II (PC). Python 3 + numpy.

FIRST TIME
    python d2mod.py setup                    asks for your game folder, extracts YOUR rom.zar into the kit

MAKING LEVELS
    python d2mod.py new <name> --section t6_000   new level in levels\<name>\ (demo scene with every feature,
                                                  .blend included if Blender is set up)
    python d2mod.py build <name> [--reload]  build it and install it into the game (New Game starts there);
                                             --reload = hot reload in the running game (needs the runtime)
    python d2mod.py check [name ...]         find mistakes in your levels before building (all levels by default)
    python d2mod.py campaign [start] [--check]   follow the exits/doors from the start level, check and build
                                             every room on the way (start = the level with start_here = true)
    python d2mod.py pack <name>              packs\<name>.d2mod.zip = only YOUR files, ready to share
    python d2mod.py pack --campaign [start]  one zip with every room of the campaign
    python d2mod.py parts <LEVEL>            a game level as Blender objects (levels\parts\, reference only)
    python d2mod.py textures                 levels\textures.html: every game texture you can use
    python d2mod.py music list               music numbers / free slots for your own tracks
    python d2mod.py movie card <NAME> "TITLE" "subtitle"   a chapter card movie (or use [movies] in level.cfg)
    python d2mod.py movie make <NAME> <video|image|.mo>    your own video / picture as a game cinema

PLAYING LEVELS
    python d2mod.py install <file.d2mod.zip> unpack into levels\, build on YOUR game files, install
    python d2mod.py list                     installed levels
    python d2mod.py chain                    where New Game starts and where every exit leads
    python d2mod.py uninstall <name|section> remove one level from the game
    python d2mod.py uninstall --all          remove every kit level, restore the game's ~INDEX / VILLAGE.INI
    python d2mod.py version                  kit version
    python d2mod.py guide                    open the documentation (D2ModKit_Guide.html, all of it in tabs)
    python d2mod.py verify                   check the kit against its signed file list (nothing changed?)

RUNTIME (optional, RUNTIME.txt): key doors, story flags, camera, warps, gravity ... + a terminal for modders
    python d2mod.py runtime install          put the D2ModKit Runtime (avrt.dll) next to the game (signed DLL only)
    python d2mod.py runtime console on|off   the terminal window with commands (for modders; players: off)
    python d2mod.py runtime status           installed? which version? console on?
    python d2mod.py runtime uninstall        remove it again (uninstall --all does it too)

The game itself (rom.zar, exe) is never modified: levels are loose files next to it, which the game
loads instead of its own. The runtime only changes the running game in memory. See GUIDE.txt.
"""
import os, sys
# Never run cached bytecode from inside the kit: a planted tools\__pycache__\*.pyc would run instead of the signed
# .py (and `verify` could not see it). Python then caches outside the kit only (or not at all).
sys.dont_write_bytecode = True
sys.pycache_prefix = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "D2ModKit", "pycache")
import configparser, re, shutil, subprocess, zipfile

VERSION = "1.0"
# "Buy me a coffee" link, shown in the window (button), `python d2mod.py version` and README.txt.
# Empty = no button / no line. make_kit.py copies it into the README.
SUPPORT_URL = "https://ko-fi.com/sleepmod"
# Where the official kit is downloaded (shown in README "CHECKING YOUR DOWNLOAD" and `version`), e.g.
# "github.com/<you>/D2ModKit and nexusmods.com/<game>/mods/<id>". Empty = "the author's GitHub and Nexus Mods pages".
OFFICIAL_PAGES = "https://www.nexusmods.com/profile/BMO37 (Nexus Mods)"

KIT = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(KIT, "tools")
sys.path.insert(0, TOOLS)
CFG = os.path.join(KIT, "kit.cfg")
DUMP = os.path.join(KIT, "output_files")
LEVELS = os.path.join(KIT, "levels")
PACKS = os.path.join(KIT, "packs")
BACKUP = os.path.join(KIT, "backup")
SKIP = ("preview", "__pycache__")

def read_kit():
    c = configparser.ConfigParser(); c.read(CFG, encoding="utf-8-sig")
    return dict(c["paths"]) if c.has_section("paths") else {}

def need_setup():
    k = read_kit()
    if not k.get("game") or not os.path.exists(os.path.join(DUMP, "~INDEX")):
        sys.exit("Run  python d2mod.py setup  first.")
    return k

def setup():
    print("D2 Mod Kit setup. Paste the folder that contains 'Dementium II.exe' and 'rom.zar'")
    print(r"(Steam: right-click the game > Manage > Browse local files; e.g.")
    print(r" C:\Program Files (x86)\Steam\steamapps\common\Dementium II)")
    game = input("Game folder: ").replace("﻿", "").strip().strip('"')
    if not os.path.exists(os.path.join(game, "rom.zar")):
        sys.exit(f"No rom.zar in {game!r}")
    blender = ""
    for v in ("5.2", "5.1", "5.0", "4.5", "4.4", "4.3", "4.2"):
        p = rf"C:\Program Files\Blender Foundation\Blender {v}\blender.exe"
        if os.path.exists(p):
            blender = p; break
    b = input(f"blender.exe for .blend files [{blender or 'none'}] (Enter = keep): ").replace("﻿", "").strip().strip('"')
    blender = b or blender
    loose = [f for f in os.listdir(game) if f.upper().endswith((".SCN", ".COL"))]
    if loose:
        print(f"WARNING: the game folder already has loose level files ({', '.join(loose[:5])}...): other mods are")
        print("installed. Its ~INDEX may not be the original one; uninstall those mods first if you can.")
    # A clean game folder has NO loose ~INDEX / CONFIG\VILLAGE.INI (the originals live inside rom.zar).
    # Remember what was there, so `uninstall --all` can put the folder back exactly.
    if not os.path.exists(BACKUP):
        os.makedirs(BACKUP)
        absent = []
        for rel in ("~INDEX", os.path.join("CONFIG", "VILLAGE.INI")):
            src = os.path.join(game, rel)
            if os.path.exists(src):
                dst = os.path.join(BACKUP, rel); os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(src, dst)
            else:
                absent.append(rel)
        open(os.path.join(BACKUP, "absent.txt"), "w").write("".join(r + "\n" for r in absent))
    with open(CFG, "w", encoding="utf-8") as f:
        f.write(f"[paths]\ngame = {game}\nblender = {blender}\n")
    if not os.path.exists(os.path.join(DUMP, "~INDEX")):
        print("Extracting your rom.zar into output_files\\ (about 550 MB, takes a minute) ...", flush=True)
        subprocess.run([sys.executable, os.path.join(TOOLS, "zar_extractor.py"), os.path.join(game, "rom.zar"), DUMP],
                       check=True)
    if not os.path.exists(os.path.join(DUMP, "~INDEX")):
        sys.exit("extraction did not produce ~INDEX: is this the Dementium II rom.zar?")
    print("Setup done. Try:  python d2mod.py new demo --section t6_000   then   python d2mod.py build demo")

def level_section(name):
    p = os.path.join(LEVELS, name, "level.cfg")
    if os.path.exists(p):
        try:
            c = configparser.ConfigParser(inline_comment_prefixes=(";", "#")); c.read(p, encoding="utf-8-sig")
            return c["level"].get("section", "").strip().lower() if c.has_section("level") else ""
        except configparser.Error:
            return ""
    return name.lower()

def pack(name):
    src = os.path.join(LEVELS, name)
    if not os.path.exists(os.path.join(src, "level.cfg")):
        sys.exit(f"levels\\{name}\\level.cfg not found")
    from campaign import forbidden
    from campaign import pack_type_ok
    bad = []
    for r, ds, fs in os.walk(src):
        ds[:] = [d for d in ds if d not in SKIP]
        bad += [(os.path.join(r, f), forbidden(os.path.join(r, f))) for f in fs if forbidden(os.path.join(r, f))]
    if bad:
        for p, why in bad:
            print(f"ERROR   {os.path.relpath(p, LEVELS)}: {why}")
        sys.exit("Not packed: remove these files from the level folder first.")
    os.makedirs(PACKS, exist_ok=True)
    out = os.path.join(PACKS, f"{name}.d2mod.zip")
    game_tex = {f.lower() for f in os.listdir(os.path.join(DUMP, "tex"))} if os.path.isdir(os.path.join(DUMP, "tex")) else set()
    n, warn, other = 0, [], []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in SKIP]
            for f in files:
                if f.endswith((".blend1", ".pyc")):
                    continue
                if f.lower() in game_tex:
                    warn.append(f); continue          # a copy of a game texture: never ship it
                if not pack_type_ok(f):
                    other.append(f); continue         # packs carry no code and nothing unknown
                p = os.path.join(root, f)
                z.write(p, os.path.join(name, os.path.relpath(p, src))); n += 1
    print(f"{out}: {n} files")
    if warn:
        print("left out (copies of game textures, every player has them already):", ", ".join(warn))
    if other:
        print("left out (not a level file type: packs carry only level sources, pictures, sounds, videos, texts):",
              ", ".join(sorted(set(other))))
    print("Share this zip. Players install it with:  python d2mod.py install " + os.path.basename(out))

def install(zpath):
    need_setup()
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        if any(".." in n or n.startswith(("/", "\\")) or ":" in n for n in names):
            sys.exit("unsafe paths in the zip")
        from campaign import forbidden, pack_type_ok
        bad = [f"{n}: {forbidden(n)}" for n in names if forbidden(n)]
        bad += [f"{n}: not a level file type (a pack carries only level sources, pictures, sounds, videos, texts)"
                for n in names if not n.endswith("/") and not forbidden(n) and not pack_type_ok(n)]
        if bad:                                       # a real pack never contains game files, programs or scripts
            sys.exit("NOT installed - this pack contains files a d2mod pack must never have:\n  " + "\n  ".join(bad))
        infos = z.infolist()
        total = sum(i.file_size for i in infos)
        if len(infos) > 5000 or total > 2 * 1024 ** 3 or any(i.file_size > 1024 ** 3 for i in infos):
            sys.exit(f"NOT installed - the pack is far too big for a level ({len(infos)} files, {total // 1024 ** 2} MB unpacked)")
        kit_warning()
        if "campaign.txt" in names:                   # several rooms, built in the listed order
            return install_campaign(z)
        top = {n.split("/")[0] for n in names}
        if len(top) != 1:
            sys.exit("not a d2mod pack (expected one level folder inside)")
        name = top.pop()
        dst = os.path.join(LEVELS, name)
        if os.path.exists(dst):
            sys.exit(f"levels\\{name} already exists (uninstall it or rename the folder)")
        z.extractall(LEVELS)
    sec = level_section(name)
    for other in os.listdir(LEVELS):
        if other != name and level_section(other) == sec and os.path.exists(os.path.join(KIT, "mods", sec.upper() + ".SCN")):
            print(f"WARNING: levels\\{other} uses the same section {sec}: the last one built wins")
    run_tool(["build", name])

def install_campaign(z):
    order = [l.strip() for l in z.read("campaign.txt").decode("utf-8").splitlines() if l.strip()]
    if any(not re.fullmatch(r"[\w .-]+", f) for f in order):
        sys.exit("bad folder names in campaign.txt")
    clash = [f for f in order if os.path.exists(os.path.join(LEVELS, f))]
    if clash:
        sys.exit("already in levels\\ (uninstall or rename first): " + ", ".join(clash))
    for n in z.namelist():
        if n != "campaign.txt" and n.split("/")[0] not in order:
            sys.exit(f"{n}: not part of the campaign list")
    z.extractall(LEVELS, [n for n in z.namelist() if n != "campaign.txt"])
    print(f"unpacked {len(order)} levels: {', '.join(order)}")
    import campaign
    campaign.campaign(order[0])

def installed():
    d = os.path.join(KIT, "_installed")
    return sorted(f[:-4].lower() for f in os.listdir(d)) if os.path.isdir(d) else []

def uninstall(arg):
    need_setup()
    secs = installed() if arg == "--all" else [level_section(arg)]
    for s in secs:
        try:
            run_tool(["remove", s])
        except SystemExit as e:                  # one broken level must not stop --all from cleaning up the rest
            if arg != "--all":
                raise
            print(f"could not remove {s}: {e}")
            orphan = os.path.join(KIT, "_installed", s.upper() + ".txt")
            if os.path.exists(orphan) and not os.path.exists(os.path.join(KIT, "mods", s.upper() + ".SCN")):
                os.remove(orphan); print(f"  (removed its leftover list _installed\\{s.upper()}.txt)")
    if arg == "--all":                       # put ~INDEX / VILLAGE.INI back exactly as found at setup
        game = read_kit()["game"]
        ab = os.path.join(BACKUP, "absent.txt")
        absent = [l.strip() for l in open(ab)] if os.path.exists(ab) else []
        for rel in ("~INDEX", os.path.join("CONFIG", "VILLAGE.INI")):
            b, g = os.path.join(BACKUP, rel), os.path.join(game, rel)
            if os.path.exists(b):
                shutil.copyfile(b, g); print("restored", rel)
            elif rel in absent and os.path.exists(g):
                os.remove(g); print("removed loose", rel, "(the game uses its own again)")
        runtime_uninstall(game)
        for d in ("CONFIG", "EN", "DE", "FR", "IT", "SP", "MUSIC", "MOVIES", "tex", "D2Events"):   # folders the kit created, if empty
            p = os.path.join(game, d)
            if os.path.isdir(p) and not os.listdir(p):
                os.rmdir(p)

# ---- D2ModKit Runtime (runtime\avrt.dll in the kit; RUNTIME.txt) --------------------------------------------
RUNTIME_DLL = os.path.join(KIT, "runtime", "avrt.dll")
EXE_104 = (0x6AE2A3CD, 0xC21000)          # Steam 1.0.4: PE TimeDateStamp, SizeOfImage

def exe_version_ok(game):
    import struct
    try:
        b = open(os.path.join(game, "Dementium II.exe"), "rb").read(4096)
        pe = struct.unpack_from("<I", b, 0x3C)[0]
        return struct.unpack_from("<I", b, pe + 8)[0] == EXE_104[0] and struct.unpack_from("<I", b, pe + 0x50)[0] == EXE_104[1]
    except (OSError, struct.error):
        return False

def runtime_version(path):
    b = open(path, "rb").read()
    m = re.search(rb"D2ModKit Runtime ([0-9][0-9a-z .]*?) for Dementium", b)
    return m.group(1).decode() if m else None

def runtime_state(game):
    """(state, version): state None / 'runtime' / 'devhook' / 'other'."""
    p = os.path.join(game, "avrt.dll")
    if not os.path.exists(p):
        return None, None
    b = open(p, "rb").read()
    if b"D2ModKit Runtime" in b:
        return "runtime", runtime_version(p)
    return ("devhook" if b"devhook for Dementium II" in b else "other"), None

def runtime_ini(game, console=None):
    d = os.path.join(game, "D2Runtime"); p = os.path.join(d, "runtime.ini")
    on = False
    if os.path.exists(p):
        on = any(re.fullmatch(r"\s*console\s*=\s*(1|on|true|yes)\s*", l, re.I) for l in open(p, encoding="utf-8-sig"))
    if console is None:
        return on
    os.makedirs(d, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write("; D2ModKit Runtime settings (python d2mod.py runtime console on|off). Restart the game after a change.\n"
                f"; console = terminal window with commands, hotkeys = F5-F9 (default: same as console)\n"
                f"console = {1 if console else 0}\n")
    return console

def runtime(args):
    k = need_setup(); game = k["game"]
    sub = args[0] if args else "status"
    state, ver = runtime_state(game)
    if sub == "status":
        kit_ver = runtime_version(RUNTIME_DLL) if os.path.exists(RUNTIME_DLL) else None
        print(f"kit runtime: {kit_ver or 'missing (runtime\\avrt.dll)'}")
        print(f"game folder: {game}")
        print("  exe: " + ("Dementium II 1.0.4 (Steam) - supported" if exe_version_ok(game) else
                          "NOT the Steam 1.0.4 exe: the runtime stays inactive there"))
        print("  installed: " + {None: "no", "runtime": f"D2ModKit Runtime {ver}", "devhook": "the private devhook (dev tool)",
                                 "other": "an unknown avrt.dll (not ours)"}[state])
        if state == "runtime":
            print(f"  console: {'on' if runtime_ini(game) else 'off'}" + ("   (kit has a newer one: runtime install)"
                  if kit_ver and ver != kit_ver else ""))
    elif sub == "install":
        if not os.path.exists(RUNTIME_DLL):
            sys.exit("runtime\\avrt.dll is missing from the kit (download the kit again from the official page)")
        import d2sign
        want = d2sign.listed_hash(KIT, "runtime/avrt.dll")
        have = d2sign.sha256(RUNTIME_DLL)
        if want != have and "--unsigned" not in args:
            sys.exit("NOT installed: runtime\\avrt.dll is not the DLL signed for this kit"
                     + (" (the signed list is missing or its signature is wrong)" if want is None else " (the file was changed)")
                     + ".\nGet the kit again from the official page. (Developers testing their own build: add --unsigned.)")
        if want != have:
            print("WARNING: installing an UNSIGNED runtime DLL (--unsigned)")
        if state in ("devhook", "other"):
            sys.exit(f"{game}\\avrt.dll exists and is not the D2ModKit Runtime ({state}): not overwritten. "
                     "Remove it yourself if you know what it is.")
        if not exe_version_ok(game):
            print("WARNING: this is not the Steam 1.0.4 exe. The runtime installs, but stays inactive (the game runs unchanged).")
        try:
            shutil.copyfile(RUNTIME_DLL, os.path.join(game, "avrt.dll"))
        except PermissionError:
            sys.exit("could not write avrt.dll: close the game first")
        if "--console" in args or not os.path.exists(os.path.join(game, "D2Runtime", "runtime.ini")):
            runtime_ini(game, console="--console" in args)
        print(f"installed D2ModKit Runtime {runtime_version(RUNTIME_DLL)} -> {game}\\avrt.dll"
              f" (console {'on' if runtime_ini(game) else 'off'}). Start the game normally.")
    elif sub == "console" and len(args) == 2 and args[1] in ("on", "off"):
        if state != "runtime":
            print("note: the runtime is not installed yet (python d2mod.py runtime install)")
        runtime_ini(game, console=args[1] == "on")
        print(f"console {args[1]} (restart the game)")
    elif sub == "uninstall":
        runtime_uninstall(game, state)
    else:
        sys.exit("python d2mod.py runtime install [--console] [--unsigned] | uninstall | status | console on|off")

def runtime_uninstall(game, state=None):
    if state is None:
        state, _ = runtime_state(game)
    if state in ("devhook", "other"):
        print(f"avrt.dll in the game folder is not the D2ModKit Runtime ({state}): left alone"); return
    if state == "runtime":
        try:
            os.remove(os.path.join(game, "avrt.dll"))
        except PermissionError:
            sys.exit("could not remove avrt.dll: close the game first")
        print("removed avrt.dll (D2ModKit Runtime)")
    d = os.path.join(game, "D2Runtime")
    if os.path.isdir(d):
        shutil.rmtree(d); print("removed D2Runtime\\ (runtime settings, log, bookmarks)")

# ---- signed file list (tools\d2sign.py, SHA256SUMS.txt + .sig) ---------------------------------------------
def verify_kit(quiet=False):
    """Checks every kit file against the signed list. Returns True if signed by the official key and unchanged."""
    import d2sign
    sig_ok, probs, n = d2sign.check(KIT)
    fp = d2sign.fingerprint(bytes.fromhex(d2sign.PUBLIC_KEY))
    good = bool(sig_ok) and not probs
    if quiet:
        return good
    print(f"D2 Mod Kit {VERSION} - official signing key fingerprint {fp}")
    print("  (compare it with the one on the official download page)")
    if sig_ok is None:
        print("  file list: NOT SIGNED (SHA256SUMS.sig missing) - not an official build" if os.path.exists(os.path.join(KIT, d2sign.LIST))
              else "  file list: MISSING (SHA256SUMS.txt) - not an official build, or a very old one")
    elif not sig_ok:
        print("  file list: SIGNATURE WRONG - the list was changed, or it was not signed with the official key")
    else:
        print(f"  file list: signed with the official key, {n} files unchanged")
    for kind, rel in probs:
        print(f"  {kind:12} {rel}" + ("   (cached Python code: delete that __pycache__ folder)" if "__pycache__" in rel else ""))
    k = read_kit()
    if k:
        print(f"  kit.cfg: game = {k.get('game', '')}   blender = {k.get('blender', '') or '-'}")
        b = k.get("blender", "")
        if b and (os.path.abspath(b).lower().startswith(os.path.abspath(KIT).lower() + os.sep)
                  or os.path.basename(b).lower() != "blender.exe"):
            print("  KIT.CFG: the blender path is not a normal blender.exe outside the kit - run setup again")
            good = False
    if good:
        print("OK: this kit is exactly the official release.")
    else:
        print("NOT OK. If you changed kit files yourself, that's fine. Otherwise get the kit again from the official page.")
    return good

def kit_warning():
    """One line when the kit's code differs from the signed release (installing someone's pack: worth knowing)."""
    try:
        if not verify_kit(quiet=True):
            print("note: this kit differs from the signed official release (python d2mod.py verify shows how).")
    except Exception as e:                         # never block installing because of the check itself
        print(f"note: kit check skipped ({e})")

def started_by_double_click():
    """True when Windows opened a console just for us (double-click in Explorer), not from PowerShell/cmd."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        return ctypes.windll.kernel32.GetConsoleProcessList((ctypes.c_uint * 4)(), 4) <= 1
    except Exception:
        return False

def run_tool(args):
    import blender_level
    sys.argv = ["d2mod.py"] + args
    blender_level.main()

def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help", "help"):
        print(f"D2 Mod Kit {VERSION}"); print(__doc__)
        if not a and started_by_double_click():
            print("=" * 100)
            print("This is a command tool: double-clicking it only shows this help.")
            print("  * Prefer buttons? Double-click  d2mod_gui.pyw  (the kit's window).")
            print("  * Commands: open PowerShell in this folder (Shift + right-click > 'Open PowerShell window here')")
            print("    and type, for the first time:   python d2mod.py setup")
            print("  * Everything explained: double-click  D2ModKit_Guide.html")
            input("\nPress Enter to close this window.")
        return
    cmd = a[0]
    if cmd in ("version", "--version", "-v"):
        print(f"D2 Mod Kit {VERSION}")
        if OFFICIAL_PAGES:
            print(f"Official downloads only: {OFFICIAL_PAGES}")
        if SUPPORT_URL:
            print(f"Like the kit? Buy me a coffee: {SUPPORT_URL}")
        return
    if cmd == "setup":
        setup()
    elif cmd == "pack" and len(a) >= 2 and a[1] == "--campaign":
        need_setup()
        import campaign
        campaign.pack_campaign(a[2] if len(a) > 2 else None, PACKS, SKIP)
    elif cmd == "pack" and len(a) == 2:
        need_setup(); pack(a[1])
    elif cmd == "check":
        need_setup()
        import campaign
        lv = campaign.all_levels()
        names = a[1:] or None
        if names and any(n not in lv for n in names):
            sys.exit("no level folder: " + ", ".join(n for n in names if n not in lv))
        errs, _ = campaign.check(lv, only=names)
        if errs:
            sys.exit(1)
    elif cmd == "campaign":
        need_setup()
        import campaign
        rest = [x for x in a[1:] if not x.startswith("--")]
        campaign.campaign(rest[0] if rest else None, check_only="--check" in a, force="--force" in a)
    elif cmd == "install" and len(a) == 2:
        install(a[1])
    elif cmd == "uninstall" and len(a) == 2:
        uninstall(a[1])
    elif cmd == "runtime":
        runtime(a[1:])
    elif cmd == "guide":
        p = os.path.join(KIT, "D2ModKit_Guide.html")
        os.startfile(p if os.path.exists(p) else os.path.join(KIT, "GUIDE.txt"))
    elif cmd == "verify":
        sys.exit(0 if verify_kit() else 1)
    elif cmd == "list":
        print("installed kit levels:", ", ".join(installed()) or "none")
    elif cmd == "movie":
        import movietool
        sys.argv = ["movietool.py"] + a[1:]; movietool.main()
    elif cmd == "music":
        need_setup()
        import musictool
        sys.argv = ["musictool.py"] + a[1:]; musictool.main()
    elif cmd in ("new", "build", "parts", "textures", "chain", "remove"):
        need_setup(); run_tool(a)
    else:
        print(__doc__)

if __name__ == "__main__":
    main()
