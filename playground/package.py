"""Build deterministic synthetic media and package only the isolated playground."""
import argparse
import array
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parent
ADDON = ROOT / "script.streambridge.playground"


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                   check=True)


def pq(nits):
    m1, m2 = 2610 / 16384, 2523 / 32
    c1, c2, c3 = 3424 / 4096, 2413 / 128, 2392 / 128
    power = math.pow(nits / 10000, m1)
    return round(64 + 876 * math.pow((c1 + c2 * power) / (1 + c3 * power), m2))


def media(dest):
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24",
           "-t", "90", "-c:v", "libx264", "-preset", "fast", "-crf", "25",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", dest / "probe.mp4")
    # Seven vertical bars, exact ST 2084 code values in limited-range YUV420P10.
    width, height = 3840, 2160
    levels = [0, 10, 100, 203, 400, 600, 1000]
    row = array.array("H", (pq(levels[min(6, x * 7 // width)]) for x in range(width)))
    neutral = array.array("H", [512]) * (width * height // 4)
    raw = dest / "hdr.raw"
    with raw.open("wb") as f:
        for _ in range(height):
            row.tofile(f)
        neutral.tofile(f)
        neutral.tofile(f)
    ffmpeg("-f", "rawvideo", "-pixel_format", "yuv420p10le", "-video_size", "3840x2160",
           "-framerate", "1", "-i", raw, "-vf", "tpad=stop_mode=clone:stop_duration=8,fps=24",
           "-t", "8", "-c:v", "libx265", "-preset", "ultrafast", "-crf", "16",
           "-pix_fmt", "yuv420p10le", "-color_range", "tv", "-color_primaries", "bt2020",
           "-color_trc", "smpte2084", "-colorspace", "bt2020nc", "-tag:v", "hvc1",
           "-x265-params", "hdr10=1:repeat-headers=1:master-display=G(8500,39850)B(6550,2300)R(35400,14600)WP(15635,16450)L(10000000,50):max-cll=1000,400:pools=4",
           "-movflags", "+faststart", dest / "hdr10.mp4")
    raw.unlink()


def package(helper, output):
    manifest = ET.parse(ADDON / "addon.xml").getroot()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / manifest.attrib["id"]
        shutil.copytree(ADDON, target)
        (target / "bin").mkdir()
        shutil.copy2(helper, target / "bin" / "StreamBridge.Playground.exe")
        media(target)
        archive = output / (manifest.attrib["id"] + "-" + manifest.attrib["version"] + ".zip")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(target.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    z.write(f, f.relative_to(target.parent).as_posix())
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            assert target.name + "/bin/StreamBridge.Playground.exe" in z.namelist()
        print(archive)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--helper", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    package(args.helper, args.output)
