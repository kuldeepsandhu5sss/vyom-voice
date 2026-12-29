"""Safe on-demand downloader for Piper sherpa-onnx and Punjabi pure-ONNX voices."""

from __future__ import annotations

import json
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from .voices import (
    PRESET_VOICES,
    PUNJABI_HF_REPO,
    VOICE_ALIASES,
    find_model_files,
    get_models_dir,
    get_voice_dir,
    is_indic_tiny_installed,
    is_voice_installed,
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


def _safe_rel_path(rel: str, dest_dir: Path) -> Path:
    p = Path(rel)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError(f"Refusing unsafe remote path: {rel!r}")
    target = (dest_dir.resolve() / p).resolve()
    try:
        target.relative_to(dest_dir.resolve())
    except ValueError as exc:
        raise ValueError(f"Remote path escapes destination: {rel!r}") from exc
    return target


def _download_indic_tiny_punjabi(
    target_dir: Path, force: bool, emit: ProgressFn
) -> Path:
    """Download pure-ONNX files + lightweight runtime from Hugging Face (no PyTorch weights)."""
    if not force and is_indic_tiny_installed(target_dir):
        emit(
            f"[skip] punjabi-vyom (diljot-vyom & simrat-vyom) already installed "
            f"({directory_size_mb(target_dir)} MB)"
        )
        return target_dir

    api_url = f"https://huggingface.co/api/models/{PUNJABI_HF_REPO}"
    emit(f"[download] punjabi-vyom metadata: {api_url}")
    req = urllib.request.Request(api_url, headers={"User-Agent": "vyom-voice/0.2.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        siblings = json.loads(resp.read().decode("utf-8"))["siblings"]

    wanted = [
        s["rfilename"]
        for s in siblings
        if s["rfilename"] in ("config.json", "LICENSE.md", "MANIFEST.json")
        or s["rfilename"].startswith("onnx/")
        or s["rfilename"].startswith("indic_tiny_tts/")
    ]
    if force and target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    for idx, rel in enumerate(wanted, 1):
        out = _safe_rel_path(rel, target_dir)
        if not force and out.exists() and out.stat().st_size > 0:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/{PUNJABI_HF_REPO}/resolve/main/{rel}"
        if idx == 1 or rel.startswith("onnx/") or idx == len(wanted):
            emit(f"  [{idx}/{len(wanted)}] {rel}")
        freq = urllib.request.Request(url, headers={"User-Agent": "vyom-voice/0.2.0"})
        with urllib.request.urlopen(freq, timeout=180) as fresp, out.open("wb") as fp:
            shutil.copyfileobj(fresp, fp, length=1024 * 256)

    emit(
        f"[ready] punjabi-vyom (diljot-vyom + simrat-vyom) installed at "
        f"{target_dir} ({directory_size_mb(target_dir)} MB)"
    )
    return target_dir


def download_voice(
    voice_id: str,
    models_dir: Optional[Path] = None,
    force: bool = False,
    log: Optional[ProgressFn] = None,
) -> Path:
    """Download and safely install a preset voice model into models_dir."""
    emit = log or (lambda msg: None)
    raw = voice_id.strip().lower()
    canonical = VOICE_ALIASES.get(raw, raw)
    safe_id = validate_voice_id(canonical)
    if safe_id not in PRESET_VOICES:
        valid = ", ".join(PRESET_VOICES.keys())
        raise ValueError(f"Unknown preset voice {voice_id!r}. Valid presets: {valid}")
    spec = PRESET_VOICES[safe_id]
    base = get_models_dir(models_dir)
    base.mkdir(parents=True, exist_ok=True)
    target_dir = get_voice_dir(safe_id, base)

    if spec.engine == "indic_tiny_onnx":
        return _download_indic_tiny_punjabi(target_dir, force=force, emit=emit)

    if not force and is_voice_installed(spec, base):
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
            spec.url, headers={"User-Agent": "vyom-voice/0.2.0"}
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
    raw = voice_id.strip().lower()
    canonical = VOICE_ALIASES.get(raw, raw)
    target_dir = get_voice_dir(canonical, models_dir)
    if not target_dir.exists():
        return False
    shutil.rmtree(target_dir)
    return True
