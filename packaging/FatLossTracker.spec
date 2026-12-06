# -*- mode: python ; coding: utf-8 -*-
# Builds "Fat Loss Tracker.app" with PyInstaller. Run it through packaging/build.sh.
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, ROOT)
from flt import __version__  # noqa: E402

NAME = "Fat Loss Tracker"
ARCH = os.environ.get("FLT_TARGET_ARCH") or None  # universal2 | arm64 | x86_64 | same as Python

a = Analysis(
    [os.path.join(ROOT, "desktop.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "static"), "static")],
    excludes=["tkinter", "PIL", "numbers_parser", "numpy", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=NAME, console=False, upx=False, target_arch=ARCH)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name=NAME)
app = BUNDLE(
    coll,
    name=NAME + ".app",
    icon=os.path.join(ROOT, "assets", "icon.icns"),
    bundle_identifier="io.github.fatlosstracker",
    version=__version__,
    info_plist={
        "CFBundleName": NAME,
        "CFBundleDisplayName": NAME,
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": __version__,
        "CFBundleDevelopmentRegion": "en",
        "LSMinimumSystemVersion": "11.0",
        "LSApplicationCategoryType": "public.app-category.healthcare-fitness",
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,
    },
)
