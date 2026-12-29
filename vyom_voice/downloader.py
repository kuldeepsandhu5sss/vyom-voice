"""Safe on-demand downloader and extractor for Piper sherpa-onnx voice archives."""

from __future__ import annotations

import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from .voices import (
    PRESET_VOICES,
    find_model_files,
    get_models_dir,
    get_voice_dir,
    validate_voice_id,
)

ProgressFn = Callable[[str], None]


def directory_size_mb(path: Path) -> float:
    """Compute total disk usage of a directory in MiB."""
    if not path.exists():
        return 0.0
    total = 0
    for item in path.rglob("*"):
        if item.is_file():
            total += item.stat().st_size
    return round(total / (1024 * 1024), 1)


def _safe_extract_tar(archive_path: Path, dest_dir: Path) -> None:
    """Extract tar.bz2 archive while blocking path traversal, symlinks, and hardlinks."""
    dest_resolved = dest_dir.resolve()
    with tarfile.open(archive_path, mode="r:bz2") as tf:
        for member in tf.getmembers():
            if member.issym() or member.islnk() or member.isdev():
                raise ValueError(f"Refusing unsafe tar entry: {member.name!r}")
            member_path = Path(member.name)
            if member_path.is_absolute() or ".." in member_path.parts:
                raise ValueError(f"Refusing unsafe tar path: {member.name!r}")
            target = (dest_resolved / member_path).resolve()
            try:
                target.relative_to(dest_resolved)
            except ValueError as exc:
                raise ValueError(
                    f"Tar entry escapes extraction root: {member.name!r}"
                ) from exc
        if hasattr(tarfile, "data_filter"):
            tf.extractall(dest_resolved, filter="data")
        else:
            tf.extractall(dest_resolved)


def _locate_extracted_root(extract_dir: Path) -> Path:
    """Find the folder containing *.onnx + tokens.txt inside an extracted archive."""
    if find_model_files(extract_dir) is not None:
        return extract_dir
    for child in sorted(extract_dir.iterdir()):
        if child.is_dir() and find_model_files(child) is not None:
            return child
    raise ValueError(
        f"Extracted archive under {extract_dir} did not contain a valid Piper model "
        "(expected *.onnx, tokens.txt, and espeak-ng-data/)."
    )


def download_voice(
    voice_id: str,
    models_dir: Optional[Path] = None,
    force: bool = False,
    log: Optional[ProgressFn] = None,
) -> Path:
    """Download and safely install a preset voice model into models_dir."""
    emit = log or (lambda msg: None)
    safe_id = validate_voice_id(voice_id.strip().lower())
    if safe_id not in PRESET_VOICES:
        valid = ", ".join(PRESET_VOICES.keys())
        raise ValueError(f"Unknown preset voice {voice_id!r}. Valid presets: {valid}")
    spec = PRESET_VOICES[safe_id]
    base = get_models_dir(models_dir)
    base.mkdir(parents=True, exist_ok=True)
    target_dir = get_voice_dir(safe_id, base)

    if not force and find_model_files(target_dir) is not None:
        emit(f"[skip] {safe_id} already installed ({directory_size_mb(target_dir)} MB)")
        return target_dir

    if not spec.url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS model URL: {spec.url!r}")

    with tempfile.TemporaryDirectory(prefix="vyom-voice-", dir=base) as tmp:
        tmp_path = Path(tmp)
        archive_path = tmp_path / spec.archive
        extract_dir = tmp_path / "extracted"
        extract_dir.mkdir()

        emit(f"[download] {safe_id}: {spec.url}")
        req = urllib.request.Request(
            spec.url, headers={"User-Agent": "vyom-voice/0.1.0"}
        )
        with urllib.request.urlopen(req, timeout=120) as resp, archive_path.open("wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            last_pct = -10
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if total > 0:
                    pct = int(downloaded * 100 / total)
                    if pct >= last_pct + 20 or pct == 100:
                        emit(
                            f"  {safe_id}: {pct}% "
                            f"({downloaded / (1024 * 1024):.1f}/{total / (1024 * 1024):.1f} MB)"
                        )
                        last_pct = pct

        emit(f"[extract] {safe_id} ...")
        _safe_extract_tar(archive_path, extract_dir)
        extracted_root = _locate_extracted_root(extract_dir)

        if target_dir.exists():
            shutil.rmtree(target_dir)
        shutil.move(str(extracted_root), str(target_dir))

    emit(f"[ready] {safe_id} installed at {target_dir} ({directory_size_mb(target_dir)} MB)")
    return target_dir


def remove_voice(voice_id: str, models_dir: Optional[Path] = None) -> bool:
    """Delete an installed voice directory safely. Returns True if removed."""
    target_dir = get_voice_dir(voice_id, models_dir)
    if not target_dir.exists():
        return False
    shutil.rmtree(target_dir)
    return True
