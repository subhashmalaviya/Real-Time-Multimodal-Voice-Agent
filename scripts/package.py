"""Build a submission archive from an explicit allowlist; exclude credentials."""
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ["app", "web", "scripts", "tests", "docs", "benchmarks", "demo"]
FILES = ["README.md", "LICENSE", "requirements.txt", "requirements-dev.txt", "requirements-lock.txt", "pyproject.toml",
         ".env.example", ".gitignore", ".dockerignore", "Dockerfile", "compose.yaml", "SUBMISSION.md"]


def main():
    paths = [ROOT / name for name in FILES]
    for folder in FOLDERS:
        paths.extend(path for path in (ROOT / folder).rglob("*") if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc")
    missing = [str(path.relative_to(ROOT)) for path in paths if not path.is_file()]
    if missing:
        raise SystemExit(f"Missing submission files: {missing}")
    manifest = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(paths)}
    destination = ROOT / "dist" / "pulse-topcoder-submission.zip"
    destination.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(paths):
            archive.write(path, "pulse/" + str(path.relative_to(ROOT)))
        archive.writestr("pulse/MANIFEST.sha256.json", json.dumps(manifest, indent=2) + "\n")
    with zipfile.ZipFile(destination) as archive:
        assert archive.testzip() is None
        assert all("/.env" not in name or name.endswith(".env.example") for name in archive.namelist())
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix(".zip.sha256").write_text(f"{digest}  {destination.name}\n")
    print(f"{destination}\n{len(paths)} files; {destination.stat().st_size:,} bytes\nSHA256 {digest}")


if __name__ == "__main__":
    main()
