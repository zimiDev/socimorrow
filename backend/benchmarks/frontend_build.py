"""Size of each file of the production frontend build.

    cd backend && uv run python benchmarks/frontend_build.py
"""

from __future__ import annotations

import gzip
import subprocess
import time

from common import REPO, git, meta, write


def main() -> None:
    info = meta()
    started = time.perf_counter()
    subprocess.run(["npm", "run", "build"], cwd=REPO / "frontend", check=True, capture_output=True)
    seconds = time.perf_counter() - started
    dist = REPO / "frontend" / "dist"
    files = []
    for path in sorted(p for p in dist.rglob("*") if p.is_file()):
        content = path.read_bytes()
        files.append({"file": str(path.relative_to(dist)), "bytes": len(content),
                      "gzip_bytes": len(gzip.compress(content, 9, mtime=0))})
    files.sort(key=lambda f: -f["bytes"])
    write("frontend_build", info, {
        "uncommitted_frontend_files": git("status", "--porcelain", "--", "frontend", "locales").splitlines(),
        "build_seconds": round(seconds, 2), "total_bytes": sum(f["bytes"] for f in files), "files": files})


if __name__ == "__main__":
    main()
