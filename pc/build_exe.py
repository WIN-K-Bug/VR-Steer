"""
Builds WheelBridge.exe from tray_app.py + receiver.py.

    pip install -r requirements.txt
    python build_exe.py

Produces  pc/dist/WheelBridge.exe  -- a single file, no Python needed to run it.

The one non-obvious part is pyvjoy's DLL: pyvjoy loads vJoyInterface.dll from a
path relative to its own __file__, which under PyInstaller points inside the
unpacked bundle. So the DLL has to be shipped at exactly pyvjoy/utils/<arch>/
inside the exe or the vJoy feed silently falls back to print-only mode.
"""

import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "WheelBridge"


def find_pyvjoy_dll():
    """Locate the architecture-matched DLL the way pyvjoy._sdk does."""
    import pyvjoy

    pkg = os.path.dirname(pyvjoy.__file__)
    arch = "x64" if sys.maxsize > 2 ** 32 else "x86"
    dll = os.path.join(pkg, "utils", arch, "vJoyInterface.dll")
    if not os.path.exists(dll):
        raise SystemExit(f"Could not find vJoyInterface.dll at {dll}")
    return dll, f"pyvjoy/utils/{arch}"


def main():
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        raise SystemExit("PyInstaller is not installed. Run: pip install -r requirements.txt")

    dll, dll_dest = find_pyvjoy_dll()
    print(f"bundling {dll}\n       -> {dll_dest}")

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",                     # no console window
        "--name", NAME,
        "--add-data", f"{dll}{os.pathsep}{dll_dest}",
        "--add-data", f"{os.path.join(HERE, 'web')}{os.pathsep}web",
        # pystray and zeroconf pick their backends at runtime, so PyInstaller's
        # static analysis misses them.
        "--hidden-import", "pystray._win32",
        "--hidden-import", "PIL._tkinter_finder",
        "--collect-submodules", "zeroconf",
        "--distpath", os.path.join(HERE, "dist"),
        "--workpath", os.path.join(HERE, "build"),
        "--specpath", os.path.join(HERE, "build"),
        os.path.join(HERE, "tray_app.py"),
    ]

    print("\n" + " ".join(cmd) + "\n")
    result = subprocess.run(cmd, cwd=HERE)
    if result.returncode != 0:
        return result.returncode

    exe = os.path.join(HERE, "dist", f"{NAME}.exe")
    if os.path.exists(exe):
        size = os.path.getsize(exe) / (1024 * 1024)
        print(f"\nBuilt {exe}  ({size:.1f} MB)")
        print("Run it once by double-clicking to check the tray icon appears,")
        print("then run install_autostart.py to start it at login.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
