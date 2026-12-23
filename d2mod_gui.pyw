r"""D2 Mod Kit window. Double-click this file (or: python d2mod_gui.pyw).

Every button runs the same command as d2mod.py would (shown in the log), so the window and the
command line always do the same thing. Python 3 with tkinter (comes with the normal python.org installer).
"""
import os, sys
sys.dont_write_bytecode = True               # same rule as d2mod.py: never run cached bytecode from the kit
sys.pycache_prefix = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "D2ModKit", "pycache")
import configparser, queue, re, subprocess, threading, webbrowser
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

KIT = os.path.dirname(os.path.abspath(__file__))
LEVELS = os.path.join(KIT, "levels")
PACKS = os.path.join(KIT, "packs")
SCRIPT = os.path.join(KIT, "d2mod.py")
AUTO = "(the level with start_here = true)"

def kit_info():
    """VERSION and SUPPORT_URL from d2mod.py (one place to change them)"""
    try:
        src = open(SCRIPT, encoding="utf-8").read()
        v = re.search(r'^VERSION = "([^"]*)"', src, re.M); u = re.search(r'^SUPPORT_URL = "([^"]*)"', src, re.M)
        return (v.group(1) if v else ""), (u.group(1).strip() if u else "")
    except OSError:
        return "", ""

def python_exe():
    """python.exe (not pythonw.exe) so the tools' output can be read"""
    p = sys.executable
    if p.lower().endswith("pythonw.exe"):
        q = p[:-len("pythonw.exe")] + "python.exe"
        if os.path.exists(q):
            return q
    return p

def read_cfg(path):
    c = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
    c.read(path, encoding="utf-8-sig")
    return c

def kit_paths():
    c = read_cfg(os.path.join(KIT, "kit.cfg"))
    return dict(c["paths"]) if c.has_section("paths") else {}

def levels():
    out = []
    if not os.path.isdir(LEVELS):
        return out
    inst = {f[:-4].lower() for f in os.listdir(os.path.join(KIT, "_installed"))} if os.path.isdir(os.path.join(KIT, "_installed")) else set()
    for f in os.listdir(LEVELS):
        p = os.path.join(LEVELS, f, "level.cfg")
        if not os.path.isfile(p):
            continue
        try:
            L = read_cfg(p)["level"]
            sec = L.get("section", "").strip().lower()
            out.append(dict(folder=f, section=sec, exit_to=L.get("exit_to", "").strip().lower(),
                            start=L.get("start_here", "false").strip().lower() == "true", installed=sec in inst))
        except Exception:
            out.append(dict(folder=f, section="?", exit_to="", start=False, installed=False))
    return sorted(out, key=lambda lv: (lv["section"], lv["folder"]))     # story order (by section)

class App:
    def __init__(self, root):
        self.root = root
        self.version, self.support_url = kit_info()
        root.title(f"D2 Mod Kit {self.version}".strip())
        self.k = k = root.winfo_fpixels("1i") / 96.0          # screen scaling (1.0 = 100 %, 1.5 = 150 %)
        root.geometry(f"{int(1150 * k)}x{int(760 * k)}"); root.minsize(int(900 * k), int(600 * k))
        self.q = queue.Queue()
        self.proc = None
        self.after_run = None
        self.buttons = []

        top = ttk.Frame(root, padding=6); top.pack(fill="x")
        self.game_lbl = ttk.Label(top, text=""); self.game_lbl.pack(side="left")
        self.btn(top, "Setup / change game folder...", self.setup, side="right")
        if self.support_url:                                  # stays clickable while a command runs
            ttk.Button(top, text="Buy me a coffee", command=lambda: webbrowser.open(self.support_url)).pack(side="right", padx=8)

        body = ttk.PanedWindow(root, orient="horizontal"); body.pack(fill="both", expand=True)
        left = ttk.Frame(body, padding=6); body.add(left, weight=1)
        right = ttk.Frame(body, padding=6); body.add(right, weight=2)

        # button groups first, packed at the bottom: they stay visible, the list above shrinks
        btns = ttk.Frame(left); btns.pack(side="bottom", fill="x")
        # levels list
        ttk.Label(left, text="Your levels (levels\\)").pack(anchor="w")
        lst = ttk.Frame(left); lst.pack(fill="both", expand=True)
        cols = ("section", "start", "installed", "exit_to")
        self.tree = ttk.Treeview(lst, columns=cols, height=6, selectmode="extended")
        self.tree.heading("#0", text="folder"); self.tree.column("#0", width=int(150 * k))
        for c_, w in zip(cols, (70, 45, 65, 70)):
            self.tree.heading(c_, text=c_.replace("_", " ")); self.tree.column(c_, width=int(w * k), anchor="center")
        tys = ttk.Scrollbar(lst, command=self.tree.yview); self.tree["yscrollcommand"] = tys.set
        tys.pack(side="right", fill="y"); self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.open_folder())

        g = ttk.LabelFrame(btns, text="Selected level", padding=4); g.pack(fill="x", pady=4)
        for i, (t, fn) in enumerate((("Build + install", self.build), ("Check", self.check_sel),
                                     ("Open in Blender", self.open_blend), ("Open folder", self.open_folder),
                                     ("Pack (share)", self.pack), ("Uninstall", self.uninstall_sel))):
            self.btn(g, t, fn, grid=(i // 3, i % 3))
        g = ttk.LabelFrame(btns, text="Campaign (all rooms linked from the start level)", padding=4); g.pack(fill="x", pady=4)
        ttk.Label(g, text="Start level:").grid(row=0, column=0, sticky="e")
        self.start_var = tk.StringVar(value=AUTO)
        self.start_box = ttk.Combobox(g, textvariable=self.start_var, state="readonly")
        self.start_box.grid(row=0, column=1, columnspan=2, sticky="ew", padx=2, pady=2)
        for i, (t, fn) in enumerate((("Check campaign", self.camp_check), ("Build campaign", self.camp_build),
                                     ("Pack campaign", self.camp_pack))):
            self.btn(g, t, fn, grid=(1, i))
        g = ttk.LabelFrame(btns, text="Kit", padding=4); g.pack(fill="x", pady=4)
        for i, (t, fn) in enumerate((("New level...", self.new_level), ("Install a pack...", self.install_pack),
                                     ("Uninstall ALL", self.uninstall_all), ("Check all levels", self.check_all),
                                     ("Game parts (scn2obj)...", self.parts), ("Texture catalogue", self.textures),
                                     ("Music list", lambda: self.run(["music", "list"])), ("Installed", lambda: self.run(["list"])),
                                     ("Open packs folder", lambda: self.open_path(PACKS)), ("Guide", lambda: self.open_path(os.path.join(KIT, "D2ModKit_Guide.html") if os.path.exists(os.path.join(KIT, "D2ModKit_Guide.html")) else os.path.join(KIT, "GUIDE.txt"))))):
            self.btn(g, t, fn, grid=(i // 3, i % 3))
        g = ttk.LabelFrame(btns, text="Runtime (key doors, flags, events, camera, gravity) + safety", padding=4); g.pack(fill="x", pady=4)
        for i, (t, fn) in enumerate((("Install runtime", lambda: self.run(["runtime", "install"])),
                                     ("Remove runtime", lambda: self.run(["runtime", "uninstall"])),
                                     ("Runtime status", lambda: self.run(["runtime", "status"])),
                                     ("Terminal ON", lambda: self.run(["runtime", "console", "on"])),
                                     ("Terminal OFF", lambda: self.run(["runtime", "console", "off"])),
                                     ("Verify kit (signed)", lambda: self.run(["verify"])))):
            self.btn(g, t, fn, grid=(i // 3, i % 3))

        # log
        bar = ttk.Frame(right); bar.pack(fill="x")
        self.status = ttk.Label(bar, text="ready"); self.status.pack(side="left")
        self.stop_btn = ttk.Button(bar, text="Stop", command=self.stop, state="disabled"); self.stop_btn.pack(side="right")
        ttk.Button(bar, text="Clear", command=lambda: self.log.delete("1.0", "end")).pack(side="right")
        self.log = tk.Text(right, wrap="word", font=("Consolas", 9), bg="#111", fg="#ddd", insertbackground="#ddd")
        ys = ttk.Scrollbar(right, command=self.log.yview); self.log["yscrollcommand"] = ys.set
        ys.pack(side="right", fill="y"); self.log.pack(fill="both", expand=True)
        for tag, col in (("err", "#ff6b6b"), ("warn", "#ffb347"), ("ok", "#7bd88f"), ("cmd", "#6cb6ff")):
            self.log.tag_configure(tag, foreground=col)

        self.refresh()
        self.root.after(100, self.pump)

    # ---------------------------------------------------------------- helpers
    def btn(self, parent, text, fn, side=None, grid=None):
        b = ttk.Button(parent, text=text, command=fn)
        if grid:
            b.grid(row=grid[0], column=grid[1], sticky="ew", padx=2, pady=2); parent.columnconfigure(grid[1], weight=1)
        else:
            b.pack(side=side or "left", padx=2)
        self.buttons.append(b)
        return b

    def refresh(self):
        k = kit_paths()
        game = k.get("game", "")
        self.game_lbl.config(text=f"Game folder: {game}" if game else "Game folder: not set - press Setup first")
        sel = set(self.selected())
        self.tree.delete(*self.tree.get_children())
        for lv in levels():
            iid = self.tree.insert("", "end", iid=lv["folder"], text=lv["folder"],
                                   values=(lv["section"].upper(), "yes" if lv["start"] else "", "yes" if lv["installed"] else "", lv["exit_to"]))
            if lv["folder"] in sel:
                self.tree.selection_add(iid)
        self.start_box["values"] = [AUTO] + [lv["folder"] for lv in levels()]

    def selected(self):
        return list(self.tree.selection())

    def one(self):
        s = self.selected()
        if len(s) != 1:
            messagebox.showinfo("D2 Mod Kit", "Select one level in the list first.")
            return None
        return s[0]

    def write(self, text):
        tag = None
        if re.search(r"\bERROR|FAILED|Traceback|Error:", text): tag = "err"
        elif re.search(r"(?i)\bwarning", text): tag = "warn"
        elif re.search(r"^(done:|Campaign built|installed:|Setup done|0 error)", text): tag = "ok"
        elif text.startswith("> "): tag = "cmd"
        self.log.insert("end", text, tag); self.log.see("end")

    def run(self, args, stdin=None, then=None):
        if self.proc:
            messagebox.showinfo("D2 Mod Kit", "Still running, wait or press Stop."); return
        self.write("\n> python d2mod.py " + " ".join(f'"{a}"' if " " in a else a for a in args) + "\n")
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen([python_exe(), "-u", SCRIPT] + args, cwd=KIT, env=env, creationflags=flags,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace")
        if stdin:
            self.proc.stdin.write(stdin)
        self.proc.stdin.close()
        self.after_run = then
        for b in self.buttons:
            b.state(["disabled"])
        self.stop_btn.state(["!disabled"]); self.status.config(text="running: " + " ".join(args))
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()

    def reader(self, p):
        for line in p.stdout:
            self.q.put(line)
        p.wait(); self.q.put(None)

    def pump(self):
        try:
            while True:
                x = self.q.get_nowait()
                if x is None:
                    code = self.proc.returncode if self.proc else 0
                    self.proc = None
                    for b in self.buttons:
                        b.state(["!disabled"])
                    self.stop_btn.state(["disabled"])
                    self.status.config(text="ready" if code == 0 else f"finished with errors (code {code})")
                    self.refresh()
                    if self.after_run and code == 0:
                        f, self.after_run = self.after_run, None; f()
                else:
                    self.write(x)
        except queue.Empty:
            pass
        self.root.after(80, self.pump)

    def stop(self):
        if self.proc:
            self.proc.kill(); self.write("(stopped)\n")

    def open_path(self, p):
        if not os.path.exists(p) and not os.path.splitext(p)[1]:
            os.makedirs(p, exist_ok=True)                # e.g. packs\ before the first pack
        if os.path.exists(p):
            os.startfile(p)

    # ---------------------------------------------------------------- actions
    def setup(self):
        game = filedialog.askdirectory(title="The folder with 'Dementium II.exe' and 'rom.zar'")
        if not game:
            return
        if not os.path.exists(os.path.join(game, "rom.zar")):
            messagebox.showerror("D2 Mod Kit", "No rom.zar in that folder."); return
        self.run(["setup"], stdin=os.path.normpath(game) + "\n\n")

    def build(self):
        s = self.selected()
        if not s:
            return self.one()
        self.chain_run([["build", f] for f in s])

    def check_sel(self):
        s = self.selected()
        if s: self.run(["check"] + s)
        else: self.check_all()

    def check_all(self):
        self.run(["check"])

    def open_folder(self):
        f = self.one()
        if f: self.open_path(os.path.join(LEVELS, f))

    def open_blend(self):
        f = self.one()
        if not f:
            return
        d = os.path.join(LEVELS, f)
        blends = [x for x in os.listdir(d) if x.lower().endswith(".blend")]
        if not blends:
            messagebox.showinfo("D2 Mod Kit", f"No .blend in levels\\{f}."); return
        exe = kit_paths().get("blender", "")
        target = os.path.join(d, f + ".blend") if f + ".blend" in blends else os.path.join(d, blends[0])
        if exe and os.path.exists(exe):
            subprocess.Popen([exe, "--disable-autoexec", target])   # never run scripts embedded in a .blend
        else:                                    # opening it through Windows would use Blender's own auto-run setting
            messagebox.showinfo("D2 Mod Kit", "Blender is not set up for the kit, so it can't open the .blend safely "
                                "(with scripts in it switched off).\nRun Setup and give the path of blender.exe, or open "
                                "it yourself in Blender:\n" + target)

    def pack(self):
        f = self.one()
        if f: self.run(["pack", f], then=lambda: self.open_path(PACKS))

    def uninstall_sel(self):
        s = self.selected()
        if not s:
            return self.one()
        if messagebox.askyesno("D2 Mod Kit", "Remove from the game: " + ", ".join(s) + "?\n(your source files stay)"):
            self.chain_run([["uninstall", f] for f in s])

    def chain_run(self, cmds):
        """run several commands one after another"""
        if not cmds:
            return
        self.run(cmds[0], then=lambda: self.chain_run(cmds[1:]))

    def uninstall_all(self):
        if messagebox.askyesno("D2 Mod Kit", "Remove EVERY kit level from the game and restore its original files?\n"
                                             "(your levels\\ folders stay)"):
            self.run(["uninstall", "--all"])

    def start_arg(self):
        v = self.start_var.get()
        return [] if v == AUTO else [v]

    def camp_check(self):
        self.run(["campaign"] + self.start_arg() + ["--check"])

    def camp_build(self):
        self.run(["campaign"] + self.start_arg())

    def camp_pack(self):
        self.run(["pack", "--campaign"] + self.start_arg(), then=lambda: self.open_path(PACKS))

    def install_pack(self):
        p = filedialog.askopenfilename(title="A level or campaign pack", initialdir=PACKS if os.path.isdir(PACKS) else KIT,
                                       filetypes=[("D2 mod packs", "*.d2mod.zip"), ("zip", "*.zip")])
        if p:
            self.run(["install", p])

    def new_level(self):
        name = simpledialog.askstring("New level", "Folder name (letters, digits, _):", parent=self.root)
        if not name:
            return
        if not re.fullmatch(r"[A-Za-z0-9_]+", name):
            messagebox.showerror("D2 Mod Kit", "Use only letters, digits and _."); return
        used = {lv["section"] for lv in levels()}
        sug = next(f"t{a}_{b:03d}" for a in range(3, 10) for b in range(1000) if f"t{a}_{b:03d}" not in used)
        sec = simpledialog.askstring("New level", "Section (letter digit _ three digits):", initialvalue=sug, parent=self.root)
        if not sec:
            return
        if not re.fullmatch(r"[a-z]\d_\d{3}", sec.lower()):
            messagebox.showerror("D2 Mod Kit", "Section must look like t5_000."); return
        if sec.lower() in used:
            messagebox.showerror("D2 Mod Kit", f"{sec} is already used by another level."); return
        self.run(["new", name, "--section", sec.lower()])

    def parts(self):
        lv = simpledialog.askstring("Game parts", "Game level to extract as Blender parts (e.g. V0_000, P0_042, A0_000):",
                                    parent=self.root)
        if lv:
            self.run(["parts", lv.strip()], then=lambda: self.open_path(os.path.join(LEVELS, "parts")))

    def textures(self):
        self.run(["textures"], then=lambda: self.open_path(os.path.join(LEVELS, "textures.html")))

def main():
    try:                                    # sharp text on scaled screens (125 %, 150 % ...)
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except tk.TclError:
        pass
    app = App(root)
    if "--selftest" in sys.argv:          # opens, runs `check`, prints the log, closes
        app.run(["check"])
        def wait():
            if app.proc or not app.q.empty():
                root.after(200, wait)
            else:
                print(app.log.get("1.0", "end")); print("levels listed:", len(app.tree.get_children())); root.destroy()
        root.after(500, wait)
    root.mainloop()

if __name__ == "__main__":
    main()
