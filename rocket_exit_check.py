#!/usr/bin/env python3
"""Read-only export preflight. Never extract, install, execute, or contact a service."""
import argparse
import json
import re
import stat
import sys
import zipfile
import zlib
from pathlib import Path, PurePosixPath

MAX_ZIP = 32 * 1024 * 1024
MAX_ENTRIES = 2500
MAX_TOTAL = 96 * 1024 * 1024
MAX_TEXT = 512 * 1024
MAX_SCAN = 10 * 1024 * 1024
SKIP = {".git", "node_modules", "dist", ".next", "build", "coverage"}
EXT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte"}
LOCKS = {
    "package-lock.json": "npm", "npm-shrinkwrap.json": "npm",
    "pnpm-lock.yaml": "pnpm", "yarn.lock": "yarn",
    "bun.lock": "bun", "bun.lockb": "bun",
}
NAME = r"[A-Za-z_][A-Za-z0-9_]*"
REF = re.compile(r"\b(?:process\.env|import\.meta\.env)\.(" + NAME + r")\b")
DYNAMIC = re.compile(r"\b(?:process\.env|import\.meta\.env)\s*\[")
DECL = re.compile(r"^\s*(?:export\s+)?(" + NAME + r")\s*=", re.M)
ENV_EXAMPLES = {".env.example", ".env.sample", ".env.template", "env.example.json", "env.sample.json"}
DANGEROUS = {"preinstall", "install", "postinstall", "prepare"}

class InvalidArchive(Exception):
    """Carries only a fixed public reason, not input strings."""

def _unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise InvalidArchive("duplicate_json_key")
        value[key] = item
    return value

def json_object(source):
    try:
        value = json.loads(source, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        raise InvalidArchive("invalid_json")
    if not isinstance(value, dict):
        raise InvalidArchive("invalid_json_shape")
    return value

def entries_of(z):
    entries = z.infolist()
    if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_TOTAL:
        raise InvalidArchive("archive_budget_exceeded")
    files, seen, kinds = {}, set(), {}
    for e in entries:
        raw = e.orig_filename
        parts = raw.removesuffix("/").split("/")
        if (len(raw) > 512 or not parts or
            any(p in {"", ".", ".."} or p.endswith((" ", ".")) or
                any(ord(ch) < 32 or ch in '\\:<>|?*"' for ch in p) for p in parts)):
            raise InvalidArchive("unsafe_member_name")
        mode = stat.S_IFMT(e.external_attr >> 16)
        if mode not in (0, stat.S_IFREG, stat.S_IFDIR) or e.flag_bits & 1:
            raise InvalidArchive("unsupported_member_type")
        if e.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
            raise InvalidArchive("unsupported_compression")
        key = tuple(p.casefold() for p in parts)
        if key in seen:
            raise InvalidArchive("colliding_members")
        seen.add(key)
        for depth in range(1, len(key)):
            parent = key[:depth]
            if kinds.get(parent) == "file":
                raise InvalidArchive("file_directory_conflict")
            kinds[parent] = "dir"
        if not e.is_dir():
            if kinds.get(key) == "dir":
                raise InvalidArchive("file_directory_conflict")
            kinds[key] = "file"
            files[tuple(parts)] = e
        else:
            if kinds.get(key) == "file":
                raise InvalidArchive("file_directory_conflict")
            kinds[key] = "dir"
    return files

def read_text(z, e):
    if e.file_size > MAX_TEXT:
        raise InvalidArchive("text_budget_exceeded")
    with z.open(e) as f:
        raw = f.read(MAX_TEXT + 1)
    if len(raw) > MAX_TEXT:
        raise InvalidArchive("text_budget_exceeded")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InvalidArchive("unsupported_text_encoding")

def in_project(path):
    return not SKIP.intersection(path[:-1])

def inspect(path):
    with path.open("rb") as f:
        f.seek(0, 2)
        if f.tell() > MAX_ZIP:
            raise InvalidArchive("archive_budget_exceeded")
        f.seek(0)
        with zipfile.ZipFile(f) as z:
            return inspect_entries(z, entries_of(z))

def inspect_entries(z, files):
    packages = [p for p in files if p[-1] == "package.json" and in_project(p)]
    if not packages:
        return {"format": "unsupported", "status": "review", "findings": ["no_node_manifest"]}
    depth = min(map(len, packages))
    roots = [p for p in packages if len(p) == depth]
    if len(roots) != 1:
        return {"format": "unsupported", "status": "review", "findings": ["multiple_project_roots"]}
    manifest = roots[0]
    base = manifest[:-1]
    selected = {p[len(base):]: e for p, e in files.items()
                if p[:len(base)] == base and in_project(p[len(base):])}
    pkg = json_object(read_text(z, files[manifest]))
    scripts = pkg.get("scripts", {})
    if not isinstance(scripts, dict) or any(not isinstance(v,str) for v in scripts.values()):
        raise InvalidArchive("invalid_scripts_shape")
    findings = set()
    if len(packages) > 1 or "workspaces" in pkg:
        findings.add("monorepo_manual_review")
    lock_names = sorted({LOCKS[p[-1]] for p in selected
                         if len(p) == 1 and p[-1] in LOCKS})
    lock_count = sum(len(p) == 1 and p[-1] in LOCKS for p in selected)
    if not lock_count:
        findings.add("lockfile_missing")
    elif lock_count > 1:
        findings.add("multiple_lockfiles")
    manager = pkg.get("packageManager")
    if isinstance(manager, str) and lock_names and manager.split("@",1)[0] not in lock_names:
        findings.add("lockfile_manager_mismatch")
    if not any(scripts.get(key,"").strip() for key in ("start","dev","build","preview")):
        findings.add("no_known_build_or_run_script")
    if DANGEROUS.intersection(scripts):
        findings.add("install_hooks_require_review")
    declared, refs = set(), set()
    dynamic = False
    skipped = scanned = consumed = 0
    for p, e in sorted(selected.items()):
        name = p[-1].lower()
        if name not in ENV_EXAMPLES and (name == "env.json" or name == ".env" or name.startswith(".env.")):
            findings.add("possible_private_config_present")
            continue
        example = name in ENV_EXAMPLES
        if not example and PurePosixPath(name).suffix not in EXT:
            continue
        if e.file_size > MAX_TEXT or consumed + e.file_size > MAX_SCAN:
            skipped += 1
            continue
        consumed += e.file_size
        try:
            body = read_text(z, e)
        except InvalidArchive as err:
            if str(err) != "unsupported_text_encoding":
                raise
            skipped += 1
            continue
        scanned += 1
        if example:
            if name.endswith(".json"):
                declared.update(k for k in json_object(body) if re.fullmatch(NAME,k))
            else:
                declared.update(DECL.findall(body))
        else:
            refs.update(REF.findall(body))
            dynamic |= bool(DYNAMIC.search(body))
    if refs - declared:
        findings.add("env_references_absent_from_templates")
    if dynamic:
        findings.add("dynamic_env_references")
    if skipped:
        findings.add("scan_incomplete")
    return {
        "format": "node_project_zip", "status": "review" if findings else "static_checks_passed",
        "package_managers_from_locks": lock_names,
        "counts": {"scanned_text_files": scanned, "skipped_text_files": skipped,
                   "env_refs": len(refs), "template_keys": len(declared),
                   "env_refs_not_in_template": len(refs-declared)},
        "findings": sorted(findings),
        "not_verified": ["build", "deployment", "runtime_services", "domain_cutover", "secret_absence"],
    }

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="owned/authorized project ZIP")
    args = parser.parse_args(argv)
    try:
        report = inspect(args.archive)
    except InvalidArchive as e:
        report = {"status": "invalid_input", "findings": [str(e)]}
    except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, ValueError, zlib.error):
        report = {"status": "invalid_input", "findings": ["unreadable_archive"]}
    print(json.dumps(report, indent=2, ensure_ascii=True, sort_keys=True))
    return {"static_checks_passed": 0, "review": 3, "invalid_input": 2}[report["status"]]

if __name__ == "__main__":
    sys.exit(main())
