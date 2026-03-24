#!/usr/bin/env python3
from __future__ import annotations

import argparse
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set


@dataclass
class Stats:
    copied: int = 0
    skipped: int = 0
    errors: int = 0


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def app_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def parse_job_file(job_path: Path) -> Dict[str, object]:
    if not job_path.exists():
        raise FileNotFoundError(f"Job dosyasi bulunamadi: {job_path}")

    source = ""
    dest = ""
    on_conflict = "overwrite"
    includes: List[str] = []
    excludes: List[str] = []

    for raw in job_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        lower = line.lower()
        if lower.startswith("rem ") or line.startswith("#") or line.startswith("::"):
            continue

        # .bat/.cmd stili: set KEY=VALUE
        if lower.startswith("set "):
            body = line[4:].strip()
            if "=" not in body:
                continue
            key, value = body.split("=", 1)
            key = key.strip().upper()
            value = value.strip().strip('"')
        else:
            # normal stilde: KEY=VALUE
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip().upper()
            value = value.strip().strip('"')

        if key == "SOURCE":
            source = value
        elif key == "DEST":
            dest = value
        elif key == "ON_CONFLICT":
            on_conflict = value.lower()
        elif key == "COPY":
            includes.append(value)
        elif key == "SKIP":
            excludes.append(value)

    if not source:
        raise ValueError("SOURCE tanimli degil.")
    if not dest:
        raise ValueError("DEST tanimli degil.")
    if on_conflict not in {"overwrite", "skip", "rename"}:
        raise ValueError("ON_CONFLICT sadece overwrite/skip/rename olabilir.")

    return {
        "source": source,
        "dest": dest,
        "on_conflict": on_conflict,
        "includes": includes,
        "excludes": excludes,
    }


def resolve_conflict(dest_file: Path, strategy: str) -> Path | None:
    if not dest_file.exists():
        return dest_file
    if strategy == "overwrite":
        return dest_file
    if strategy == "skip":
        return None
    stem = dest_file.stem
    suffix = dest_file.suffix
    parent = dest_file.parent
    idx = 1
    while True:
        candidate = parent / f"{stem}_{idx}{suffix}"
        if not candidate.exists():
            return candidate
        idx += 1


def gather_candidates(source: Path, include_rules: List[str]) -> List[Path]:
    files: List[Path] = []
    for rule in include_rules:
        normalized_rule = rule.strip().replace("/", "\\")
        if not normalized_rule:
            continue

        if normalized_rule in {".", ".\\", "./"}:
            for p in source.rglob("*"):
                if p.is_file():
                    files.append(p.resolve())
            continue

        rule_path = source / normalized_rule
        glob_rule = normalized_rule.replace("\\", "/")
        if any(ch in normalized_rule for ch in ("*", "?", "[")):
            for p in source.rglob(glob_rule):
                if p.is_file():
                    files.append(p.resolve())
            # Kullanim kolayligi icin *.c/*.h gibi kurallari recursive de uygula.
            if "/" not in glob_rule:
                for p in source.rglob(glob_rule):
                    if p.is_file():
                        files.append(p.resolve())
        elif rule_path.is_file():
            files.append(rule_path.resolve())
        elif rule_path.is_dir():
            for p in rule_path.rglob("*"):
                if p.is_file():
                    files.append(p.resolve())
        else:
            # Kural yoksa sessizce gec; log'da bildirilecek.
            pass

    # include kurali verilmemisse varsayilan davranis: tum .c/.h + include/**
    if not include_rules:
        for p in source.rglob("*"):
            if p.is_file() and p.suffix.lower() in {".c", ".h"}:
                files.append(p.resolve())
        include_dir = source / "include"
        if include_dir.is_dir():
            for p in include_dir.rglob("*"):
                if p.is_file():
                    files.append(p.resolve())

    seen: Set[str] = set()
    unique: List[Path] = []
    for p in files:
        key = str(p).lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(p)
    return unique


def should_skip(rel_path: str, skip_rules: List[str]) -> bool:
    rel_unix = rel_path.replace("\\", "/")
    p = Path(rel_unix)
    for rule in skip_rules:
        normalized_rule = rule.strip().replace("\\", "/")
        if not normalized_rule:
            continue
        if any(ch in normalized_rule for ch in ("*", "?", "[")):
            if p.match(normalized_rule):
                return True
        elif rel_unix.lower() == normalized_rule.lower():
            return True
    return False


def run_job(job_path: Path, dry_run: bool, verbose: bool) -> int:
    cfg = parse_job_file(job_path)
    source = Path(str(cfg["source"])).resolve()
    dest = Path(str(cfg["dest"])).resolve()
    on_conflict = str(cfg["on_conflict"])
    includes = list(cfg["includes"])  # type: ignore[arg-type]
    excludes = list(cfg["excludes"])  # type: ignore[arg-type]

    if not source.exists() or not source.is_dir():
        print(f"HATA: SOURCE gecersiz: {source}")
        return 2

    candidates = gather_candidates(source, includes)
    if not candidates:
        print("Kopyalanacak aday dosya bulunamadi.")
        return 0

    if not dry_run:
        dest.mkdir(parents=True, exist_ok=True)

    stats = Stats()
    print(f"Toplam aday dosya: {len(candidates)}")

    for src in candidates:
        rel = str(src.relative_to(source))

        if should_skip(rel, excludes):
            stats.skipped += 1
            if verbose:
                print(f"[ATLANDI-RULE] {rel}")
            continue

        target = dest / rel
        chosen = resolve_conflict(target, on_conflict)
        if chosen is None:
            stats.skipped += 1
            if verbose:
                print(f"[ATLANDI-CAKISMA] {rel}")
            continue

        if verbose or dry_run:
            print(f"[KOPYA] {rel} -> {chosen.relative_to(dest)}")

        if not dry_run:
            try:
                chosen.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, chosen)
            except Exception as exc:  # noqa: BLE001
                stats.errors += 1
                print(f"[HATA] {rel}: {exc}")
                continue
        stats.copied += 1

    print(f"\nBitti. Kopyalandi: {stats.copied}, Atlandi: {stats.skipped}, Hata: {stats.errors}")
    return 0 if stats.errors == 0 else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Job dosyasindan kopyalama kurallarini okuyup dosyalari kopyalar."
    )
    parser.add_argument("job_file", nargs="?", help=".bat/.cmd/.txt job dosya yolu")
    parser.add_argument("--dry-run", action="store_true", help="Sadece onizleme yap")
    parser.add_argument("--verbose", action="store_true", help="Detayli log yaz")
    parser.add_argument(
        "--no-pause",
        action="store_true",
        help="Islem bitince Enter beklemeden cik",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    default_job = app_dir() / "copy_job.cmd"
    job_path = Path(args.job_file).resolve() if args.job_file else default_job

    if not job_path.exists():
        print(f"HATA: Job dosyasi bulunamadi: {job_path}")
        print("Ayni klasore 'copy_job.cmd' koyun veya job dosya yolunu parametre verin.")
        if not args.no_pause:
            input("\nCikmak icin Enter'a basin...")
        return 2

    code = run_job(job_path, dry_run=args.dry_run, verbose=args.verbose)
    if not args.no_pause:
        input("\nCikmak icin Enter'a basin...")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
