"""Compile the SAME frontend, then pack deterministic gzip files into flash."""
from pathlib import Path
import argparse
import gzip
import hashlib
import json
import mimetypes
import os
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT.parents[1] / "frontend"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output-dir", type=Path, default=ROOT)
output = parser.parse_args().output_dir.resolve()
DIST = output / "build-ui"
npm_command = "npm.cmd" if os.name == "nt" else "npm"
build_env = os.environ.copy()
path = build_env.get("PATH", os.defpath)
if os.name != "nt" and not (shutil.which("node", path=path) and shutil.which(npm_command, path=path)):
    path = os.pathsep.join((str(Path.home() / ".local/bin"), path))
    build_env["PATH"] = path
npm = shutil.which(npm_command, path=path)
if not npm or not shutil.which("node", path=path):
    raise SystemExit("Web gateway build requires Node.js and npm. Install Node.js 22 and make npm available to PlatformIO.")

build = subprocess.run(
    [npm, "run", "build", "--", "--mode", "firmware", "--outDir", str(DIST), "--emptyOutDir"],
    cwd=FRONTEND, env=build_env, capture_output=True, encoding="utf-8", errors="replace",
)
# PlatformIO's Windows console may be CP1252; Vite emits Unicode checkmarks.
print((build.stdout + build.stderr).encode("ascii", errors="replace").decode("ascii"))
build.check_returncode()
types = {".js": "application/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".html": "text/html", ".png": "image/png"}
blob = bytearray()
entries = []
manifest = []
for path in sorted(DIST.rglob("*")):
    if not path.is_file() or path.suffix.lower() in {".md", ".txt", ".map"}:
        continue
    url = "/" + path.relative_to(DIST).as_posix()
    raw = path.read_bytes()
    compressed = gzip.compress(raw, mtime=0)
    zipped = len(compressed) < len(raw)
    data = compressed if zipped else raw
    mime = types.get(path.suffix, mimetypes.guess_type(path.name)[0] or "application/octet-stream")
    entries.append("{%s,%s,%d,%d,%s}" % (json.dumps(url), json.dumps(mime), len(blob), len(data), "true" if zipped else "false"))
    manifest.append({"url": url, "bytes": len(data), "sha256": hashlib.sha256(raw).hexdigest()})
    blob.extend(data)
if len(blob) > 5 * 1024 * 1024:
    raise SystemExit("UI exceeds 5 MiB flash budget; review assets or partition table")
(output / "generated").mkdir(parents=True, exist_ok=True)
(output / "inc").mkdir(exist_ok=True)
(output / "generated/web.bin").write_bytes(blob)
(output / "inc/web_assets.h").write_text(
    "/* Generated: do not edit. */\n#pragma once\n#include <stdbool.h>\n#include <stddef.h>\n"
    "typedef struct { const char *path; const char *mime; size_t offset, length; bool gzip; } web_asset_t;\n"
    "static const web_asset_t WEB_ASSETS[] = {\n" + ",\n".join(entries) + "\n};\n", encoding="utf-8")
(output / "build-ui-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
print(f"Packed {len(entries)} original UI assets into {len(blob):,} flash bytes")
