r"""D2 Mod Kit - make and play custom levels for Dementium II (PC). Python 3 + numpy.

FIRST TIME
    python d2mod.py setup                    asks for your game folder, extracts YOUR rom.zar into the kit

MAKING LEVELS
    python d2mod.py new <name> --section t6_000   new level in levels\<name>\ (demo scene with every feature,
                                                  .blend included if Blender is set up)
    python d2mod.py build <name>             build it and install it into the game (New Game starts there)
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

The game itself (rom.zar, exe) is never modified: levels are loose files next to it, which the game
loads instead of its own. See GUIDE.txt.
"""
import configparser, os, re, shutil, subprocess, sys, zipfile

VERSION = "0.9 beta"
# "Buy me a coffee" link, shown in the window (button), `python d2mod.py version` and README.txt.
# Empty = no button / no line. make_kit.py copies it into the README.
SUPPORT_URL = ""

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
        c = configparser.ConfigParser(inline_comment_prefixes=(";", "#")); c.read(p, encoding="utf-8-sig")
        return c["level"].get("section", "").strip().lower()
    return name.lower()

def pack(name):
    src = os.path.join(LEVELS, name)
    if not os.path.exists(os.path.join(src, "level.cfg")):
        sys.exit(f"levels\\{name}\\level.cfg not found")
    from campaign import forbidden
    bad = [(os.path.join(r, f), forbidden(os.path.join(r, f))) for r, ds, fs in os.walk(src) for f in fs
           if forbidden(os.path.join(r, f))]
    if bad:
        for p, why in bad:
            print(f"ERROR   {os.path.relpath(p, LEVELS)}: {why}")
        sys.exit("Not packed: remove these files from the level folder first.")
    os.makedirs(PACKS, exist_ok=True)
    out = os.path.join(PACKS, f"{name}.d2mod.zip")
    game_tex = {f.lower() for f in os.listdir(os.path.join(DUMP, "tex"))} if os.path.isdir(os.path.join(DUMP, "tex")) else set()
    n, warn = 0, []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in SKIP]
            for f in files:
                if f.endswith((".blend1", ".pyc")):
                    continue
                if f.lower() in game_tex:
                    warn.append(f); continue          # a copy of a game texture: never ship it
                p = os.path.join(root, f)
                z.write(p, os.path.join(name, os.path.relpath(p, src))); n += 1
    print(f"{out}: {n} files")
    if warn:
        print("left out (copies of game textures, every player has them already):", ", ".join(warn))
    print("Share this zip. Players install it with:  python d2mod.py install " + os.path.basename(out))

def install(zpath):
    need_setup()
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        if any(".." in n or n.startswith(("/", "\\")) or ":" in n for n in names):
            sys.exit("unsafe paths in the zip")
        from campaign import forbidden
        bad = [f"{n}: {forbidden(n)}" for n in names if forbidden(n)]
        if bad:                                       # a real pack never contains game files or programs
            sys.exit("NOT installed - this pack contains files a d2mod pack must never have:\n  " + "\n  ".join(bad))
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
        run_tool(["remove", s])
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
        for d in ("CONFIG", "EN", "DE", "FR", "IT", "SP", "MUSIC", "tex"):   # folders the kit created, if empty
            p = os.path.join(game, d)
            if os.path.isdir(p) and not os.listdir(p):
                os.rmdir(p)

def run_tool(args):
    import blender_level
    sys.argv = ["d2mod.py"] + args
    blender_level.main()

def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help", "help"):
        print(f"D2 Mod Kit {VERSION}"); print(__doc__); return
    cmd = a[0]
    if cmd in ("version", "--version", "-v"):
        print(f"D2 Mod Kit {VERSION}")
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
