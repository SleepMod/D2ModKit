// d2runtime.cpp - D2ModKit Runtime for Dementium II PC 1.0.4 (Steam). MIT licence, see the kit's LICENSE.txt.
//
// One source, two builds: the public runtime (default) and, with /DD2_DEVHOOK, the kit author's development hook
// (always-on console + research tools: watch, probe, flipinput; files in its dev folder). Built as avrt.dll and
// put next to "Dementium II.exe" by `python d2mod.py runtime install`: the game imports AVRT.dll, Windows finds
// ours first, we forward every avrt export to the real C:\Windows\System32\avrt.dll and, in memory only, hook a
// few game functions. Nothing on disk is changed (exe, rom.zar untouched); delete avrt.dll = the plain game.
// Any other exe version (PE timestamp / code bytes differ) -> nothing is hooked, the game runs normally.
//
// What it adds: new level script actions (KeyDoor, FlagDoor, RandomDoor, SetFlag, Camera*, Warp, Gravity, Flip,
// ... see g_acts) that kit levels use, and an optional terminal (D2Runtime\runtime.ini: console = 1) with
// modder commands (type `help`) + hotkeys F5 reload, F6 pos, F7 readout, F8 quick mark, F9 debug menu.
// Files: <game>\D2Runtime\ runtime.ini, runtime.log, bookmarks.txt, commands.txt (lines written there are run).
// Every address below is for the Steam 1.0.4 exe (image base 0x140000000, rebased at runtime).
#define D2RT_VERSION "1.0"
#ifdef D2_DEVHOOK
#define D2_NAME "devhook"                 // the kit tells the two builds apart by these strings
#define D2_BANNER "devhook for Dementium II 1.0.4 - private dev build of the kit runtime source"
#else
#define D2_NAME "D2ModKit Runtime"
#define D2_BANNER "D2ModKit Runtime " D2RT_VERSION " for Dementium II 1.0.4"
#endif

#define NOMINMAX
#include <windows.h>
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <cctype>
#include <cstdarg>
#include <cmath>
#include <string>
#include <vector>
#include <deque>
#include <mutex>
#include <sstream>
#include <fstream>
#include <atomic>
#include <share.h>
#include <random>
#include <algorithm>
#include <map>

// ---- forward every avrt.dll export to the real one -------------------------------------------------
#define FWD(n, ord) __pragma(comment(linker, "/export:" #n "=C:\\Windows\\System32\\avrt." #n ",@" #ord))
FWD(AvCreateTaskIndex, 1) FWD(AvQuerySystemResponsiveness, 2) FWD(AvQueryTaskIndexValue, 3)
FWD(AvRevertMmThreadCharacteristics, 4) FWD(AvRtCreateThreadOrderingGroup, 5)
FWD(AvRtCreateThreadOrderingGroupExA, 6) FWD(AvRtCreateThreadOrderingGroupExW, 7)
FWD(AvRtDeleteThreadOrderingGroup, 8) FWD(AvRtJoinThreadOrderingGroup, 9) FWD(AvRtLeaveThreadOrderingGroup, 10)
FWD(AvRtWaitOnThreadOrderingGroup, 11) FWD(AvSetMmMaxThreadCharacteristicsA, 12)
FWD(AvSetMmMaxThreadCharacteristicsW, 13) FWD(AvSetMmThreadCharacteristicsA, 14)
FWD(AvSetMmThreadCharacteristicsW, 15) FWD(AvSetMmThreadPriority, 16) FWD(AvSetMultimediaMode, 17)
FWD(AvTaskIndexYield, 18) FWD(AvTaskIndexYieldCancel, 19) FWD(AvThreadOpenTaskIndex, 20)

// ---- game addresses (1.0.4, image base 0x140000000; rebased at runtime) ----------------------------
namespace A {
const uintptr_t MenuUpdate   = 0x1400523F0;  // DebugMenuEngine_UpdateAndDraw, once per frame (hooked)
const uintptr_t LoadPending  = 0x14015FB60;  // void(int): loads the section named by PendingName
const uintptr_t PendingName  = 0x140B57040;  // char*  "section [entry]"
const uintptr_t PendingFlag  = 0x140B57020;  // u8, the debug menu sets 0
const uintptr_t CurSection   = 0x140B57048;  // char[] current section name
const uintptr_t Globals      = 0x1404F0960;  // ptr; +0x38 = player
const uintptr_t ShowSection  = 0x1404D0F1B;  // u8 "Show Section Name" (+ XYZ readout)
const uintptr_t XyzFormat    = 0x1404332A8;  // "X %.2f Y %.2f Z %.2f YAW %.1f" (version check)
const uintptr_t Vfs          = 0x140B40CB0;  // VFS object; +0x88 = root Dir
const uintptr_t RomFileVt    = 0x14044C948;  // VFS::RomFile vftable
const uintptr_t RawMemFileVt = 0x14044CE88;  // VFS::RawMemFile vftable
const uintptr_t MenuOpen     = 0x1404D0F1D;  // u8 debug menu open (the game's own toggle needs an input PC lacks)
const uintptr_t ActionLookup = 0x14018D0A0;  // const ActEntry* (const char* name): section table, then shared (hooked)
const uintptr_t SaveFlags    = 0x1404F0950;  // ptr; +0x40D8 = bit array, bit <id> = pickup <id> collected (saved)
const uintptr_t ExamineLocked= 0x1401623C0;  // void(?, dsTrigger*, const char* "N"): shows OPEN.N (hooked)
const uintptr_t GiveItem     = 0x140107B30;  // void(int id, player*, bool): the debug menu's give
const uintptr_t SetPersp     = 0x1400B5AF0;  // SetPerspective(cam, u16 fov, -, cam+E4, cam+E8, cam+EC, cam+F0)
const uintptr_t SetView      = 0x1400B59D0;  // SetView(cam+0x40, right, up, fwd, eye) (hooked)
const uintptr_t InputState   = 0x1404F0A30;  // ptr: input state (buttons around +0x221..+0x231)
const uintptr_t ApplySettings= 0x140118C10;  // void(flags): applies the debug menu's saved options
const uintptr_t TurnLook     = 0x14010E770;  // applies turn/look to yaw +0xCC / pitch +0xCE (hooked)
const uintptr_t MoveInput    = 0x14010F010;  // stick floats +0x9C/+0xA0 -> movement (hooked)
const uintptr_t SprintFov    = 0x140111D40;  // void(player, cam): eases cam+0xDE to 0x1333 / 0x160B (hooked)
}
const uint8_t kExaminePrologue[18] = {0x48,0x89,0x5C,0x24,0x10, 0x48,0x89,0x4C,0x24,0x08, 0x57,
                                      0x48,0x81,0xEC,0x90,0x00,0x00,0x00};
const uint8_t kSetViewPrologue[15] = {0x48,0x89,0x5C,0x24,0x08, 0x48,0x89,0x74,0x24,0x10, 0x48,0x89,0x7C,0x24,0x18};
const uint8_t kTurnPrologue[16] = {0x40,0x57, 0x48,0x83,0xEC,0x40, 0x0F,0xB7,0x81,0xAC,0x00,0x00,0x00, 0x48,0x8B,0xF9};
const uint8_t kMovePrologue[14] = {0x48,0x8B,0xC4, 0x44,0x88,0x40,0x18, 0x48,0x89,0x50,0x10, 0x55, 0x53, 0x56};
const uint8_t kSprintFovPrologue[14] = {0x40,0x53, 0x48,0x83,0xEC,0x40, 0xF3,0x0F,0x10,0x81,0x9C,0x00,0x00,0x00};
// Script action table entry (both game tables: 0x28 bytes, lowercase name, bsearch). Handler args as in the
// game's mangled names, e.g. dsLevelFuncs::EnableExaminePickup(const dsBoundingBox*, dsTrigger*, const char*).
typedef void(__fastcall* ActFn)(const void* box, void* trig, const char* arg);
struct ActEntry { char name[32]; ActFn fn; };
const uint8_t kLookupPrologue[15] = {0x48,0x89,0x5C,0x24,0x08, 0x48,0x89,0x74,0x24,0x10, 0x57, 0x48,0x83,0xEC,0x50};
const int PLR_X = 0x108, PLR_Y = 0x10C, PLR_Z = 0x110, PLR_YAW = 0xCC;  // int 1/4096 m, u16 yaw
const uint8_t kPrologue[15] = {0x48,0x8B,0xC4, 0x48,0x89,0x48,0x08, 0x55,0x53,0x56,0x57, 0x41,0x54, 0x41,0x55};

static uintptr_t g_base;
template <class T> static T* G(uintptr_t va) { return (T*)(g_base + (va - 0x140000000ull)); }

// ---- output: console + log file ---------------------------------------------------------------------
static std::mutex g_outMx;
static std::string g_data;                 // public: <game>\D2Runtime   devhook: <dev>\devhook
static std::string g_logPath;
#ifdef D2_DEVHOOK
static std::string g_dev;                  // devhook.ini next to avrt.dll: dev=<folder>; default <game>\2026-12-13 DEV
static bool g_console = true, g_hotkeys = true;
#else
static bool g_console = false, g_hotkeys = false;   // runtime.ini: console = 1, hotkeys = 1 (default = console)
#endif
static FILE* g_log;
static bool g_consoleReady = false;        // set under g_outMx once stdout is the console

static void Out(const char* fmt, ...) {
    char buf[1024];
    va_list ap; va_start(ap, fmt); vsnprintf(buf, sizeof buf, fmt, ap); va_end(ap);
    std::lock_guard<std::mutex> lk(g_outMx);
    if (g_console && g_consoleReady) { fputs(buf, stdout); fputc('\n', stdout); fflush(stdout); }
    if (g_log) { fputs(buf, g_log); fputc('\n', g_log); fflush(g_log); }
}

static void ToClipboard(const std::string& s) {
    if (!OpenClipboard(nullptr)) return;
    EmptyClipboard();
    HGLOBAL h = GlobalAlloc(GMEM_MOVEABLE, s.size() + 1);
    if (h) { memcpy(GlobalLock(h), s.c_str(), s.size() + 1); GlobalUnlock(h); SetClipboardData(CF_TEXT, h); }
    CloseClipboard();
}

// ---- game state helpers (game thread only) ---------------------------------------------------------
static uint8_t* Player() {
    uint8_t* g = *G<uint8_t*>(A::Globals);
    return g ? *(uint8_t**)(g + 0x38) : nullptr;
}
// [Globals]+0x28 = the loaded level object (Hide/SetCurrentEnvironment read the section through it): a new one on every
// load, also when the SAME section is loaded again (reload, a door into the same level, continue) -> trigger pointers
// from before are gone. Runs, zone links and fades remember it and are dropped when it changes.
static void* LevelId() { uint8_t* g = *G<uint8_t*>(A::Globals); return g ? *(void**)(g + 0x28) : nullptr; }
static std::string CurSection() { return std::string(G<char>(A::CurSection), strnlen(G<char>(A::CurSection), 15)); }

struct Pos { float x, y, z, yaw; };
static bool GetPos(Pos& p) {
    uint8_t* pl = Player(); if (!pl) return false;
    p.x = *(int32_t*)(pl + PLR_X) / 4096.f; p.y = *(int32_t*)(pl + PLR_Y) / 4096.f;
    p.z = *(int32_t*)(pl + PLR_Z) / 4096.f; p.yaw = *(uint16_t*)(pl + PLR_YAW) * (360.f / 65536.f);
    return true;
}
static bool SetPos(float x, float y, float z) {
    uint8_t* pl = Player(); if (!pl) return false;
    *(int32_t*)(pl + PLR_X) = (int32_t)lroundf(x * 4096.f);
    *(int32_t*)(pl + PLR_Y) = (int32_t)lroundf(y * 4096.f);
    *(int32_t*)(pl + PLR_Z) = (int32_t)lroundf(z * 4096.f);
    return true;
}

// ---- hot reload: refresh the preloaded copy of a level file --------------------------------------------
// The game preloads every *.scn/*.col at startup (VFS::MarkGlob + VFS::Preload). Each file is a VFS::RomFile
// (+0x10 std::string name, +0x68 int size from ~INDEX, +0x78 RawMemFile* preloaded copy); a RawMemFile has
// +0x48 data ptr, +0x50 int size. Dirs keep children in a std::list at +0x48: node +0x10 key, +0x30 IEntry*.
// We read the current file from the game folder and point the RawMemFile at it (old block is just left).
static std::string GameDir() {
    char p[MAX_PATH]; GetModuleFileNameA(nullptr, p, MAX_PATH);
    std::string s(p); return s.substr(0, s.find_last_of('\\'));
}
static const char* StdStr(uint8_t* s) {          // MSVC std::string: SSO buffer if capacity <= 15
    return *(uint64_t*)(s + 0x18) > 15 ? *(const char**)s : (const char*)s;
}
static uint8_t* FindRootFile(const std::string& name) {
    uint8_t* root = *(uint8_t**)(G<uint8_t>(A::Vfs) + 0x88);
    if (!root) return nullptr;
    uint8_t* head = *(uint8_t**)(root + 0x48);
    if (!head) return nullptr;
    int guard = 0;
    for (uint8_t* n = *(uint8_t**)head; n && n != head && guard < 100000; n = *(uint8_t**)n, ++guard) {
        if (_stricmp(StdStr(n + 0x10), name.c_str()) == 0) return *(uint8_t**)(n + 0x30);
    }
    return nullptr;
}
static void RefreshFile(const std::string& name) {
    uint8_t* f = FindRootFile(name);
    if (!f) { Out("  (%s: not in the game's file list - new file? restart needed)", name.c_str()); return; }
    if (*(uintptr_t*)f != (uintptr_t)G<void>(A::RomFileVt)) { Out("  (%s: not a rom file, skipped)", name.c_str()); return; }
    uint8_t* mem = *(uint8_t**)(f + 0x78);
    if (!mem || *(uintptr_t*)mem != (uintptr_t)G<void>(A::RawMemFileVt)) { Out("  (%s: not preloaded, read from disk anyway)", name.c_str()); return; }
    std::string path = GameDir() + "\\" + name;
    HANDLE h = CreateFileA(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_EXISTING, 0, nullptr);
    if (h == INVALID_HANDLE_VALUE) return;      // not a loose file: the rom.zar copy stays
    DWORD size = GetFileSize(h, nullptr), got = 0;
    uint8_t* buf = (uint8_t*)VirtualAlloc(nullptr, size + 16, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    bool ok = buf && ReadFile(h, buf, size, &got, nullptr) && got == size;
    CloseHandle(h);
    if (!ok) { Out("! could not read %s", path.c_str()); return; }
    int oldSize = *(int*)(mem + 0x50);
    if (oldSize == (int)size && memcmp(*(uint8_t**)(mem + 0x48), buf, size) == 0) { VirtualFree(buf, 0, MEM_RELEASE); return; }
    *(uint8_t**)(mem + 0x48) = buf; *(int*)(mem + 0x50) = (int)size; *(int*)(f + 0x68) = (int)size;
    Out("  refreshed %s (%d -> %lu bytes)", name.c_str(), oldSize, size);
}
static char g_loadBuf[64];
static void DropLevelState();
static void LoadSection(const std::string& target) {
    if (!Player() || CurSection().empty()) { Out("! not in gameplay (start or continue a game first)"); return; }
    std::string sec = target.substr(0, target.find(' '));
    RefreshFile(sec + ".scn"); RefreshFile(sec + ".col");
    DropLevelState();                          // nothing of the old level may run on in the new one
    snprintf(g_loadBuf, sizeof g_loadBuf, "%s", target.c_str());
    Out("> loading '%s'", g_loadBuf);
    *G<char*>(A::PendingName) = g_loadBuf;
    *G<uint8_t>(A::PendingFlag) = 0;
    ((void(__fastcall*)(int))G<void>(A::LoadPending))(0);
}

static void PrintPos(bool copy) {
    Pos p; if (!GetPos(p)) { Out("! no player"); return; }
    Out("%s  game X %.2f Y %.2f Z %.2f  yaw %.1f   | Blender (%.2f, %.2f, %.2f)",
        CurSection().c_str(), p.x, p.y, p.z, p.yaw, p.x, -p.z, p.y);
    if (copy) {
        char b[96]; snprintf(b, sizeof b, "%.2f %.2f %.2f", p.x, p.y, p.z);
        ToClipboard(b); Out("  copied \"%s\" (game/OBJ coords, the format of level.cfg x y z)", b);
    }
}

// ---- bookmarks (<game>\D2Runtime\bookmarks.txt: name section x y z) ---------------------------------
struct Mark { std::string name, section; float x, y, z; };
static std::string MarksPath() { return g_data + "\\bookmarks.txt"; }
static std::vector<Mark> LoadMarks() {
    std::vector<Mark> v; std::ifstream f(MarksPath()); std::string line;
    while (std::getline(f, line)) { std::istringstream s(line); Mark m; if (s >> m.name >> m.section >> m.x >> m.y >> m.z) v.push_back(m); }
    return v;
}
static void SaveMark(const std::string& name) {
    Pos p; if (!GetPos(p)) { Out("! no player"); return; }
    auto v = LoadMarks(); bool found = false;
    for (auto& m : v) if (m.name == name) { m = {name, CurSection(), p.x, p.y, p.z}; found = true; }
    if (!found) v.push_back({name, CurSection(), p.x, p.y, p.z});
    std::ofstream f(MarksPath());
    for (auto& m : v) f << m.name << ' ' << m.section << ' ' << m.x << ' ' << m.y << ' ' << m.z << '\n';
    Out("> mark '%s' = %s %.2f %.2f %.2f", name.c_str(), CurSection().c_str(), p.x, p.y, p.z);
}

static int g_tpDelay = 0; static Mark g_tpPending;   // teleport a few frames after a section load
static void GoMark(const std::string& name) {
    for (auto& m : LoadMarks()) if (m.name == name) {
        if (_stricmp(m.section.c_str(), CurSection().c_str()) != 0) {
            g_tpPending = m; g_tpDelay = 20; LoadSection(m.section);
        } else if (SetPos(m.x, m.y, m.z)) Out("> at mark '%s'", name.c_str());
        return;
    }
    Out("! no mark '%s' (marks: %s)", name.c_str(), MarksPath().c_str());
}

// ---- new script actions (work in any section while the hook is loaded) --------------------------------
// The game resolves a trigger record's action string with ActionLookup (bsearch in the section's own table,
// then the shared dsLevelFuncs table). Our hook answers names neither table knows. Without the hook such a
// record simply does nothing (the game's executor skips unknown names).
typedef const ActEntry*(__fastcall* LookupFn)(const char*);
static LookupFn g_origLookup;

static ActFn GameAction(const char* name) { const ActEntry* e = g_origLookup(name); return e ? e->fn : nullptr; }

// ---- save data: pickup-collected bits, key-item list, story flags ---------------------------------------
// flags+0x40D8: bit array, bit <id> = pickup <id> collected (ids 0..1699). flags+0x41B0: u8 list of the readable
// items the player carries (ids 41..99: postcards, keys), count u8 at +0x41EB. Story flags 0..99 = bits 1600..1699
// (no original or custom pickup uses 16xx; the whole block is saved, so flags survive save/continue).
static uint8_t* Flags() { return *G<uint8_t*>(A::SaveFlags); }
static bool Bit(int id) {
    uint8_t* f = Flags(); if (!f || id < 0 || id >= 0x6A4) return false;
    return ((((uint32_t*)(f + 0x40D8))[id >> 5] >> (id & 31)) & 1) != 0;
}
static void SetBit(int id, bool on) {
    uint8_t* f = Flags(); if (!f || id < 0 || id >= 0x6A4) return;
    uint32_t& w = ((uint32_t*)(f + 0x40D8))[id >> 5];
    if (on) w |= 1u << (id & 31); else w &= ~(1u << (id & 31));
}
static bool HasItem(int id) { return Bit(id); }                       // ever picked up
static bool KeyHeld(int id) {                                         // still in the inventory
    uint8_t* f = Flags(); if (!f) return false;
    uint8_t n = f[0x41EB]; if (n > 0x3B) n = 0x3B;
    for (int i = 0; i < n; ++i) if (f[0x41B0 + i] == id) return true;
    return false;
}
static bool UseKey(int id) {                                          // take it out of the inventory
    uint8_t* f = Flags(); if (!f) return false;
    uint8_t n = f[0x41EB]; if (n > 0x3B) n = 0x3B;
    for (int i = 0; i < n; ++i) if (f[0x41B0 + i] == id) {
        memmove(f + 0x41B0 + i, f + 0x41B0 + i + 1, n - i - 1); f[0x41B0 + n - 1] = 0; f[0x41EB] = n - 1; return true;
    }
    return false;
}
const int FLAG0 = 1600, NFLAGS = 100;
static bool Flag(int n) { return n >= 0 && n < NFLAGS && Bit(FLAG0 + n); }
static void SetFlag(int n, bool on) { if (n >= 0 && n < NFLAGS) SetBit(FLAG0 + n, on); }

// The game keeps the arg pointer (a door loads its target later), so every string we pass lives forever.
static const char* Intern(const std::string& s) {
    static std::vector<std::string*> pool;
    for (auto* p : pool) if (*p == s) return p->c_str();
    pool.push_back(new std::string(s)); return pool.back()->c_str();
}

// ---- key doors -------------------------------------------------------------------------------------------
// KeyDoor '<item id> <section> <entry> <lockmsg|-> [consume <flag> <unlockmsg>]'  /  undo KeyDoorOff
//   keep (no "consume"): key in the inventory = EnableDoor '<section> <entry>', else EnableLockedDoor '<lockmsg>'.
//   consume: story flag <flag> set = door. Key held, flag not set = a locked-door prompt; examining it uses up the
//   key, sets the flag, shows OPEN.<unlockmsg> ("The keycard unlocked the gate.") and turns into the door.
// Actions fire once on entering the box and the undo once on leaving (sub_14018DDD0 diffs the trigger sets).
struct KDoor {
    void* trig; const void* box; int id = -1, flag = -1; bool consume = false;
    int mode = 0;               // 0 locked, 1 door, 2 unlock prompt (key held, waiting for the examine)
    bool inside = false, swap = false;
    std::string target, lockmsg, unlockArg;   // unlockArg: own copy per door, its pointer identifies the examine
};
static std::vector<KDoor*> g_kdoors;
static KDoor* FindKDoor(void* trig) { for (auto* d : g_kdoors) if (d->trig == trig) return d; return nullptr; }

static void KDoorEnable(KDoor* d) {
    const char* what; ActFn f;
    if (d->mode == 1) { f = GameAction("EnableDoor"); what = Intern(d->target); }
    else if (d->mode == 2) { f = GameAction("EnableLockedDoor"); what = d->unlockArg.c_str(); }
    else { f = GameAction("EnableLockedDoor"); what = Intern(d->lockmsg); }
    if (f) f(d->box, d->trig, what);
}
static void KDoorDisable(KDoor* d) {
    ActFn f = GameAction(d->mode == 1 ? "DisableDoor" : "DisableLockedDoor");
    if (f) f(d->box, d->trig, "");
}
static void __fastcall ActKeyDoor(const void* box, void* trig, const char* arg) {
    std::istringstream s(arg ? arg : ""); int id = -1; std::string sec, entry, lock, word;
    s >> id >> sec >> entry >> lock;
    KDoor* d = FindKDoor(trig);
    if (!d) { d = new KDoor(); d->trig = trig; g_kdoors.push_back(d); }
    d->box = box; d->id = id; d->target = sec + " " + (entry.empty() ? "start" : entry);
    d->lockmsg = (lock == "-") ? "" : lock; d->consume = false; d->flag = -1;
    if (s >> word && word == "consume") { std::string um; d->consume = true; s >> d->flag >> um; d->unlockArg = um == "-" ? "0" : um; }
    int old = d->mode;
    if (d->consume) d->mode = Flag(d->flag) ? 1 : KeyHeld(id) ? 2 : 0;
    else d->mode = KeyHeld(id) ? 1 : 0;
    d->inside = true; d->swap = false;
    static const char* names[] = {"locked", "door", "unlock prompt"};
    Out("[keydoor] item %d %s%s -> %s (%s)", id, KeyHeld(id) ? "held" : Bit(id) ? "used up" : "missing",
        d->consume ? (Flag(d->flag) ? ", unlocked" : ", not unlocked") : "", names[d->mode],
        d->mode == 1 ? d->target.c_str() : d->mode == 2 ? ("OPEN." + d->unlockArg).c_str() : ("OPEN." + (d->lockmsg.empty() ? std::string("000") : d->lockmsg)).c_str());
    (void)old;
    KDoorEnable(d);
}
static void __fastcall ActKeyDoorOff(const void* box, void* trig, const char* arg) {
    KDoor* d = FindKDoor(trig);
    if (!d) { ActFn f = GameAction("DisableLockedDoor"); if (f) f(box, trig, arg); return; }
    KDoorDisable(d); d->inside = false; d->swap = false;
}
// Examining a locked door ends in sub_1401623C0(?, trig, "N") which shows OPEN.N. Hooked: if N is the unlock
// prompt of one of our consume doors, use the key + set the flag first, then show the message and swap to the door.
typedef void(__fastcall* ExamineFn)(void*, void*, const char*);
static ExamineFn g_origExamine;
static void __fastcall HookExamine(void* a, void* trig, const char* arg) {
    for (auto* d : g_kdoors)
        if (d->inside && d->mode == 2 && arg == d->unlockArg.c_str()) {
            UseKey(d->id); SetFlag(d->flag, true); d->swap = true;
            Out("[keydoor] unlocked: item %d used up, flag %d set -> %s", d->id, d->flag, d->target.c_str());
            break;
        }
    g_origExamine(a, trig, arg);
}
static void KDoorFrame() {           // the swap to a real door happens on the next frame (not inside the callback)
    for (auto* d : g_kdoors) if (d->swap && d->inside) { KDoorDisable(d); d->mode = 1; d->swap = false; KDoorEnable(d); }
}

// ---- random door -----------------------------------------------------------------------------------------
// RandomDoor '<section> <entry> | <section> <entry> | ...'  undo DisableDoor: picks a target on every entry.
static std::mt19937& Rng() { static std::mt19937 r((unsigned)GetTickCount64() ^ GetCurrentProcessId()); return r; }
static void __fastcall ActRandomDoor(const void* box, void* trig, const char* arg) {
    std::vector<std::string> opts; std::string a = arg ? arg : "", cur;
    for (char ch : a + "|") {
        if (ch == '|') { size_t b = cur.find_first_not_of(' '), e = cur.find_last_not_of(' ');
                         if (b != std::string::npos) opts.push_back(cur.substr(b, e - b + 1)); cur.clear(); }
        else cur += ch;
    }
    if (opts.empty()) return;
    std::string pick = opts[std::uniform_int_distribution<size_t>(0, opts.size() - 1)(Rng())];
    if (pick.find(' ') == std::string::npos) pick += " start";
    Out("[randomdoor] %zu targets -> %s", opts.size(), pick.c_str());
    ActFn f = GameAction("EnableDoor"); if (f) f(box, trig, Intern(pick));
}

// ---- story flags as actions ------------------------------------------------------------------------------
// SetFlag '<n>' / ClearFlag '<n>' (walk-in zones; undo empty). FlagDoor '<n> <section> <entry> <lockmsg|->': door
// while flag <n> is set, locked otherwise (undo KeyDoorOff works for it too: same KDoor bookkeeping).
static void __fastcall ActSetFlag(const void*, void*, const char* arg) { int n = arg ? atoi(arg) : -1; SetFlag(n, true); Out("[flag] %d set", n); }
static void __fastcall ActClearFlag(const void*, void*, const char* arg) { int n = arg ? atoi(arg) : -1; SetFlag(n, false); Out("[flag] %d cleared", n); }
// FlagDoor '<n> ...' = door while flag n is set; FlagDoor '!<n> ...' = door while flag n is NOT set (a way back that
// locks once an event sets the flag: "the door slammed shut behind you").
static void __fastcall ActFlagDoor(const void* box, void* trig, const char* arg) {
    std::istringstream s(arg ? arg : ""); std::string tok, sec, entry, lock;
    s >> tok >> sec >> entry >> lock;
    bool inv = !tok.empty() && tok[0] == '!'; int n = atoi(tok.c_str() + (inv ? 1 : 0));
    if (tok.size() <= (size_t)(inv ? 1 : 0) || !isdigit((unsigned char)tok[inv ? 1 : 0]) || n < 0 || n >= NFLAGS || sec.empty()) { Out("[flagdoor] bad argument '%s'", arg ? arg : ""); return; }
    KDoor* d = FindKDoor(trig);
    if (!d) { d = new KDoor(); d->trig = trig; g_kdoors.push_back(d); }
    bool open = Flag(n) != inv;
    d->box = box; d->id = -1; d->consume = false; d->flag = n; d->target = sec + " " + (entry.empty() ? "start" : entry);
    d->lockmsg = (lock == "-") ? "" : lock; d->mode = open ? 1 : 0; d->inside = true; d->swap = false;
    Out("[flagdoor] flag %d %s%s -> %s", n, Flag(n) ? "set" : "not set", inv ? " (door while NOT set)" : "",
        open ? d->target.c_str() : "locked");
    KDoorEnable(d);
}


// ---- camera FOV (2026-12-23) ----------------------------------------------------------------------------
// camera = *(player+8). cam+0xDE = FOV, u16 (0x1333 walk / 0x160B run; degrees = raw*360/32768 -> 54 / 62).
// SetPerspective sub_1400B5AF0(cam, fov, -, cam+E4, cam+E8, cam+EC, cam+F0). The game eases the FOV every frame
// in sub_140111D40 (sprint FOV, 9 units/frame, skipped during a hell transition): hooked, so while a custom FOV
// is active it eases to ours instead. Released -> the game's own easing brings it back.
typedef void(__fastcall* SetPerspFn)(void*, uint16_t, int, int, int, int, int);
typedef void(__fastcall* SprintFovFn)(void*, uint8_t*);
static SprintFovFn g_origSprintFov;
struct FovState { bool on = false; float from = 0, to = 0, t = 0, dur = 0; } g_fov;
static uint8_t* Camera() { uint8_t* pl = Player(); return pl ? *(uint8_t**)(pl + 8) : nullptr; }
static float FovDeg(uint16_t raw) { return raw * 360.f / 32768.f; }
static uint16_t FovRaw(float deg) { if (deg < 10) deg = 10; if (deg > 150) deg = 150; return (uint16_t)lroundf(deg * 32768.f / 360.f); }
static void SetFovRaw(uint8_t* cam, uint16_t v) {
    if (!cam || *(uint16_t*)(cam + 0xDE) == v) return;
    ((SetPerspFn)G<void>(A::SetPersp))(cam, v, 0, *(int*)(cam + 0xE4), *(int*)(cam + 0xE8), *(int*)(cam + 0xEC), *(int*)(cam + 0xF0));
}
static void StartFov(float deg, float secs) {
    uint8_t* cam = Camera();
    g_fov.from = cam ? FovDeg(*(uint16_t*)(cam + 0xDE)) : 54.f; g_fov.to = deg; g_fov.t = 0; g_fov.dur = secs > 0 ? secs : 0; g_fov.on = true;
}
static void __fastcall HookSprintFov(void* pl, uint8_t* cam) {
    if (!g_fov.on) { g_origSprintFov(pl, cam); return; }
    g_fov.t += 1.f / 60.f;
    float k = g_fov.dur > 0 ? (g_fov.t >= g_fov.dur ? 1.f : g_fov.t / g_fov.dur) : 1.f;
    k = k * k * (3 - 2 * k);                                  // smoothstep
    SetFovRaw(cam, FovRaw(g_fov.from + (g_fov.to - g_fov.from) * k));
}
// CameraFov '<degrees> [seconds]'  or  CameraFov 'default'   (walk-in; undo CameraFovOff = back to default)
static void __fastcall ActCameraFov(const void*, void*, const char* arg) {
    std::istringstream s(arg ? arg : ""); std::string v; float secs = 0; s >> v >> secs;
    if (v.empty() || v == "default") { g_fov.on = false; Out("[camera] fov default"); return; }
    StartFov((float)atof(v.c_str()), secs); Out("[camera] fov %.0f over %.1f s", g_fov.to, secs);
}
static void __fastcall ActCameraFovOff(const void*, void*, const char*) { g_fov.on = false; Out("[camera] fov default"); }

#ifdef D2_DEVHOOK
// ---- watch: which fields of player / camera change (finding roll, gravity, ...) --------------------------
struct Watch { int frames = 0, total = 0; bool cam = false; std::vector<uint16_t> first, last, mn, mx; std::vector<int> changes; } g_watch;
static const int WATCH_BYTES = 0x400;
static void WatchFrame() {
    if (g_watch.frames <= 0) return;
    uint8_t* o = g_watch.cam ? Camera() : Player();
    if (!o) { g_watch.frames = 0; return; }
    int n = WATCH_BYTES / 2;
    if (g_watch.first.empty()) {
        g_watch.first.assign((uint16_t*)o, (uint16_t*)o + n); g_watch.last = g_watch.mn = g_watch.mx = g_watch.first;
        g_watch.changes.assign(n, 0);
    } else for (int i = 0; i < n; ++i) {
        uint16_t v = ((uint16_t*)o)[i];
        if (v != g_watch.last[i]) { g_watch.changes[i]++; g_watch.last[i] = v; }
        if ((int16_t)v < (int16_t)g_watch.mn[i]) g_watch.mn[i] = v;
        if ((int16_t)v > (int16_t)g_watch.mx[i]) g_watch.mx[i] = v;
    }
    if (--g_watch.frames == 0) {
        std::vector<int> idx; for (int i = 0; i < n; ++i) if (g_watch.changes[i]) idx.push_back(i);
        std::sort(idx.begin(), idx.end(), [](int a, int b) { return g_watch.changes[a] > g_watch.changes[b]; });
        Out("[watch] %s: %zu of %d u16 fields changed in %d frames (offset: changes first -> last [min..max] signed)",
            g_watch.cam ? "camera" : "player", idx.size(), n, g_watch.total);
        for (size_t k = 0; k < idx.size() && k < 60; ++k) { int i = idx[k];
            Out("  +0x%03X: %4d  %6d -> %6d  [%6d .. %6d]", i * 2, g_watch.changes[i], (int16_t)g_watch.first[i],
                (int16_t)g_watch.last[i], (int16_t)g_watch.mn[i], (int16_t)g_watch.mx[i]); }
    }
}


#endif

// ---- camera roll / height (2026-12-23) -------------------------------------------------------------------
// Alive, the view rotation is rebuilt every frame at player+0x114 (rows right / up / back: yaw from +0x1BC, pitch
// via sub_1400BFF20) and the camera gets it through SetView sub_1400B59D0(cam+0x40, -row0, &row1, -row2, eye)
// (only caller: dsFirstPersonControl slot 1). player+0x40 / +0x68 are only used while a camera animation runs
// (player+0x70, e.g. dying) - writing them does nothing while alive (tested 2026-12-23). So SetView is hooked:
// roll = right/up rotated around forward, height = eye Y offset; on copies, the player itself is untouched.
struct Ease { bool on = false; float from = 0, to = 0, t = 0, dur = 0, cur = 0;
    float Step() { t += 1.f / 60.f; float k = dur > 0 ? (t >= dur ? 1.f : t / dur) : 1.f; k = k * k * (3 - 2 * k);
                   cur = from + (to - from) * k; return cur; }
    void Start(float target, float secs) { from = cur; to = target; t = 0; dur = secs > 0 ? secs : 0; on = true; } };
static Ease g_roll, g_lift;
static bool g_rollRelease = false, g_liftRelease = false;
typedef void(__fastcall* SetViewFn)(int32_t* out, const int32_t* right, const int32_t* up, const int32_t* fwd, const int32_t* eye);
static SetViewFn g_origSetView;
static float SwayRoll(); static float SwayLift(); extern struct Sway g_sway;
static void __fastcall HookSetView(int32_t* out, const int32_t* right, const int32_t* up, const int32_t* fwd, const int32_t* eye) {
    uint8_t* cam = Camera();
    float rollDeg = g_roll.cur + SwayRoll(), lift = g_lift.cur + SwayLift();
    if ((!g_roll.on && !g_lift.on && rollDeg == 0 && lift == 0) || !cam || (uint8_t*)out != cam + 0x40) { g_origSetView(out, right, up, fwd, eye); return; }
    int32_t r[3], u[3], e[3] = {eye[0], eye[1], eye[2]};
    float rad = rollDeg * 3.14159265f / 180.f, c = cosf(rad), sn = sinf(rad);
    for (int i = 0; i < 3; ++i) { r[i] = (int32_t)lroundf(c * right[i] + sn * up[i]); u[i] = (int32_t)lroundf(-sn * right[i] + c * up[i]); }
    e[1] += (int32_t)lroundf(lift * 4096.f);
    g_origSetView(out, r, u, fwd, e);
}
static void CameraFrame() {
    if (g_roll.on) { g_roll.Step(); if (g_rollRelease && g_roll.t >= g_roll.dur) { g_roll.on = false; g_roll.cur = 0; g_rollRelease = false; } }
    if (g_lift.on) { g_lift.Step(); if (g_liftRelease && g_lift.t >= g_lift.dur) { g_lift.on = false; g_lift.cur = 0; g_liftRelease = false; } }
}
static void RollTo(float deg, float secs) { g_rollRelease = false; g_roll.Start(deg, secs); }
static void RollOff(float secs) { g_roll.Start(0, secs > 0 ? secs : 0.5f); g_rollRelease = true; }
static void LiftTo(float m, float secs) { g_liftRelease = false; g_lift.Start(m, secs); }
static void LiftOff(float secs) { g_lift.Start(0, secs > 0 ? secs : 0.5f); g_liftRelease = true; }
// CameraRoll '<degrees> [seconds]' / 'default'   undo CameraRollOff.   CameraHeight '<metres> [seconds]' / 'default'
static void __fastcall ActCameraRoll(const void*, void*, const char* arg) {
    std::istringstream s(arg ? arg : ""); std::string v; float secs = 0; s >> v >> secs;
    if (v.empty() || v == "default") RollOff(secs); else RollTo((float)atof(v.c_str()), secs);
    Out("[camera] roll %s over %.1f s", v.c_str(), secs);
}
static void __fastcall ActCameraRollOff(const void*, void*, const char*) { RollOff(0.5f); Out("[camera] roll default"); }
static void __fastcall ActCameraHeight(const void*, void*, const char* arg) {
    std::istringstream s(arg ? arg : ""); std::string v; float secs = 0; s >> v >> secs;
    if (v.empty() || v == "default") LiftOff(secs); else LiftTo((float)atof(v.c_str()), secs);
    Out("[camera] height %s over %.1f s", v.c_str(), secs);
}
static void __fastcall ActCameraHeightOff(const void*, void*, const char*) { LiftOff(0.5f); Out("[camera] height default"); }


// ---- bizarre (2026-12-23): warps, turns, sway, shake -----------------------------------------------------
// Warp '<sx> <sy> <sz> <dx> <dy> <dz> <turn deg> <keep|drop>' (walk-in): moves the player from the zone anchor s to
// the target d. keep = the offset to s is kept (seamless, rotated by turn), drop = lands on d (height above the
// floor kept). turn also turns the view (player yaw +0xCC, u16 = 360/65536 deg; ❓ direction sign).
static void __fastcall ActWarp(const void*, void*, const char* arg) {
    std::istringstream s(arg ? arg : ""); float sx, sy, sz, dx, dy, dz, turn = 0; std::string mode = "keep";
    if (!(s >> sx >> sy >> sz >> dx >> dy >> dz)) return; s >> turn >> mode;
    Pos p; uint8_t* pl = Player(); if (!pl || !GetPos(p)) return;
    float ox = p.x - sx, oy = p.y - sy, oz = p.z - sz;
    if (mode == "drop") ox = oz = 0;
    float r = turn * 3.14159265f / 180.f, c = cosf(r), sn = sinf(r);
    float nx = dx + c * ox + sn * oz, nz = dz - sn * ox + c * oz;
    SetPos(nx, dy + oy, nz);
    if (turn != 0) *(uint16_t*)(pl + PLR_YAW) += (uint16_t)(int)lroundf(turn * 65536.f / 360.f);
    Out("[warp] %.1f %.1f %.1f -> %.1f %.1f %.1f (turn %.0f, %s)", p.x, p.y, p.z, nx, dy + oy, nz, turn, mode.c_str());
}
// Turn '<deg>' (walk-in): spins the view by deg.
static void __fastcall ActTurn(const void*, void*, const char* arg) {
    uint8_t* pl = Player(); if (!pl || !arg) return; float d = (float)atof(arg);
    *(uint16_t*)(pl + PLR_YAW) += (uint16_t)(int)lroundf(d * 65536.f / 360.f); Out("[turn] %.0f deg", d);
}
// Sway '<roll deg> <height m> <period s>' / 'off' (undo SwayOff): drunk camera, sine wobble of roll + height.
struct Sway { bool on = false; float roll = 0, height = 0, period = 3, t = 0, fade = 0; };
Sway g_sway;
static void SwayFrame() {
    if (g_sway.on) { g_sway.fade = std::min(1.f, g_sway.fade + 1.f / 90.f); }
    else if (g_sway.fade > 0) g_sway.fade = std::max(0.f, g_sway.fade - 1.f / 60.f);
    if (g_sway.fade > 0) g_sway.t += 1.f / 60.f;
}
static float SwayRoll() { return g_sway.fade * g_sway.roll * sinf(g_sway.t * 6.2831853f / g_sway.period); }
static float SwayLift() { return g_sway.fade * g_sway.height * sinf(g_sway.t * 6.2831853f / (g_sway.period * 0.5f)); }
static void __fastcall ActSway(const void*, void*, const char* arg) {
    std::istringstream s(arg ? arg : ""); std::string first; s >> first;
    if (first.empty() || first == "off") { g_sway.on = false; Out("[sway] off"); return; }
    g_sway.roll = (float)atof(first.c_str()); g_sway.height = 0; g_sway.period = 3; s >> g_sway.height >> g_sway.period;
    if (g_sway.period < 0.2f) g_sway.period = 0.2f;
    g_sway.on = true; Out("[sway] roll %.0f height %.2f period %.1f", g_sway.roll, g_sway.height, g_sway.period);
}
static void __fastcall ActSwayOff(const void*, void*, const char*) { g_sway.on = false; Out("[sway] off"); }
// Shake '<strength 1..255> [decay per frame]' (walk-in): the game's own screen shake (player+0xB6 strength,
// +0xB7 decay; dsFirstPersonControl jitters the eye with the game's LCG while +0xB6 > 0).
static void __fastcall ActShake(const void*, void*, const char* arg) {
    uint8_t* pl = Player(); if (!pl) return; std::istringstream s(arg ? arg : ""); int st = 40, dec = 1; s >> st >> dec;
    pl[0xB6] = (uint8_t)std::max(0, std::min(255, st)); pl[0xB7] = (uint8_t)std::max(1, std::min(255, dec));
    Out("[shake] %d, decay %d", st, dec);
}

#ifdef D2_DEVHOOK
// probe fall: lift the player 4 m and record every int32 field of the player for 2 s, then report the field that
// tracks the fall speed (gravity = its constant change per frame). Also floats (first 0x400 bytes).
struct Probe { int frames = 0; std::vector<std::vector<int32_t>> rows; } g_probe;
// probe output also goes to <dev>\logs\probe.txt (appended: survives game restarts), with the raw series.
static FILE* g_probeFile;
static void PO(const char* fmt, ...) {
    char buf[1024]; va_list ap; va_start(ap, fmt); vsnprintf(buf, sizeof buf, fmt, ap); va_end(ap);
    Out("%s", buf); if (g_probeFile) { fputs(buf, g_probeFile); fputc('\n', g_probeFile); }
}
static void ProbeFrame() {
    if (g_probe.frames <= 0) return;
    uint8_t* pl = Player(); if (!pl) { g_probe.frames = 0; return; }
    g_probe.rows.emplace_back((int32_t*)pl, (int32_t*)pl + 0x100);
    if (--g_probe.frames) return;
    auto& R = g_probe.rows; int n = (int)R.size(); const int posY = PLR_Y / 4;
    g_probeFile = _fsopen((g_dev + "\\logs\\probe.txt").c_str(), "a", _SH_DENYNO);
    { SYSTEMTIME st; GetLocalTime(&st); PO("==== probe %04d-%02d-%02d %02d:%02d:%02d, section %s", st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond, CurSection().c_str()); }
    PO("[probe] %d frames; player Y %.2f -> %.2f", n, R[0][posY] / 4096.f, R[n - 1][posY] / 4096.f);
    // fall speed per frame from the position: dy[t] = y[t+1]-y[t]
    for (int f = 0; f < 0x100; ++f) {
        if (f == posY) continue;
        int changes = 0; for (int t = 1; t < n; ++t) if (R[t][f] != R[t - 1][f]) ++changes;
        if (changes < 5) continue;
        // int: correlation of the field with dy; float: same on the float value
        for (int asFloat = 0; asFloat < 2; ++asFloat) {
            double sxy = 0, sxx = 0, syy = 0, mx = 0, my = 0; int m = 0;
            for (int t = 0; t + 1 < n; ++t) { double x = asFloat ? (double)*(float*)&R[t][f] : R[t][f], y = R[t + 1][posY] - R[t][posY];
                if (asFloat && !(x == x && fabs(x) < 1e6)) { m = 0; break; } mx += x; my += y; ++m; }
            if (m < 10) continue; mx /= m; my /= m;
            for (int t = 0; t + 1 < n; ++t) { double x = asFloat ? (double)*(float*)&R[t][f] : R[t][f], y = R[t + 1][posY] - R[t][posY];
                sxy += (x - mx) * (y - my); sxx += (x - mx) * (x - mx); syy += (y - my) * (y - my); }
            double cor = (sxx > 0 && syy > 0) ? sxy / sqrt(sxx * syy) : 0;
            if (fabs(cor) > 0.9) {
                double x0 = asFloat ? *(float*)&R[0][f] : R[0][f], x1 = asFloat ? *(float*)&R[std::min(n - 1, 10)][f] : R[std::min(n - 1, 10)][f];
                PO("  +0x%03X %s  cor %.3f  %.4f -> %.4f (first 10 frames, %d changes)", f * 4, asFloat ? "float" : "int  ", cor, x0, x1, changes);
            }
        }
    }
    PO("  dy per frame at frames 1,5,10,20: %d %d %d %d", R[2][posY] - R[1][posY], R[6][posY] - R[5][posY],
        R[11][posY] - R[10][posY], R[21][posY] - R[20][posY]);
    if (g_probeFile) {                  // raw series: every int32 field that changed, every 2nd frame
        for (int f = 0; f < 0x100; ++f) {
            int ch = 0; for (int t = 1; t < n; ++t) if (R[t][f] != R[t - 1][f]) ++ch;
            if (ch < 3) continue;
            fprintf(g_probeFile, "  raw +0x%03X:", f * 4);
            for (int t = 0; t < n; t += 2) fprintf(g_probeFile, " %d", R[t][f]);
            fputc('\n', g_probeFile);
        }
        fclose(g_probeFile); g_probeFile = nullptr;
    }
    R.clear();
}

static void __fastcall ActProbe(const void*, void*, const char*) {
    static ULONGLONG last = 0; ULONGLONG now = GetTickCount64();
    Pos p; if (!GetPos(p) || g_probe.frames > 0 || now - last < 8000) return;   // landing on the plate again: no loop
    last = now; SetPos(p.x, p.y + 4.f, p.z); g_probe = Probe(); g_probe.frames = 120; Out("[probe] fall: up 4 m, recording 2 s ...");
}
#endif
// ---- gravity (2026-12-23, found with the probe plate) ----------------------------------------------------
// player+0x1A4/+0x1A8/+0x1AC = velocity x/y/z, int 4.12 per frame. The game adds -16 to vy every frame in the air
// (about 14 m/s2), clamps at -516 (terminal), and vy = 0 on the ground. Gravity scale s: in the air we add
// (1 - s) * 16 back each frame (s 0.3 = moon, 2 = heavy, 0 = drift, < 0 = updraft, lifts off the ground too).
// Reset to 1 on every section change (a level sets its own again with its zone).
static float g_grav = 1.f, g_gravAcc = 0.f; static int g_gravCap = 1500; static bool g_flipped = false; static bool g_gravHold = false; static std::string g_gravSection;
// Saved debug-menu options in [flags+0x68] (debug menu code at 0x140052A35): Hide HUD 0x8000, Hide Weapon 0x10000
// (Hide Minimap 0x20000), applied with sub_140118C10(flags). The runtime hides them for a while (flip: the weapon, it
// is drawn with its own upright camera; events: the HUD) and always puts the player's own setting back: on undo, on a
// section change and - if the game was closed while hidden - at the next start (<data>\settings_restore.txt).
static void ApplySettings() { uint8_t* f = Flags(); if (f) ((void(__fastcall*)(void*))G<void>(A::ApplySettings))(f); }
struct HideBit { uint32_t mask; int saved; const char* name; };
static HideBit g_hide[2] = {{0x10000, -1, "weapon"}, {0x8000, -1, "hud"}};
static std::string RestorePath() { return g_data + "\\settings_restore.txt"; }
static void WriteRestoreFile() {
    std::string body;
    for (auto& h : g_hide) if (h.saved >= 0) body += std::string(h.name) + " " + std::to_string(h.saved) + "\n";
    if (body.empty()) { DeleteFileA(RestorePath().c_str()); return; }
    std::ofstream(RestorePath()) << body;
}
static void RestoreFrame();
static void SetHidden(int which, bool hide) {
    if (!Player()) return;                   // only in gameplay: then RestoreFrame below has already applied an old file
    RestoreFrame();                          // a file from a crashed/closed session is applied before we save anything
    uint8_t* f = Flags(); if (!f || which < 0 || which > 1) return;
    HideBit& h = g_hide[which]; uint32_t& w = *(uint32_t*)(f + 0x68);
    if (hide) { if (h.saved < 0) { h.saved = (w & h.mask) ? 1 : 0; WriteRestoreFile(); } w |= h.mask; ApplySettings(); }
    else if (h.saved >= 0) { if (h.saved) w |= h.mask; else w &= ~h.mask; h.saved = -1; ApplySettings(); WriteRestoreFile(); }
}
static void HideHand(bool hide) { SetHidden(0, hide); }
// The game was closed while something was hidden: put the player's own setting back once a game is running.
static bool g_restoreDone = false;
static void RestoreFrame() {
    if (g_restoreDone || !Player() || !Flags()) return;
    g_restoreDone = true;
    std::ifstream in(RestorePath()); if (!in) return;
    std::string name; int v; uint32_t& w = *(uint32_t*)(Flags() + 0x68); bool any = false;
    while (in >> name >> v) for (auto& h : g_hide) if (name == h.name) { if (v) w |= h.mask; else w &= ~h.mask; any = true; }
    in.close(); WriteRestoreFile();          // keeps only what THIS session has hidden right now (or deletes the file)
    if (any) { ApplySettings(); Out("[settings] restored the player's own weapon/HUD setting (the game was closed while hidden)"); }
}
// A new section: gravity, flip, hidden weapon/HUD back to normal. Runs FIRST in OnFrame, before the events of the new
// level (an onload "hud off" must not be undone by this in the same frame). Zones set g_gravSection themselves.
static std::string g_secSeen, g_flipSection; static void* g_lvlSeen = nullptr;
static void OnNewLevel();
static void SectionFrame() {
    if (!Player()) return;
    std::string sec = CurSection(); void* lvl = LevelId();
    bool newSec = sec != g_secSeen, newLvl = lvl != g_lvlSeen;
    if (!newSec && !newLvl) return;
    g_secSeen = sec; g_lvlSeen = lvl;
    SetHidden(1, false);                     // HUD hidden by an event of the old level (or before a reload)
    OnNewLevel();
    if (!newSec) return;                     // same section loaded again: its zones set gravity/flip again themselves
    if (g_flipped && g_flipSection != sec) { g_flipped = false; RollOff(0.01f); LiftOff(0.01f); SetHidden(0, false); g_gravCap = 1500; }
    if (sec == g_gravSection) return;        // a gravity/flip zone of the NEW level already ran: keep what it set
    g_gravSection = sec; if (g_grav != 1.f) Out("[gravity] new section: back to 1"); g_grav = 1.f; g_gravAcc = 0; g_gravCap = 1500;
    if (g_flipped) { g_flipped = false; RollOff(0.01f); LiftOff(0.01f); }
    SetHidden(0, false);
}
static void GravityFrame() {
    uint8_t* pl = Player(); if (!pl) return;
    if (g_grav == 1.f) return;
    int32_t& vy = *(int32_t*)(pl + 0x1A8);
    if (vy == 0 && g_grav >= 0.f) return;                     // standing: leave it to the game
    g_gravAcc += (1.f - g_grav) * 16.f;
    int add = (int)g_gravAcc; g_gravAcc -= add;
    if (vy == 0) add = std::max(add, 1);                      // updraft lifts you off the floor
    vy += add;
    if (vy > g_gravCap) vy = g_gravCap;                       // updrafts 1500 (22 m/s), flipped 516 (= falling)
}
// Gravity '<scale>' / 'default'   undo GravityOff (zones with "while")
static void __fastcall ActGravity(const void*, void*, const char* arg) {
    std::string v = arg ? arg : ""; if (v.empty() || v == "default") { g_grav = 1.f; Out("[gravity] 1 (default)"); return; }
    g_grav = (float)atof(v.c_str()); g_gravAcc = 0; g_gravSection = CurSection();   // set in this section: no reset
    if (!g_flipped) g_gravCap = 1500;
    Out("[gravity] %.2f", g_grav);
}
static void __fastcall ActGravityOff(const void*, void*, const char*) { g_grav = 1.f; Out("[gravity] 1 (left the zone)"); }

// Flip '<seconds> [eye m]' / Unflip '<seconds>': walk on the ceiling. Gravity -1 (pressed against the ceiling,
// capped at the game's own fall speed), the view rolls to 180 and the eye moves down (default -1.6 m: the player
// position is near the head, upside down the eyes belong 1.6 m below the ceiling). Section change = unflipped.
static void __fastcall ActFlip(const void*, void*, const char* arg) {
    std::istringstream s(arg ? arg : ""); float secs = 1.2f, eye = -1.6f; s >> secs >> eye;
    g_grav = -1.f; g_gravAcc = 0; g_gravCap = 516; g_gravSection = CurSection(); g_flipped = true; g_flipSection = CurSection();
    RollTo(180.f, secs); LiftTo(eye, secs); HideHand(true); Out("[flip] up over %.1f s, eye %.2f", secs, eye);
}
static void __fastcall ActUnflip(const void*, void*, const char* arg) {
    float secs = arg && *arg ? (float)atof(arg) : 0.8f; if (secs <= 0) secs = 0.8f;
    g_grav = 1.f; g_gravCap = 1500; g_flipped = false; RollOff(secs); LiftOff(secs); HideHand(false); Out("[flip] down over %.1f s", secs);
}
// ---- flipped controls (2026-12-23): upside down (roll > 90) the game's world-correct turning/strafing looks
// mirrored. sub_14010E770 (dsFirstPersonControl slot 1 calls it before the view is built) applies turn/look:
// yaw +0xCC += d, pitch +0xCE += d -> we reverse that frame's change. sub_14010F010 turns the stick floats
// player+0x9C/+0xA0 into movement -> we mirror one axis for that call (flipinput 1 = +0x9C, 2 = +0xA0, 0 = off).
typedef uint64_t(__fastcall* Fn4)(void*, void*, void*, void*);
static Fn4 g_origTurn, g_origMove;
static int g_flipInput = 1;            // 1 confirmed in game 2026-12-23
static bool FlipActive() { return g_flipped && g_roll.cur > 90.f; }
static uint64_t __fastcall HookTurn(void* pl, void* a, void* b, void* c) {
    if (!FlipActive() || pl != Player()) return g_origTurn(pl, a, b, c);
    uint8_t* p = (uint8_t*)pl; uint16_t y0 = *(uint16_t*)(p + 0xCC), p0 = *(uint16_t*)(p + 0xCE);
    uint64_t r = g_origTurn(pl, a, b, c);
    int16_t dy = (int16_t)(*(uint16_t*)(p + 0xCC) - y0), dp = (int16_t)(*(uint16_t*)(p + 0xCE) - p0);
    *(uint16_t*)(p + 0xCC) = (uint16_t)(y0 - dy); *(uint16_t*)(p + 0xCE) = (uint16_t)(p0 - dp);
    return r;
}
static uint64_t __fastcall HookMove(void* pl, void* a, void* b, void* c) {
    if (!FlipActive() || !g_flipInput || pl != Player()) return g_origMove(pl, a, b, c);
    float* axis = (float*)((uint8_t*)pl + (g_flipInput == 2 ? 0xA0 : 0x9C)); float keep = *axis;
    *axis = -keep; uint64_t r = g_origMove(pl, a, b, c); *axis = keep;
    return r;
}
// ---- jumping on the ceiling (2026-12-23). The game only jumps from a floor. We learn the jump from the first
// normal one (vy 0 -> J on the floor; the input byte at [0x1404F0A30]+0x200..+0x23F that became pressed then is
// the jump button, whatever it is bound to) and, flipped against the ceiling, push vy = -J on that button.
static int g_jumpV = 360, g_jumpByte = -1; static bool g_jumpLearned = false;
static uint8_t g_in[3][0x40]; static int32_t g_prevVy = 0, g_prevPy[2] = {0, 0};
static bool GameFocused();
static bool KeyDown(int vk) { return (GetAsyncKeyState(vk) & 0x8000) != 0; }
static void JumpFrame() {
    uint8_t* pl = Player(); uint8_t* in = *G<uint8_t*>(A::InputState); if (!pl || !in) return;
    memcpy(g_in[2], g_in[1], 0x40); memcpy(g_in[1], g_in[0], 0x40); memcpy(g_in[0], in + 0x200, 0x40);
    int32_t vy = *(int32_t*)(pl + 0x1A8), py = *(int32_t*)(pl + PLR_Y);
    if (!g_flipped && g_grav >= 0.f && g_prevVy == 0 && vy > 100 && vy < 2000) {     // a normal jump just started
        g_jumpV = vy;
        for (int k = 0; k < 0x40; ++k)
            if ((g_in[0][k] && !g_in[2][k]) || (g_in[1][k] && !g_in[2][k])) { g_jumpByte = k; break; }
        if (!g_jumpLearned) Out("[jump] learned: speed %d, button %s", g_jumpV,
                                g_jumpByte >= 0 ? ("input+0x" + std::to_string(0x200 + g_jumpByte)).c_str() : "? (Space)");
        g_jumpLearned = true;
    }
    if (g_flipped && FlipActive()) {
        bool still = abs(py - g_prevPy[0]) < 8 && abs(g_prevPy[0] - g_prevPy[1]) < 8;   // resting on the ceiling
        bool press = g_jumpByte >= 0 ? (g_in[0][g_jumpByte] && !g_in[1][g_jumpByte]) : false;
        static bool spaceWas = false; bool space = GameFocused() && KeyDown(VK_SPACE);
        if (g_jumpByte < 0) press = space && !spaceWas;
        spaceWas = space;
        if (still && press) { *(int32_t*)(pl + 0x1A8) = -g_jumpV; Out("[jump] ceiling jump (%d)", -g_jumpV); }
    }
    g_prevVy = vy; g_prevPy[1] = g_prevPy[0]; g_prevPy[0] = py;
}
// ---- walk-in message (2026-12-23 late, from the disassembly; ❓ not yet seen in game) -----------------------
// sub_1401623C0(?, trig, "N") = the locked-door examine: arg 1 is unused (rcx is only spilled), trig may be null (then
// sub_14018CC70 is skipped), N picks /<lang>/open.NNN, shown with the game's message box sub_140125390. Called through
// the trampoline (our examine hook is skipped).
static void ShowMessage(int n) {
    if (!g_origExamine || n < 0 || n > 999) return;
    char b[8]; snprintf(b, sizeof b, "%d", n);
    g_origExamine(nullptr, nullptr, Intern(b));
    Out("[message] OPEN.%03d", n);
}
static std::vector<int> g_msgQueue;               // shown on the next frame, not inside the game's trigger callback
static void __fastcall ActMessage(const void*, void*, const char* arg) { if (arg && isdigit((unsigned char)*arg)) g_msgQueue.push_back(atoi(arg)); }
static void MessageFrame() { if (g_msgQueue.empty()) return; int n = g_msgQueue.front(); g_msgQueue.erase(g_msgQueue.begin()); ShowMessage(n); }

// ---- environment fade (2026-12-23 late) ----------------------------------------------------------------------
// [Globals]+0x40 = the current environment; its +0x40 = pointer to the level's environment RECORD (record+0x14, the
// envtool layout minus 20). The game's own debug-menu sliders (sub_140050E60) edit that record and then set bit 0 of
// env+0x50 ("apply"); the game copies the record over the current environment. We do the same, eased per frame.
// (First try wrote the copy at [Globals]+0x40 itself: no visible change in game - the next apply overwrote it.)
// The record's original values are kept per level, so 'default' goes back exactly; a reload brings the file's anyway.
struct EnvField { int off; char kind; int32_t from, to; };     // kind r = RGB15 u16, h = u16, i = s32
struct EnvFade { bool on = false; float t = 0, dur = 0; std::vector<EnvField> f; std::string section; void* level = nullptr; } g_env;
static uint8_t* EnvCur() { uint8_t* g = *G<uint8_t*>(A::Globals); return g ? *(uint8_t**)(g + 0x40) : nullptr; }
static uint8_t* EnvRec() { uint8_t* e = EnvCur(); return e ? *(uint8_t**)(e + 0x40) : nullptr; }
static int32_t EnvRead(uint8_t* p, char k) { return k == 'i' ? *(int32_t*)p : (int32_t)*(uint16_t*)p; }
static void EnvWrite(uint8_t* p, char k, int32_t v) { if (k == 'i') *(int32_t*)p = v; else *(uint16_t*)p = (uint16_t)v; }
static int32_t EnvLerp(char k, int32_t a, int32_t b, float t) {
    if (k != 'r') return (int32_t)lroundf(a + (b - a) * t);
    int32_t out = a & 0x8000;                                   // keep the flag bit, ease each 5-bit channel
    for (int sh = 0; sh < 15; sh += 5) out |= (int32_t)lroundf(((a >> sh) & 31) + ((((b >> sh) & 31) - ((a >> sh) & 31)) * t)) << sh;
    return out;
}
struct EnvOrig { int off; char kind; int32_t v; };
static std::vector<EnvOrig> g_envOrig; static uint8_t* g_envOrigRec = nullptr;   // originals of the record we changed
static void EnvStart(const std::vector<std::pair<int, char>>& fields, const std::vector<int32_t>& to, float secs, bool toDefault) {
    uint8_t* rec = EnvRec(); if (!rec) { Out("[env] no environment record yet"); return; }
    if (g_envOrigRec != rec) { g_envOrig.clear(); g_envOrigRec = rec; }  // a new level (or a reload): nothing changed yet
    g_env = EnvFade(); g_env.section = CurSection(); g_env.level = nullptr; g_env.dur = secs > 0 ? secs : 0;
    if (toDefault) {
        for (auto& o : g_envOrig) g_env.f.push_back({o.off, o.kind, EnvRead(rec + o.off, o.kind), o.v});
    } else {
        for (size_t i = 0; i < fields.size(); ++i) {
            int off = fields[i].first; char k = fields[i].second;
            if (off < 0 || off > 0x3C - (k == 'i' ? 4 : 2)) continue;
            bool known = false; for (auto& o : g_envOrig) if (o.off == off) known = true;
            if (!known) g_envOrig.push_back({off, k, EnvRead(rec + off, k)});
            g_env.f.push_back({off, k, EnvRead(rec + off, k), to[i]});
        }
    }
    g_env.on = !g_env.f.empty();
    Out("[env] %zu field(s) -> %s over %.1f s", g_env.f.size(), toDefault ? "the level's own" : "new values", secs);
}
static void EnvFrame() {
    if (!g_env.on) return;
    uint8_t* e = EnvCur(); uint8_t* rec = EnvRec();
    if (!g_env.level) g_env.level = LevelId();
    if (!e || !rec || rec != g_envOrigRec || CurSection() != g_env.section || LevelId() != g_env.level) { g_env.on = false; return; }
    g_env.t += 1.f / 60.f;
    float k = g_env.dur > 0 ? std::min(1.f, g_env.t / g_env.dur) : 1.f; k = k * k * (3 - 2 * k);
    for (auto& f : g_env.f) EnvWrite(rec + f.off, f.kind, k >= 1.f ? f.to : EnvLerp(f.kind, f.from, f.to, k));
    *(uint32_t*)(e + 0x50) |= 1;                                  // "apply", as the debug menu does
    if (k >= 1.f) g_env.on = false;
}
// "env <seconds> default"  or  "env <seconds> <off>:<kind>:<value> ..." (the kit's builder writes the raw form)
static void EnvCommand(std::istringstream& s) {
    float secs = 0; std::string w;
    if (s >> w) { if (w == "default") { EnvStart({}, {}, 0.f, true); return; } secs = (float)atof(w.c_str()); }
    std::vector<std::pair<int, char>> fl; std::vector<int32_t> to; bool def = false;
    while (s >> w) {
        if (w == "default") { def = true; continue; }
        int off = -1; char kind = 0; long v = 0;
        if (sscanf_s(w.c_str(), "%d:%c:%ld", &off, &kind, 1, &v) == 3 && (kind == 'r' || kind == 'h' || kind == 'i')) {
            fl.push_back({off, kind}); to.push_back((int32_t)v);
        }
    }
    if (def) EnvStart({}, {}, secs, true); else if (!fl.empty()) EnvStart(fl, to, secs, false);
}

// ---- events (2026-12-23 late; ❓ the engine is new, its building blocks are the confirmed actions above) ------
// The kit's builder writes <game>\D2Events\<SECTION>.txt from [events] in level.cfg; a walk-in zone (or the whole
// level for "onload") runs Event '<name>' / EventOff '<name>'. File format, one block per event:
//     event <name>              once <flag>        if [not] flag <n> | [not] held <id> | [not] picked <id> | chance <p>
//     do <action ...>           leave <action ...> (run when the player leaves the zone)        end
// Actions run on the next frames (never inside the game's trigger callback), "wait <s>" pauses that event only.
// The file is re-read when it changes (hot reload) and per section. Unknown actions are logged and skipped.
struct EvCond { std::string kind; bool neg = false; int n = 0; };
struct EventDef { int once = -1; std::vector<EvCond> conds; std::vector<std::string> acts, leave; };
static std::map<std::string, EventDef> g_events;
static std::string g_evSection; static uint64_t g_evStamp = 0;
static std::string EventsPath(const std::string& sec) {
    std::string up = sec; for (auto& c : up) c = (char)toupper((unsigned char)c);
    return GameDir() + "\\D2Events\\" + up + ".txt";
}
static uint64_t FileStamp(const std::string& p) {
    WIN32_FILE_ATTRIBUTE_DATA a; if (!GetFileAttributesExA(p.c_str(), GetFileExInfoStandard, &a)) return 0;
    return ((uint64_t)a.ftLastWriteTime.dwHighDateTime << 32 | a.ftLastWriteTime.dwLowDateTime) ^ a.nFileSizeLow;
}
static void LoadEvents() {
    std::string sec = CurSection(), path = EventsPath(sec); uint64_t st = FileStamp(path);
    if (sec == g_evSection && st == g_evStamp) return;
    g_evSection = sec; g_evStamp = st; g_events.clear();
    std::ifstream f(path); std::string line, cur; int n = 0;
    while (std::getline(f, line) && n < 20000) {
        ++n; if (!line.empty() && line.back() == '\r') line.pop_back();
        std::istringstream ls(line); std::string w; ls >> w;
        if (w.empty() || w[0] == ';' || w[0] == '#') continue;
        std::string rest; std::getline(ls, rest); size_t b = rest.find_first_not_of(' '); rest = b == std::string::npos ? "" : rest.substr(b);
        if (w == "event") { cur = rest; g_events[cur] = EventDef(); continue; }
        if (cur.empty()) continue;
        EventDef& e = g_events[cur];
        if (w == "end") cur.clear();
        else if (w == "once") e.once = atoi(rest.c_str());
        else if (w == "do" && e.acts.size() < 64) e.acts.push_back(rest);
        else if (w == "leave" && e.leave.size() < 64) e.leave.push_back(rest);
        else if (w == "if") {
            std::istringstream cs(rest); EvCond c; std::string k; cs >> k;
            if (k == "not") { c.neg = true; cs >> k; }
            c.kind = k; cs >> c.n; e.conds.push_back(c);
        }
    }
    if (!g_events.empty()) Out("[event] %zu event(s) for %s", g_events.size(), sec.c_str());
}
static bool EvTest(const EvCond& c) {
    bool r = false;
    if (c.kind == "flag") r = Flag(c.n);
    else if (c.kind == "held") r = KeyHeld(c.n);
    else if (c.kind == "picked") r = Bit(c.n);
    else if (c.kind == "chance") r = std::uniform_int_distribution<int>(0, 99)(Rng()) < c.n;
    return r != c.neg;
}
struct EvRun { std::string name; std::vector<std::string> acts; size_t pc = 0; float wait = 0;   // own copy: a reload may replace g_events
               const void* box; void* trig; std::string section; void* level; };
static std::vector<EvRun> g_runs;
static bool StartRun(const std::string& name, bool leave, const void* box, void* trig) {
    auto it = g_events.find(name); if (it == g_events.end()) { Out("[event] '%s' is not in %s", name.c_str(), EventsPath(CurSection()).c_str()); return false; }
    if (g_runs.size() >= 32) { Out("[event] too many running events, '%s' skipped", name.c_str()); return false; }
    const auto& list = leave ? it->second.leave : it->second.acts;
    if (!list.empty()) g_runs.push_back({name, list, 0, 0.f, box, trig, CurSection(), nullptr});   // level bound on its first frame
    return true;
}
static bool FireEvent(const std::string& name, const void* box, void* trig) {
    LoadEvents();
    auto it = g_events.find(name); if (it == g_events.end()) { Out("[event] '%s' is not in %s", name.c_str(), EventsPath(CurSection()).c_str()); return false; }
    EventDef& e = it->second;
    if (e.once >= 0 && Flag(e.once)) { Out("[event] %s: already happened", name.c_str()); return false; }
    for (auto& c : e.conds) if (!EvTest(c)) { Out("[event] %s: condition '%s%s %d' not met", name.c_str(), c.neg ? "not " : "", c.kind.c_str(), c.n); return false; }
    if (!StartRun(name, false, box, trig)) return false;
    if (e.once >= 0) SetFlag(e.once, true);                     // set now: walking in twice can't run it twice
    Out("[event] %s", name.c_str());
    return true;
}
static int ItemArg(const std::string& w) { return atoi(w.c_str()); }
static void GameAct(const char* act, const EvRun& r, const std::string& arg) {
    if (!r.trig) { Out("[event] %s: '%s' needs a zone (run from the console: skipped)", r.name.c_str(), act); return; }
    ActFn f = GameAction(act);
    if (!f) { Out("[event] game action %s not found", act); return; }
    f(r.box, r.trig, Intern(arg));
}
// one action; returns false = stop this run (wait / level change)
static bool EvDo(EvRun& r, const std::string& a) {
    std::istringstream s(a); std::string v; s >> v;
    std::string rest; std::getline(s, rest); size_t b = rest.find_first_not_of(' '); rest = b == std::string::npos ? "" : rest.substr(b);
    std::istringstream rs(rest);
    if (v == "wait") { float t = 0; rs >> t; r.wait = std::max(0.f, std::min(t, 3600.f)); return r.wait <= 0; }
    if (v == "message") { if (!rest.empty() && isdigit((unsigned char)rest[0])) g_msgQueue.push_back(atoi(rest.c_str())); }   // after this frame's other actions
    else if (v == "flag") { std::string op; int n = -1; rs >> op >> n;
        if (n >= 0 && n < NFLAGS) { if (op == "toggle") SetFlag(n, !Flag(n)); else SetFlag(n, op == "set"); Out("[event] flag %d = %d", n, Flag(n) ? 1 : 0); } }
    else if (v == "give") { int id = ItemArg(rest); uint8_t* pl = Player();
        if (pl && id > 0 && id < 0x6A4) { SetBit(id, false); ((void(__fastcall*)(int, void*, bool))G<void>(A::GiveItem))(id, pl, true); Out("[event] gave item %d", id); } }
    else if (v == "take") { int id = ItemArg(rest); if (id > 0 && id < 0x6A4) { UseKey(id); Out("[event] took item %d", id); } }
    else if (v == "fov") ActCameraFov(nullptr, nullptr, rest.c_str());
    else if (v == "roll") ActCameraRoll(nullptr, nullptr, rest.c_str());
    else if (v == "height") ActCameraHeight(nullptr, nullptr, rest.c_str());
    else if (v == "sway") ActSway(nullptr, nullptr, rest.c_str());
    else if (v == "shake") ActShake(nullptr, nullptr, rest.c_str());
    else if (v == "turn") ActTurn(nullptr, nullptr, rest.c_str());
    else if (v == "gravity") ActGravity(nullptr, nullptr, rest.c_str());
    else if (v == "flip") ActFlip(nullptr, nullptr, rest.c_str());
    else if (v == "unflip") ActUnflip(nullptr, nullptr, rest.c_str());
    else if (v == "tp") { float x, y, z; if (rs >> x >> y >> z) { SetPos(x, y, z); Out("[event] tp %.1f %.1f %.1f", x, y, z); } }
    else if (v == "hud") { SetHidden(1, rest == "off"); Out("[event] hud %s", rest == "off" ? "hidden" : "shown"); }
    else if (v == "env") EnvCommand(rs);
    else if (v == "sound") GameAct("PlaySound", r, rest);
    else if (v == "stopsound") GameAct("StopSound", r, rest);
    else if (v == "enemy") GameAct("EnableGenerator", r, rest);
    else if (v == "music") { if (rest == "stop") GameAct("StopBGMusic", r, ""); else GameAct("PlayBGMusic", r, rest); }
    else if (v == "hide") GameAct("Hide", r, rest);
    else if (v == "show") GameAct("Unhide", r, rest);
    else if (v == "trigger") { std::string onoff, name; rs >> onoff >> name; GameAct(onoff == "off" ? "DisableTrigger" : "EnableTrigger", r, name); }
    else if (v == "game") { std::string act; rs >> act; std::string arg; std::getline(rs, arg); size_t c = arg.find_first_not_of(' ');
        arg = c == std::string::npos ? "" : arg.substr(c);
        if (!act.empty()) GameAct(act.c_str(), r, arg); }
    else if (v == "event") FireEvent(rest, r.box, r.trig);     // conditions + once count here too (r not used after)
    else if (v == "log") Out("[event] %s: %s", r.name.c_str(), rest.c_str());
    else if (v == "load") { std::string sec, entry; rs >> sec >> entry;
        if (!sec.empty()) { g_runs.clear(); LoadSection(sec + " " + (entry.empty() ? "start" : entry)); } return false; }
    else Out("[event] %s: unknown action '%s'", r.name.c_str(), a.c_str());
    return true;
}
static void EventsFrame() {
    if (g_runs.empty()) return;
    std::string sec = CurSection(); void* lvl = LevelId();
    size_t n = g_runs.size();                 // runs started during this frame (event -> event) begin next frame:
    for (size_t i = 0; i < n && i < g_runs.size();) {   // an event that starts itself can never loop inside one frame
        if (!g_runs[i].level) g_runs[i].level = lvl;      // started during a load: belongs to the level now loaded
        if (g_runs[i].section != sec || g_runs[i].level != lvl) { g_runs.erase(g_runs.begin() + i); --n; continue; }
        if (g_runs[i].wait > 0) { g_runs[i].wait -= 1.f / 60.f; if (g_runs[i].wait > 0) { ++i; continue; } }
        int guard = 0;
        while (guard++ < 64 && i < g_runs.size() && g_runs[i].pc < g_runs[i].acts.size()) {
            EvRun& r = g_runs[i];
            std::string a = r.acts[r.pc++];
            if (!EvDo(r, a)) break;                           // wait (or load: g_runs was cleared)
        }
        if (g_runs.empty()) return;
        if (i < g_runs.size() && g_runs[i].pc >= g_runs[i].acts.size() && g_runs[i].wait <= 0) { g_runs.erase(g_runs.begin() + i); --n; }
        else ++i;
    }
}
static void DropLevelState() { g_runs.clear(); g_env.on = false; g_msgQueue.clear(); }
// The undo of a trigger record gets an empty argument (levelbuild writes ''), so the zone -> event link is kept here:
// leaving a zone runs the "leave" actions of the event that zone started (only if it really ran on the way in).
static std::map<void*, std::string> g_evZone; static std::string g_evZoneSec;
static void OnNewLevel() { g_evZone.clear(); }      // SectionFrame: a new level object (also the same section again)
static void __fastcall ActEvent(const void* box, void* trig, const char* arg) {
    if (!arg || !*arg) return;
    if (g_evZoneSec != CurSection()) { g_evZone.clear(); g_evZoneSec = CurSection(); }
    if (FireEvent(arg, box, trig) && trig) g_evZone[trig] = arg; else if (trig) g_evZone.erase(trig);
}
static void __fastcall ActEventOff(const void* box, void* trig, const char* arg) {
    std::string name = arg && *arg ? arg : "";
    if (name.empty() && trig && g_evZoneSec == CurSection()) { auto z = g_evZone.find(trig); if (z != g_evZone.end()) { name = z->second; g_evZone.erase(z); } }
    if (name.empty()) return;
    LoadEvents();
    auto it = g_events.find(name); if (it != g_events.end() && !it->second.leave.empty()) StartRun(name, true, box, trig);
}

static ActEntry g_acts[] = {
    {"keydoor", &ActKeyDoor},
    {"keydooroff", &ActKeyDoorOff},
    {"randomdoor", &ActRandomDoor},
    {"setflag", &ActSetFlag},
    {"clearflag", &ActClearFlag},
    {"flagdoor", &ActFlagDoor},
    {"camerafov", &ActCameraFov},
    {"camerafovoff", &ActCameraFovOff},
    {"cameraroll", &ActCameraRoll},
    {"camerarolloff", &ActCameraRollOff},
    {"cameraheight", &ActCameraHeight},
    {"cameraheightoff", &ActCameraHeightOff},
    {"warp", &ActWarp},
    {"turn", &ActTurn},
    {"sway", &ActSway},
    {"swayoff", &ActSwayOff},
    {"shake", &ActShake},
#ifdef D2_DEVHOOK
    {"probe", &ActProbe},
#endif
    {"gravity", &ActGravity},
    {"gravityoff", &ActGravityOff},
    {"flip", &ActFlip},
    {"unflip", &ActUnflip},
    {"event", &ActEvent},
    {"eventoff", &ActEventOff},
    {"message", &ActMessage},
};
static const ActEntry* __fastcall HookLookup(const char* name) {
    const ActEntry* e = g_origLookup(name);
    if (e || !name) return e;
    for (auto& a : g_acts) if (_stricmp(a.name, name) == 0) return &a;
    return nullptr;
}

// ---- commands -----------------------------------------------------------------------------------------
static std::mutex g_cmdMx; static std::deque<std::string> g_cmds;

static void Help() {
    Out("levels:    load <section> [entry=start]   reload [entry]   (reload = hot reload after a build: rebuild, then F5)");
    Out("position:  pos   tp <x> <y> <z>   up <m>   mark <name>   go <name>   marks   show (on-screen XYZ)");
    Out("items:     has <id>   give <id>   take <id>   keys   flag [<n> [0|1]]   (story flags 0..99)");
    Out("camera:    fov / roll / height  [<value>|default [seconds]]   sway <roll> [height] [period] | off");
    Out("           shake <1..255> [decay]   turn <deg>");
    Out("physics:   gravity [<scale>|default]   flip [s] [eye] / unflip");
    Out("events:    events (this level's [events])   event <name> (run one now)   message <n>   hud on|off");
    Out("           env <seconds> default   (environment back to the level's own)");
#ifdef D2_DEVHOOK
    Out("dev:       watch [player|cam] [seconds]   probe fall   flipinput 0|1|2");
#endif
    Out("other:     menu (the game's debug menu)   log on|off (game log here)   version   help");
    if (g_hotkeys) Out("hotkeys:   F5 reload   F6 pos+copy   F7 on-screen readout   F8 go 'quick'   Ctrl+F8 mark 'quick'   F9 debug menu");
    Out("Closing this window ends the game: leave it open, quit the game normally.");
}

static std::atomic<bool> g_tail{true};
static void RunCmd(const std::string& line) {
    std::istringstream s(line); std::string c; s >> c;
    if (c.empty()) return;
    if (c == "help" || c == "?") Help();
    else if (c == "version") Out(D2_BANNER " (data: %s)", g_data.c_str());
    else if (c == "events") { LoadEvents(); Out("> %zu event(s) in %s", g_events.size(), EventsPath(CurSection()).c_str());
        for (auto& e : g_events) Out("  %-12s %zu action(s)%s%s", e.first.c_str(), e.second.acts.size(),
                                     e.second.once >= 0 ? (Flag(e.second.once) ? ", once (done)" : ", once") : "",
                                     e.second.conds.empty() ? "" : ", with conditions"); }
    else if (c == "event") { std::string n; s >> n; if (n.empty()) { Out("! event <name>"); return; } FireEvent(n, nullptr, nullptr); }
    else if (c == "message") { int n = -1; s >> n; if (n >= 0) ShowMessage(n); else Out("! message <number>"); }
    else if (c == "hud") { std::string v; s >> v; SetHidden(1, v == "off"); Out("> hud %s", v == "off" ? "hidden" : "shown"); }
    else if (c == "env") EnvCommand(s);
    else if (c == "load") { std::string sec, entry; s >> sec >> entry; if (sec.empty()) { Out("! load <section> [entry]"); return; }
                           LoadSection(sec + " " + (entry.empty() ? "start" : entry)); }   // no entry = "first door" = instant exit
    else if (c == "reload") {          // reload from "start", then put the player back where they stood
        std::string cur = CurSection(), entry; s >> entry; Pos p;
        if (cur.empty() || !GetPos(p)) { Out("! not in gameplay"); return; }
        if (entry.empty()) { g_tpPending = {"(where you were)", cur, p.x, p.y, p.z}; g_tpDelay = 20; }
        LoadSection(cur + " " + (entry.empty() ? "start" : entry)); }
    else if (c == "pos") PrintPos(true);
    else if (c == "tp") { float x, y, z; if (s >> x >> y >> z) { if (SetPos(x, y, z)) PrintPos(false); } else Out("! tp <x> <y> <z>  (game coords)"); }
    else if (c == "up") { float d = 2; s >> d; Pos p; if (GetPos(p)) { SetPos(p.x, p.y + d, p.z); PrintPos(false); } }
    else if (c == "mark") { std::string n; s >> n; SaveMark(n.empty() ? "quick" : n); }
    else if (c == "go") { std::string n; s >> n; GoMark(n.empty() ? "quick" : n); }
    else if (c == "marks") { for (auto& m : LoadMarks()) Out("  %-12s %-7s %.2f %.2f %.2f", m.name.c_str(), m.section.c_str(), m.x, m.y, m.z); }
    else if (c == "show") { uint8_t& b = *G<uint8_t>(A::ShowSection); b = !b; Out("> on-screen readout %s", b ? "on" : "off"); }
    else if (c == "menu") { uint8_t& b = *G<uint8_t>(A::MenuOpen); b = !b; Out("> debug menu %s", b ? "open" : "closed"); }
    else if (c == "has") { int id = -1; s >> id;
        Out("> item %d: %s, %s", id, HasItem(id) ? "picked up" : "never picked up", KeyHeld(id) ? "in the inventory" : "not in the inventory"); }
    else if (c == "give") {          // the debug menu's give (real inventory entry); clears the picked-up bit first
        int id = -1; s >> id; uint8_t* pl = Player();
        if (!pl || id < 0 || id >= 0x6A4) { Out("! give <id>  (in a game)"); return; }
        SetBit(id, false); ((void(__fastcall*)(int, void*, bool))G<void>(A::GiveItem))(id, pl, true);
        Out("> gave item %d (%s)", id, KeyHeld(id) ? "in the inventory" : "not listed"); }
    else if (c == "take") { int id = -1; s >> id; bool u = UseKey(id); SetBit(id, false);
        Out("> item %d: %s, picked-up bit cleared", id, u ? "removed from the inventory" : "was not in the inventory"); }
    else if (c == "keys") { uint8_t* f = Flags(); if (!f) return; std::string l;
        for (int i = 0; i < f[0x41EB] && i < 0x3B; ++i) l += " " + std::to_string(f[0x41B0 + i]);
        Out("> inventory items (41..99):%s", l.empty() ? " none" : l.c_str()); }
    else if (c == "flag") { int n = -1, v = -1; s >> n >> v;
        if (n < 0 || n >= NFLAGS) { std::string l; for (int i = 0; i < NFLAGS; ++i) if (Flag(i)) l += " " + std::to_string(i);
                                    Out("> story flags set:%s   (flag <n> [0|1])", l.empty() ? " none" : l.c_str()); return; }
        if (v >= 0) SetFlag(n, v != 0); Out("> flag %d = %d", n, Flag(n) ? 1 : 0); }
    else if (c == "fov") { std::string v; float secs = 0; s >> v >> secs; uint8_t* cam = Camera();
        if (v.empty()) { if (cam) Out("> fov %.1f deg (raw 0x%04X)%s", FovDeg(*(uint16_t*)(cam + 0xDE)), *(uint16_t*)(cam + 0xDE),
                                      g_fov.on ? ", custom" : ", game default"); return; }
        if (v == "default") { g_fov.on = false; Out("> fov back to the game's"); }
        else { StartFov((float)atof(v.c_str()), secs); Out("> fov -> %.0f deg over %.1f s", g_fov.to, secs); } }
    else if (c == "roll" || c == "height") { std::string v; float secs = 0; s >> v >> secs; bool r = c == "roll";
        if (v.empty()) { Out("> %s %.2f%s", c.c_str(), r ? g_roll.cur : g_lift.cur, (r ? g_roll.on : g_lift.on) ? " (custom)" : ""); return; }
        if (v == "default") { if (r) RollOff(secs); else LiftOff(secs); }
        else if (r) RollTo((float)atof(v.c_str()), secs); else LiftTo((float)atof(v.c_str()), secs);
        Out("> %s -> %s over %.1f s", c.c_str(), v.c_str(), secs); }
    else if (c == "gravity") { std::string v; s >> v; if (v.empty()) Out("> gravity %.2f", g_grav); else ActGravity(nullptr, nullptr, v.c_str()); }
    else if (c == "flip") { std::string rest; std::getline(s, rest); ActFlip(nullptr, nullptr, rest.c_str()); }
    else if (c == "unflip") { std::string rest; std::getline(s, rest); ActUnflip(nullptr, nullptr, rest.c_str()); }
    else if (c == "turn") { std::string v; s >> v; ActTurn(nullptr, nullptr, v.c_str()); }
    else if (c == "sway") { std::string rest; std::getline(s, rest); ActSway(nullptr, nullptr, rest.c_str()); }
    else if (c == "shake") { std::string rest; std::getline(s, rest); ActShake(nullptr, nullptr, rest.c_str()); }
    else if (c == "log") { std::string v; s >> v; g_tail = (v != "off"); Out("> game log %s", g_tail ? "on" : "off"); }
#ifdef D2_DEVHOOK
    else if (c == "probe") { std::string w; s >> w;
        if (w != "fall") { Out("! probe fall"); return; }
        Pos p; if (!GetPos(p)) { Out("! not in gameplay"); return; }
        SetPos(p.x, p.y + 4.f, p.z); g_probe = Probe(); g_probe.frames = 120; Out("> probe fall: up 4 m, recording 2 s ..."); }
    else if (c == "flipinput") { int v = -1; s >> v; if (v >= 0 && v <= 2) g_flipInput = v;
        Out("> flipped strafe mirror: %s", g_flipInput == 0 ? "off" : g_flipInput == 1 ? "+0x9C" : "+0xA0"); }
    else if (c == "watch") { std::string w; float secs = 5; s >> w >> secs;
        g_watch = Watch(); g_watch.cam = (w == "cam" || w == "camera"); g_watch.total = g_watch.frames = (int)(secs * 60);
        Out("> watching the %s for %.0f s ... (do the thing now: die, jump, fall)", g_watch.cam ? "camera" : "player", secs); }
#endif
    else Out("! unknown '%s' (help)", c.c_str());
}

static bool KeyHit(int vk) {
    static bool down[256];
    bool d = (GetAsyncKeyState(vk) & 0x8000) != 0, hit = d && !down[vk];
    down[vk] = d; return hit;
}
static bool GameFocused() { DWORD pid = 0; GetWindowThreadProcessId(GetForegroundWindow(), &pid); return pid == GetCurrentProcessId(); }

static std::atomic<bool> g_ready{false};      // set by StartThread once paths/log/console exist
static void OnFrame() {
    if (!g_ready) return;
    RestoreFrame();
    SectionFrame();
    KDoorFrame();
#ifdef D2_DEVHOOK
    WatchFrame();
    ProbeFrame();
#endif
    EventsFrame();
    MessageFrame();
    EnvFrame();
    CameraFrame();
    SwayFrame();
    GravityFrame();
    JumpFrame();
    if (g_tpDelay > 0 && --g_tpDelay == 0 && SetPos(g_tpPending.x, g_tpPending.y, g_tpPending.z))
        Out("> at mark '%s'", g_tpPending.name.c_str());
    if (g_hotkeys && GameFocused()) {
        bool ctrl = (GetAsyncKeyState(VK_CONTROL) & 0x8000) != 0;
        if (KeyHit(VK_F5)) RunCmd("reload");
        if (KeyHit(VK_F6)) RunCmd("pos");
        if (KeyHit(VK_F7)) RunCmd("show");
        if (KeyHit(VK_F8)) RunCmd(ctrl ? "mark quick" : "go quick");
        if (KeyHit(VK_F9)) RunCmd("menu");
    }
    std::deque<std::string> todo;
    { std::lock_guard<std::mutex> lk(g_cmdMx); todo.swap(g_cmds); }
    for (auto& c : todo) RunCmd(c);
}

// ---- the hook ---------------------------------------------------------------------------------------------
typedef void(__fastcall* MenuFn)(void*);
static MenuFn g_origMenu;
static void __fastcall HookMenu(void* a) {
    static bool busy = false;           // section loads pump frames and re-enter here
    if (!busy) { busy = true; OnFrame(); busy = false; }
    g_origMenu(a);
}

static void WriteAbsJmp(uint8_t* at, void* to) {
    at[0] = 0xFF; at[1] = 0x25; *(uint32_t*)(at + 2) = 0; *(void**)(at + 6) = to;  // jmp [rip+0]; dq to
}
// Detour a function whose first 15 bytes are plain instructions (no RIP-relative code): copy them into a
// trampoline that jumps back, overwrite them with a jump to `to`. Returns the trampoline (= the original).
static void* Detour(uint8_t* tgt, void* to, int len = 15) {   // len >= 14, whole instructions only
    uint8_t* tr = (uint8_t*)VirtualAlloc(nullptr, 64, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!tr) return nullptr;
    memcpy(tr, tgt, len); WriteAbsJmp(tr + len, tgt + len);
    DWORD old; VirtualProtect(tgt, len, PAGE_EXECUTE_READWRITE, &old);
    WriteAbsJmp(tgt, to); for (int i = 14; i < len; ++i) tgt[i] = 0x90;
    VirtualProtect(tgt, len, old, &old);
    FlushInstructionCache(GetCurrentProcess(), tgt, len);
    return tr;
}
// Steam 1.0.4 = PE TimeDateStamp 0x6AE2A3CD, SizeOfImage 0xC21000 (MD5 F447767220409215DC001E485C24F51A).
static bool ExeIs104() {
    uint8_t* b = (uint8_t*)g_base; if (b[0] != 'M' || b[1] != 'Z') return false;
    uint8_t* pe = b + *(int32_t*)(b + 0x3C); if (memcmp(pe, "PE\0\0", 4) != 0) return false;
    return *(uint32_t*)(pe + 8) == 0x6AE2A3CD && *(uint32_t*)(pe + 0x50) == 0xC21000;
}
static bool InstallHook() {
    if (!ExeIs104()) return false;
    uint8_t* menu = G<uint8_t>(A::MenuUpdate); uint8_t* look = G<uint8_t>(A::ActionLookup);
    uint8_t* exam = G<uint8_t>(A::ExamineLocked); uint8_t* sfov = G<uint8_t>(A::SprintFov);
    if (memcmp(menu, kPrologue, sizeof kPrologue) != 0 || memcmp(look, kLookupPrologue, sizeof kLookupPrologue) != 0 ||
        memcmp(exam, kExaminePrologue, sizeof kExaminePrologue) != 0 ||
        memcmp(sfov, kSprintFovPrologue, sizeof kSprintFovPrologue) != 0 ||
        memcmp(G<uint8_t>(A::SetView), kSetViewPrologue, sizeof kSetViewPrologue) != 0 ||
        memcmp(G<uint8_t>(A::TurnLook), kTurnPrologue, sizeof kTurnPrologue) != 0 ||
        memcmp(G<uint8_t>(A::MoveInput), kMovePrologue, sizeof kMovePrologue) != 0 ||
        strcmp(G<char>(A::XyzFormat), "X %.2f Y %.2f Z %.2f YAW %.1f") != 0) return false;
    g_origLookup = (LookupFn)Detour(look, (void*)&HookLookup);
    g_origExamine = (ExamineFn)Detour(exam, (void*)&HookExamine, 18);
    g_origSprintFov = (SprintFovFn)Detour(sfov, (void*)&HookSprintFov, 14);
    g_origSetView = (SetViewFn)Detour(G<uint8_t>(A::SetView), (void*)&HookSetView, 15);
    g_origTurn = (Fn4)Detour(G<uint8_t>(A::TurnLook), (void*)&HookTurn, 16);
    g_origMove = (Fn4)Detour(G<uint8_t>(A::MoveInput), (void*)&HookMove, 14);
    g_origMenu = (MenuFn)Detour(menu, (void*)&HookMenu);
    return g_origLookup && g_origExamine && g_origSprintFov && g_origSetView && g_origTurn && g_origMove && g_origMenu;
}

// ---- threads: console input + game log tail -----------------------------------------------------------
static DWORD WINAPI ConsoleThread(LPVOID) {
    char line[512];
    while (fgets(line, sizeof line, stdin)) {
        size_t n = strlen(line); while (n && (line[n - 1] == '\n' || line[n - 1] == '\r')) line[--n] = 0;
        std::lock_guard<std::mutex> lk(g_cmdMx); g_cmds.push_back(line);
    }
    return 0;
}

static DWORD WINAPI TailThread(LPVOID) {
    char path[MAX_PATH]; ExpandEnvironmentStringsA("%LOCALAPPDATA%\\Dementium II\\Logs\\spiller.log", path, MAX_PATH);
    Sleep(1500);                        // let the game (re)create its log first
    HANDLE h = INVALID_HANDLE_VALUE; std::string part;
    for (;;) {
        if (h == INVALID_HANDLE_VALUE) {
            h = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0, nullptr);
            if (h == INVALID_HANDLE_VALUE) { Sleep(1000); continue; }
        }
        char buf[4096]; DWORD got = 0;
        if (ReadFile(h, buf, sizeof buf, &got, nullptr) && got) {
            part.append(buf, got); size_t nl;
            while ((nl = part.find('\n')) != std::string::npos) {
                std::string l = part.substr(0, nl); if (!l.empty() && l.back() == '\r') l.pop_back();
                if (g_tail) Out("| %s", l.c_str());
                part.erase(0, nl + 1);
            }
        } else Sleep(200);
    }
}

static bool g_hooked;
// <data>\commands.txt: every line written there is run (then the file is emptied).
// `python d2mod.py build <name> --reload` writes "reload" there = hot reload without touching the game.
static DWORD WINAPI CmdFileThread(LPVOID) {
    std::string path = g_data + "\\commands.txt";
    for (;; Sleep(250)) {
        HANDLE h = CreateFileA(path.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr, OPEN_EXISTING, 0, nullptr);
        if (h == INVALID_HANDLE_VALUE) continue;
        std::string all; char buf[4096]; DWORD got;
        while (ReadFile(h, buf, sizeof buf, &got, nullptr) && got) all.append(buf, got);
        if (!all.empty()) { SetFilePointer(h, 0, nullptr, FILE_BEGIN); SetEndOfFile(h); }
        CloseHandle(h);
        std::istringstream s(all); std::string line;
        while (std::getline(s, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            if (line.empty()) continue;
            Out("[file] %s", line.c_str());
            std::lock_guard<std::mutex> lk(g_cmdMx); g_cmds.push_back(line);
        }
    }
}

// Public: <game>\D2Runtime\runtime.ini:  console = 0|1   hotkeys = 0|1 (default: same as console)   log = 0|1 (game
// log mirrored in the terminal, default 1). `python d2mod.py runtime console on|off` writes it.
// devhook: devhook.ini next to avrt.dll:  dev=<dev folder>  (default <game>\2026-12-13 DEV).
static void ReadIni() {
#ifdef D2_DEVHOOK
    std::ifstream f(GameDir() + "\\devhook.ini"); std::string line;
    while (std::getline(f, line)) { if (!line.empty() && line.back() == '\r') line.pop_back(); if (line.rfind("dev=", 0) == 0) g_dev = line.substr(4); }
#else
    std::ifstream f(g_data + "\\runtime.ini"); std::string line; int hk = -1;
    while (std::getline(f, line)) {
        line.erase(std::remove_if(line.begin(), line.end(), [](char ch) { return ch == ' ' || ch == '\t' || ch == '\r'; }), line.end());
        if (line.empty() || line[0] == ';' || line[0] == '#') continue;
        size_t eq = line.find('='); if (eq == std::string::npos) continue;
        std::string k = line.substr(0, eq), v = line.substr(eq + 1); bool on = (v == "1" || v == "on" || v == "true" || v == "yes");
        for (auto& ch : k) ch = (char)tolower((unsigned char)ch);
        if (k == "console") g_console = on; else if (k == "hotkeys") hk = on ? 1 : 0; else if (k == "log") g_tail = on;
    }
    g_hotkeys = hk < 0 ? g_console : hk == 1;
#endif
}
static void SetPaths() {                 // before any hook runs (frames can start before StartThread)
#ifdef D2_DEVHOOK
    g_dev = GameDir() + "\\2026-12-13 DEV";
    ReadIni();
    g_data = g_dev + "\\devhook"; g_logPath = g_dev + "\\logs\\devhook.log";
#else
    g_data = GameDir() + "\\D2Runtime"; g_logPath = g_data + "\\runtime.log";
    ReadIni();
#endif
    CreateDirectoryA(g_data.c_str(), nullptr);
}

static DWORD WINAPI StartThread(LPVOID) {
    CreateDirectoryA(g_data.c_str(), nullptr);
#ifdef D2_DEVHOOK
    CreateDirectoryA((g_dev + "\\logs").c_str(), nullptr);
#endif
    {
        std::lock_guard<std::mutex> lk(g_outMx);    // Out() may already be called from the game thread
        if (g_console) {
            AllocConsole(); SetConsoleTitleA(D2_BANNER " (closing this window ends the game)");
            DeleteMenu(GetSystemMenu(GetConsoleWindow(), FALSE), SC_CLOSE, MF_BYCOMMAND);   // closing it would kill the game
            FILE* f; freopen_s(&f, "CONOUT$", "w", stdout); freopen_s(&f, "CONIN$", "r", stdin);
            g_consoleReady = true;
        }
        g_log = _fsopen(g_logPath.c_str(), "w", _SH_DENYNO);
    }
    Out(D2_BANNER);
    Out(g_hooked ? "runtime active: kit level actions work" :
                   "!! this is not the Steam 1.0.4 exe: runtime NOT active, the game runs unchanged (kit runtime features do nothing)");
    if (!g_hooked) return 0;
    g_ready = true;
    CreateThread(nullptr, 0, CmdFileThread, nullptr, 0, nullptr);
    if (g_console) {
        Help();
        CreateThread(nullptr, 0, ConsoleThread, nullptr, 0, nullptr);
        CreateThread(nullptr, 0, TailThread, nullptr, 0, nullptr);
    }
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(inst);
        g_base = (uintptr_t)GetModuleHandleA(nullptr);
        char exe[MAX_PATH]; GetModuleFileNameA(nullptr, exe, MAX_PATH);
        const char* base = strrchr(exe, '\\'); base = base ? base + 1 : exe;
        if (_stricmp(base, "Dementium II.exe") != 0) return TRUE;   // only ever touch the game
        SetPaths();
        g_hooked = InstallHook();
        CreateThread(nullptr, 0, StartThread, inst, 0, nullptr);
    }
    return TRUE;
}
