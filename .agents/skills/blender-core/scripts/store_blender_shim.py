#!/usr/bin/env python3
"""Make the Microsoft Store Blender usable headless with captured output.

The Store package only exposes `blender-launcher.exe`, which runs Blender but does not
forward stdout/stderr. This shim takes normal Blender CLI args, injects a --python-expr that
redirects Python's stdout/stderr to a temp file, runs the launcher, then prints that file.
Only Python-level output is captured (enough for @@JSON@@ results and tracebacks);
Blender's own C-level log lines are lost.

run_in_blender.find_blender() returns this file when only the Store launcher exists, and
run_in_blender.blender_cmd() runs it with the current Python (no cmd.exe, so args pass intact).
Usage:
  python store_blender_shim.py -b --factory-startup -P script.py -- args
  python store_blender_shim.py --version
Env: BLENDER_LAUNCHER overrides the launcher path.
Exit code: the launcher's exit code (honours --python-exit-code).
"""
import os
import subprocess
import sys
import tempfile

PY_ARGS = ("-P", "--python", "--python-expr", "--python-text", "--python-console")


def launcher():
    return os.environ.get("BLENDER_LAUNCHER") or os.path.expandvars(
        r"%LOCALAPPDATA%\Microsoft\WindowsApps\blender-launcher.exe")


def main():
    args = sys.argv[1:]
    fd, log = tempfile.mkstemp(prefix="blender_shim_", suffix=".log")
    os.close(fd)
    if args in (["--version"], ["-v"]):
        args = ["-b", "--factory-startup", "--python-expr",
                "import bpy; print('Blender', bpy.app.version_string)"]
    redirect = ("import sys; f = open(%r, 'w', encoding='utf-8', buffering=1); "
                "sys.stdout = f; sys.stderr = f" % log)
    cut = [i for i, a in enumerate(args) if a in PY_ARGS or a == "--"]
    at = cut[0] if cut else len(args)
    args = args[:at] + ["--python-expr", redirect] + args[at:]
    try:
        rc = subprocess.run([launcher(), *args]).returncode
        with open(log, encoding="utf-8", errors="replace") as f:
            sys.stdout.write(f.read())
        sys.stdout.flush()
        return rc
    finally:
        os.remove(log)


if __name__ == "__main__":
    sys.exit(main())
