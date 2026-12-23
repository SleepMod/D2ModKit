D2 MOD KIT 1.0 - custom levels for Dementium II (PC)

ALL THE DOCUMENTATION IN ONE PAGE: open D2ModKit_Guide.html (double-click; works offline, tabs + search).
The .txt files next to it hold the same text.

Most features in GUIDE.txt were tested in game. What was not (yet) is listed in EXPERIMENTAL.txt:
testers, that file is for you. Your game is never changed permanently: `python d2mod.py uninstall --all` puts the game folder
back exactly as it was.
Found a bug? Report it where you downloaded the kit; please add the command you ran and its output.
Like the kit? Buy me a coffee: https://ko-fi.com/sleepmod

====================================================================================================
NO GAME FILES. NOT IN THIS KIT, NOT IN ANY PACK IT MAKES.
====================================================================================================
  * This kit contains NO game data: no rom.zar (or any other .zar), no game exe or game DLLs, no textures,
    models, sounds, music or levels from the game. You need your own copy of Dementium II.
  * The kit only READS your own rom.zar, on your own PC (`setup` extracts it into output_files\ for the
    builder). It never changes rom.zar or the game exe, and it has no tool to make or repack a .zar.
  * Level packs (.d2mod.zip) carry the level's source files: level.cfg, Blender/OBJ files, texts, own
    pictures and music. Game textures are never packed (copies are left out automatically): levels
    use them by name from each player's own copy. Every player builds the game files themselves.
  * Enforced, not just promised: `pack` refuses to pack, and `install` refuses to install, anything
    containing a .zar, .exe, .dll, built level files (.SCN/.COL/~INDEX) or extracted game data.
  * Please don't share output_files\, the game's files or anything extracted from them.
====================================================================================================

CHECKING YOUR DOWNLOAD (official copies only: https://www.nexusmods.com/profile/BMO37 (Nexus Mods))
  Every official kit is SIGNED with the author's key (Ed25519). Fingerprint: AE6A8A9941739A3E
  * Inside the kit:   double-click Verify.bat  (or: python d2mod.py verify)
                      -> "OK: this kit is exactly the official release."
  * The zip itself, without trusting anything in it (OpenSSL comes with Git for Windows), next to the
    zip's .sig and the public key d2modkit_public.pem from the official page:
      openssl pkeyutl -verify -pubin -inkey d2modkit_public.pem -rawin -in <the zip> -sigfile <the zip>.sig
    -> "Signature Verified Successfully". Anything else: don't use that copy.
  * Packs (.d2mod.zip) carry no code: `install` refuses programs/scripts and anything that is not a level
    file. Blender is always started with auto-run scripts OFF by the kit.
  * Everything about installing the kit, the runtime DLL and packs safely: SAFETY.txt

1. Install Python 3 (python.org, tick "Add to PATH"), then in PowerShell:  pip install numpy
2. Open PowerShell in this folder (Shift + right-click > "Open PowerShell window here") and run:
       python d2mod.py setup
3. Play a level someone made:   python d2mod.py install their_level.d2mod.zip
   Make your own:               python d2mod.py new my_level --section t6_000
                                python d2mod.py build my_level

Optional: the D2ModKit Runtime (RUNTIME.txt) adds key doors, story flags, camera effects, warps and
gravity to kit levels, and a terminal with commands for level makers:   python d2mod.py runtime install
It changes the running game in memory only (nothing on disk); its source is in runtime\.

Prefer buttons? Double-click d2mod_gui.pyw: a window for every command (setup, build, campaign, packs ...).
Everything else: GUIDE.txt.   All commands: python d2mod.py
`python d2mod.py uninstall --all` puts your game folder back exactly as it was.
What changed between versions: CHANGELOG.txt.   Not tested yet: EXPERIMENTAL.txt.

LICENSE AND HOW THIS KIT WAS MADE
  The kit is free and open under the MIT license (LICENSE.txt): use it, change it, share it, even in
  your own projects, as long as you keep the license file with it. Dementium II itself is not covered.
  AI was used: much of the kit's code and documentation was written with the help of an AI assistant
  (Claude). The reverse engineering was checked in the real game, and every feature was tested in
  game except the ones marked as untested. Contributions (pull requests, patches) are welcome; each
  one is reviewed and tested by a human before it is merged.
