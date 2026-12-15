"""Duplicate console output into log files from inside Python, so runs need no PowerShell pipe.
(2026-11-27: `python ... 2>&1 | Tee-Object` froze a smoke run in Windows PowerShell 5.1; the same run finished
in 12 s without the pipe. Scripts now log themselves and are run with a plain command.)
PI 2026-11-27 (D-60): every run log is ALSO written to the project-level logs/ folder, one file per run."""
import os, sys, time


class _Tee:
    def __init__(self, console, *files): self.console, self.files = console, files
    def write(self, s):
        try: self.console.write(s)
        except UnicodeEncodeError: self.console.write(s.encode("ascii", "replace").decode())
        for f in self.files: f.write(s); f.flush()
        return len(s)
    def flush(self):
        self.console.flush()
        for f in self.files: f.flush()
    def isatty(self): return False


def start(path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.makedirs(os.path.join(root, "logs"), exist_ok=True)
    name = os.path.splitext(os.path.basename(sys.argv[0] or "run"))[0] or "run"
    f = open(path, "a", encoding="utf-8")
    g = open(os.path.join(root, "logs", f"{name}_{time.strftime('%Y%m%d-%H%M%S')}.log"), "a", encoding="utf-8")
    head = f"\n===== run started {time.strftime('%Y-%m-%d %H:%M:%S')} | {' '.join(sys.argv)} | result log: {os.path.abspath(path)}\n"
    for h in (f, g): h.write(head); h.flush()
    sys.stdout = _Tee(sys.__stdout__, f, g); sys.stderr = _Tee(sys.__stderr__, f, g)
    return path
