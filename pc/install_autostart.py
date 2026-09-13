"""
Adds or removes the Startup-folder shortcut that launches WheelBridge at login.

    python install_autostart.py            install
    python install_autostart.py --remove   uninstall
    python install_autostart.py --status   just report what's there

Why the Startup folder and not a Windows Service:
a Service runs in session 0, which has no interactive desktop -- there would be
no tray icon at all, and feeding a vJoy device from session 0 is unreliable.
Everything here needs to live in your logged-in session, which is exactly what
the Startup folder gives, and it stays visible in Task Manager > Startup so it
is easy to disable later.
"""

import os
import sys

NAME = "WheelBridge"
HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(HERE, "dist", f"{NAME}.exe")


def startup_dir():
    return os.path.join(
        os.environ["APPDATA"],
        "Microsoft", "Windows", "Start Menu", "Programs", "Startup",
    )


def shortcut_path():
    return os.path.join(startup_dir(), f"{NAME}.lnk")


def install():
    if not os.path.exists(EXE):
        raise SystemExit(f"{EXE} not found. Run build_exe.py first.")

    try:
        from win32com.client import Dispatch
    except ImportError:
        raise SystemExit("pywin32 is required to create the shortcut. "
                         "Run: pip install -r requirements.txt")

    link = shortcut_path()
    shell = Dispatch("WScript.Shell")
    sc = shell.CreateShortCut(link)
    sc.Targetpath = EXE
    sc.WorkingDirectory = os.path.dirname(EXE)
    sc.Description = "WheelBridge - phone steering wheel receiver"
    sc.IconLocation = EXE
    sc.save()

    print(f"Installed: {link}")
    print(f"       -> {EXE}")
    print("\nIt will start automatically at your next login.")
    print("To disable later: python install_autostart.py --remove")
    print("(or untick it in Task Manager > Startup apps)")


def remove():
    link = shortcut_path()
    if os.path.exists(link):
        os.remove(link)
        print(f"Removed: {link}")
        print("WheelBridge will no longer start at login.")
        print("Any copy running right now keeps running -- quit it from the tray icon.")
    else:
        print(f"Nothing to remove: {link} does not exist.")


def status():
    link = shortcut_path()
    print(f"exe      : {EXE}  {'(built)' if os.path.exists(EXE) else '(NOT BUILT)'}")
    print(f"shortcut : {link}")
    print(f"autostart: {'INSTALLED' if os.path.exists(link) else 'not installed'}")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--remove":
        remove()
    elif arg == "--status":
        status()
    else:
        install()
