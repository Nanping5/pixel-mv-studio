#!/usr/bin/env python3
"""Environment & prerequisite checker for the pixel-mv-maker skill.

Cross-platform (macOS / Linux / Windows). Exits 0 if all required tools,
FFmpeg encoders (libx264, aac), and Python dependencies are available.
"""

import importlib
import json
import os
import platform
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True

REQUIRED_PY = (3, 10)
REQUIRED_BINS = ["ffmpeg", "ffprobe"]
OPTIONAL_BINS = ["rea-video"]
REQUIRED_ENCODERS = ["libx264", "aac"]
REQUIRED_PKGS = [
    ("numpy", "numpy"),
    ("scipy", "scipy"),
    ("cv2", "opencv-python-headless"),
    ("PIL", "Pillow"),
]


def check_ffmpeg_encoders(ffmpeg_bin: str) -> dict:
    res = {enc: "MISSING" for enc in REQUIRED_ENCODERS}
    if not ffmpeg_bin:
        return res
    try:
        out = subprocess.check_output(
            [ffmpeg_bin, "-hide_banner", "-encoders"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        for enc in REQUIRED_ENCODERS:
            if f" {enc} " in out or f" {enc}\n" in out:
                res[enc] = "OK"
    except Exception:
        pass
    return res


def find_pixel_or_cjk_fonts():
    found = []
    env_font = os.environ.get("PIXEL_MV_FONT")
    if env_font and os.path.isfile(env_font):
        found.append(["env", env_font])

    here = os.path.dirname(os.path.abspath(__file__))
    local_pixel = [
        os.path.normpath(os.path.join(here, "..", "assets", "fonts", "zpix.ttf")),
        os.path.join(os.path.expanduser("~"), ".cache", "pixel-mv-maker", "zpix.ttf"),
        os.path.join(os.path.expanduser("~"), ".local", "share", "fonts", "zpix.ttf"),
    ]
    for p in local_pixel:
        if os.path.isfile(p):
            found.append(["local_pixel", p])

    system = platform.system()
    if system == "Darwin":
        candidates = [
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/STHeiti Light.ttc",
            "/System/Library/Fonts/Supplemental/Songti.ttc",
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
        ]
    elif system == "Windows":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        fdir = os.path.join(windir, "Fonts")
        candidates = [
            os.path.join(fdir, "msyh.ttc"),
            os.path.join(fdir, "simhei.ttf"),
            os.path.join(fdir, "simsun.ttc"),
        ]
    else:
        candidates = [
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]

    for p in candidates:
        if os.path.isfile(p):
            found.append(["system", p])
    return found


def main():
    report = {
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "python_ok": sys.version_info >= REQUIRED_PY,
        "binaries": {},
        "encoders": {},
        "optional_binaries": {},
        "packages": {},
        "fonts": find_pixel_or_cjk_fonts(),
        "ok": True,
    }

    if not report["python_ok"]:
        report["ok"] = False

    for b in REQUIRED_BINS:
        path = shutil.which(b)
        report["binaries"][b] = path or "MISSING"
        if not path:
            report["ok"] = False

    ffmpeg_bin = shutil.which("ffmpeg")
    report["encoders"] = check_ffmpeg_encoders(ffmpeg_bin)
    if any(v != "OK" for v in report["encoders"].values()):
        report["ok"] = False

    for b in OPTIONAL_BINS:
        report["optional_binaries"][b] = shutil.which(b) or "not_installed"

    missing_pip = []
    for mod, pip_name in REQUIRED_PKGS:
        try:
            importlib.import_module(mod)
            report["packages"][mod] = "OK"
        except Exception:
            report["packages"][mod] = "MISSING"
            missing_pip.append(pip_name)
            report["ok"] = False

    if missing_pip:
        report["install_hint"] = f"pip install {' '.join(missing_pip)}"

    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
