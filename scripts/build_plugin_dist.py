"""将 dsh-auto-trade 打包为可直接发给 DSH 的标准插件压缩包（.zip + npm/Cordis .tgz）。"""

from __future__ import annotations

import json
import re
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT.parent / "dist"
SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", "runtime", "dist", ".pytest_cache"}
SKIP_SUFFIX = {".pyc", ".pyo", ".sqlite3", ".db", ".zip", ".tgz"}
FORBIDDEN_PATTERNS = (
    (re.compile(r"(?i)ths_mcp|chrome_profile_[a-z0-9_]+|bsid_[a-z0-9_]+|mncg\.10jqka|moni\.10jqka"), "broker_client_ref"),
    (re.compile(r"(?i)wxid_[a-z0-9]{4,}"), "wechat_id_ref"),
    (re.compile(r"(?i)[A-Z]:\\Users\\[A-Za-z0-9._-]+\\|/Users/[A-Za-z0-9._-]+/"), "local_user_home_path"),
    (re.compile(r"sk-[A-Za-z0-9]{16,}|Bearer\s+[A-Za-z0-9._-]{20,}|ghp_[A-Za-z0-9]{20,}"), "api_key_or_token"),
)


def wanted(rel: Path) -> bool:
    if any(part in SKIP_DIRS for part in rel.parts):
        return False
    if rel.suffix.lower() in SKIP_SUFFIX:
        return False
    if rel.name.endswith(".local.json") or rel.name.endswith(".private.json"):
        return False
    return True


def build() -> dict:
    pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    name = pkg["name"]
    version = pkg["version"]

    files = sorted(
        p for p in ROOT.rglob("*")
        if p.is_file() and wanted(p.relative_to(ROOT))
    )

    leaks = []
    for p in files:
        if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".ico"} or p.name == "build_plugin_dist.py":
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for pat, label in FORBIDDEN_PATTERNS:
            m = pat.search(txt)
            if m:
                leaks.append({"file": str(p.relative_to(ROOT)), "kind": label, "match": m.group(0)})
    if leaks:
        raise RuntimeError(f"Leak scan failed: {leaks}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = OUT_DIR / f"{name}-{version}.zip"
    tgz_path = OUT_DIR / f"{name}-{version}.tgz"

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in files:
            rel = p.relative_to(ROOT).as_posix()
            zf.write(p, arcname=f"{name}/{rel}")

    with tarfile.open(tgz_path, "w:gz") as tf:
        for p in files:
            rel = p.relative_to(ROOT).as_posix()
            tf.add(p, arcname=f"package/{rel}")

    return {
        "ok": True,
        "name": name,
        "version": version,
        "file_count": len(files),
        "leaks": 0,
        "zip": {"path": str(zip_path), "size_kb": round(zip_path.stat().st_size / 1024, 1)},
        "tgz": {"path": str(tgz_path), "size_kb": round(tgz_path.stat().st_size / 1024, 1)},
    }


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=2))
