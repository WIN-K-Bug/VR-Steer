"""
Builds installer/VRSteer-Setup.exe from VRSteer.iss.

    python installer\\build_installer.py

Prerequisites (checked and reported before anything runs):
  1. pc/dist/WheelBridge.exe   -- produce it with:  python pc\\build_exe.py
  2. vJoySetup.exe in the repo root
  3. Inno Setup 6, for the ISCC.exe compiler:
        winget install JRSoftware.InnoSetup
     Inno Setup is needed only to BUILD the installer. Running the resulting
     VRSteer-Setup.exe needs nothing at all.
"""

import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

ISS = os.path.join(HERE, "VRSteer.iss")
WHEELBRIDGE = os.path.join(ROOT, "pc", "dist", "WheelBridge.exe")
VJOY = os.path.join(ROOT, "vJoySetup.exe")
OUTPUT = os.path.join(HERE, "VRSteer-Setup.exe")


def find_iscc():
    found = shutil.which("ISCC.exe") or shutil.which("iscc")
    if found:
        return found
    candidates = [
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     "Inno Setup 6", "ISCC.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                     "Inno Setup 6", "ISCC.exe"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def main():
    problems = []

    if not os.path.exists(WHEELBRIDGE):
        problems.append(
            f"Missing {WHEELBRIDGE}\n"
            f"    Build it first:  python pc\\build_exe.py"
        )
    if not os.path.exists(VJOY):
        problems.append(
            f"Missing {VJOY}\n"
            f"    Download vJoySetup.exe and put it in the repo root."
        )

    iscc = find_iscc()
    if iscc is None:
        problems.append(
            "Inno Setup 6 not found (ISCC.exe).\n"
            "    Install it with:  winget install JRSoftware.InnoSetup\n"
            "    or from https://jrsoftware.org/isdl.php\n"
            "    (needed only to build the installer, not to run it)"
        )

    if problems:
        print("Cannot build yet:\n")
        for p in problems:
            print("  - " + p + "\n")
        return 1

    for path, label in ((WHEELBRIDGE, "WheelBridge.exe"), (VJOY, "vJoySetup.exe")):
        print(f"bundling {label:18s} {os.path.getsize(path) / (1024 * 1024):6.1f} MB")
    print(f"compiler {'ISCC':18s} {iscc}\n")

    result = subprocess.run([iscc, ISS], cwd=HERE)
    if result.returncode != 0:
        return result.returncode

    if os.path.exists(OUTPUT):
        size = os.path.getsize(OUTPUT) / (1024 * 1024)
        print(f"\nBuilt {OUTPUT}  ({size:.1f} MB)")
        print("That single file is everything a new PC needs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
