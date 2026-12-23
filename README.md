# D2 MOD KIT 1.0 - custom levels for Dementium II (PC)

Build your own Dementium II levels in Blender: rooms, doors, key doors, notes, enemies, music, scripted events,
fog, gravity - and share them as small packs that every player builds on their own copy of the game.

**All the documentation: open [`D2ModKit_Guide.html`](D2ModKit_Guide.html) after downloading (one page with tabs, works offline).**

Found a bug? Report it here (Issues) or to me on Discord: `synzd`. Please add the command you ran and its output.

---
## Download (official copies only)

* **GitHub:** the [Releases](https://github.com/SleepMod/D2ModKit/releases) page of this repository
* **Nexus Mods:** https://www.nexusmods.com/profile/BMO37

Players: download the release zip (`D2ModKit_1.0.zip`) - not "Code > Download ZIP" - and check it (below).
Cloning this repository gives you the same signed files: run `Verify.bat` and it says OK.

## Check that your copy is the real one

Every official kit is **signed** (Ed25519). Signing key fingerprint: **`AE6A8A9941739A3E`**

* Double-click **`Verify.bat`** in the kit folder (or `python d2mod.py verify`)
  -> `OK: this kit is exactly the official release.`
* Check the zip itself with OpenSSL, using `D2ModKit_1.0.zip.sig` and `d2modkit_public.pem` from the release:
  ```
  openssl pkeyutl -verify -pubin -inkey d2modkit_public.pem -rawin -in D2ModKit_1.0.zip -sigfile D2ModKit_1.0.zip.sig
  ```
  -> `Signature Verified Successfully`
* The optional runtime (`runtime\avrt.dll`) only changes the running game in memory, does nothing on other game
  versions, and the kit only installs the signed DLL. Its source is in `runtime\d2runtime.cpp` (reproducible build).
* Level packs carry no code: the kit refuses packs with programs or scripts.

Details: the "Safety & signatures" tab of the guide (`SAFETY.txt`). Forks and changed copies are fine under the MIT
license, but they are **not** official: `verify` shows exactly which files differ.

---
# NO GAME FILES. NOT IN THIS KIT, NOT IN ANY PACK IT MAKES.

  * This kit contains NO game data: no rom.zar (or any other .zar), no game exe or game DLLs, no textures,
    models, sounds, music or levels from the game. You need your own copy of Dementium II.
  * The kit only READS your own rom.zar, on your own PC (`setup` extracts it into output_files\ for the
    builder). It never changes rom.zar or the game exe, and it has no tool to make or repack a .zar.
  * Level packs (.d2mod.zip) carry the level's source files: level.cfg, Blender/OBJ files, texts, own
    pictures and music. Game textures are never packed (copies are left out automatically): levels
    use them by name from each player's own copy. Every player builds the game files themselves.
  * Enforced, not just promised: `pack` refuses to pack, and `install` refuses to install, anything
    containing a .zar, .exe, .dll, scripts, built level files (.SCN/.COL/~INDEX) or extracted game data.
  * Please don't share output_files\, the game's files or anything extracted from them.
---

## Quick start

1. Install Python 3 (python.org, tick "Add to PATH"), then in PowerShell:  `pip install numpy`
2. Open PowerShell in the kit folder (Shift + right-click > "Open PowerShell window here") and run:
   `python d2mod.py setup`
3. Play a level someone made:   `python d2mod.py install their_level.d2mod.zip`
   Make your own:               `python d2mod.py new my_level --section t6_000`
                                `python d2mod.py build my_level`
4. Optional runtime (key doors, events, camera, gravity): `python d2mod.py runtime install`

Prefer buttons? Double-click `d2mod_gui.pyw`: a window for every command.
`python d2mod.py uninstall --all` puts your game folder back exactly as it was.
What changed between versions: `CHANGELOG.txt`. Not tested in game yet: `EXPERIMENTAL.txt`.

## License and how this kit was made

The kit is free and open under the MIT license (LICENSE.txt): use it, change it, share it, even in
your own projects, as long as you keep the license file with it. Dementium II itself is not covered.
AI was used: much of the kit's code and documentation was written with the help of an AI assistant
(Claude). The reverse engineering was checked in the real game, and every feature was tested in
game except the ones marked as untested. Contributions (pull requests, patches) are welcome; each
one is reviewed and tested by a human before it is merged.

Like the kit? [Buy me a coffee on Ko-fi](https://ko-fi.com/sleepmod)

Some images about the tool and what has been done with it:
<p align="center">
  <img src="https://github.com/user-attachments/assets/202d46f8-e1aa-4546-b282-3d69717c6cf3" width="49%">
  <img src="https://github.com/user-attachments/assets/7fe12ecb-0b9a-4ecb-9a57-afeb11a579d2" width="49%">
  <img src="https://github.com/user-attachments/assets/219d5de5-9a4e-401d-b0b2-9f0603edbf24" width="49%">
  <img src="https://github.com/user-attachments/assets/43a1526f-0832-43c0-8f97-b1746ab1fced" width="49%">
  <img src="https://github.com/user-attachments/assets/66c1de29-9b2a-426e-8be1-7616800f38f9" width="98%">
</p>

▶ **[Watch the video on Streamable](https://streamable.com/5a48au)**
