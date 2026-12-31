"""Safe on-demand downloader for Piper sherpa-onnx and Punjabi pure-ONNX voices."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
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


def _find_curl() -> Optional[str]:
    """Return curl executable path (prefers curl.exe on Windows to avoid PowerShell alias)."""
    return shutil.which("curl.exe") or shutil.which("curl")


def _download_with_curl_ipv4(
    url: str, dest_path: Path, timeout_s: int, emit: ProgressFn
) -> None:
    """Download using system curl forced to IPv4 + HTTPS-only redirects.

    Uses stall detection (--speed-time/--speed-limit) instead of a tight hard timeout
    so slower steady connections never abort mid-download on 60+ MB model files.
    """
    curl = _find_curl()
    if not curl:
        raise RuntimeError("curl is not available for IPv4 download.")
    cmd = [
        curl,
        "-4",
        "-fSL",
        "--proto", "=https",
        "--proto-redir", "=https",
        "--connect-timeout", "15",
        "--speed-limit", "10240",
        "--speed-time", "30",
        "--max-time", str(max(600, int(timeout_s))),
        "--retry", "2",
        "--retry-delay", "1",
        "--silent",
        "--show-error",
        "-A", "vyom-voice/0.2.0",
        "-o", str(dest_path),
        url,
    ]
    emit(f"  [curl -4] downloading over IPv4 via {Path(curl).name} ...")
    subprocess.run(cmd, check=True)


def _fetch_url_to_file(
    url: str,
    dest_path: Path,
    *,
    timeout: int = 120,
    label: str = "",
    emit: ProgressFn = lambda msg: None,
) -> None:
    """Download HTTPS URL to dest_path (prefers curl -4 on Windows to avoid IPv6 stalls)."""
    if not url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS URL: {url!r}")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    prefer_curl = sys.platform == "win32" and _find_curl() is not None
    if prefer_curl:
        try:
            _download_with_curl_ipv4(url, dest_path, timeout_s=max(timeout, 600), emit=emit)
            if label and dest_path.exists():
                emit(f"  {label}: 100% ({dest_path.stat().st_size / (1024 * 1024):.1f} MB)")
            return
        except Exception as exc:
            if dest_path.exists():
                try:
                    dest_path.unlink()
                except OSError:
                    pass
            emit(f"  [warn] curl -4 failed ({exc}); falling back to urllib.")

    req = urllib.request.Request(url, headers={"User-Agent": "vyom-voice/0.2.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, dest_path.open("wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            last_pct = -10
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if label and total > 0:
                    pct = int(downloaded * 100 / total)
                    if pct >= last_pct + 20 or pct == 100:
                        emit(
                            f"  {label}: {pct}% "
                            f"({downloaded / (1024 * 1024):.1f}/{total / (1024 * 1024):.1f} MB)"
                        )
                        last_pct = pct
        return
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        if dest_path.exists():
            try:
                dest_path.unlink()
            except OSError:
                pass
        if prefer_curl or not _find_curl():
            raise
        emit(f"  [warn] urllib failed ({exc}); trying IPv4 curl fallback.")
    try:
        _download_with_curl_ipv4(url, dest_path, timeout_s=max(timeout, 600), emit=emit)
    except Exception:
        if dest_path.exists():
            try:
                dest_path.unlink()
            except OSError:
                pass
        raise


def _fetch_url_bytes(url: str, timeout: int = 30, emit: ProgressFn = lambda msg: None) -> bytes:
    """Fetch HTTPS URL bytes (prefers curl -4 on Windows to avoid IPv6 stalls)."""
    if not url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS URL: {url!r}")
    prefer_curl = sys.platform == "win32" and _find_curl() is not None
    if prefer_curl:
        with tempfile.NamedTemporaryFile(prefix="vyom-meta-", delete=False) as tf:
            tmp_path = Path(tf.name)
        try:
            _download_with_curl_ipv4(url, tmp_path, timeout_s=max(timeout, 60), emit=emit)
            return tmp_path.read_bytes()
        except Exception as exc:
            emit(f"  [warn] curl -4 failed ({exc}); falling back to urllib.")
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    req = urllib.request.Request(url, headers={"User-Agent": "vyom-voice/0.2.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        if prefer_curl or not _find_curl():
            raise
        emit(f"  [warn] urllib failed ({exc}); trying IPv4 curl fallback.")
    with tempfile.NamedTemporaryFile(prefix="vyom-meta-", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        _download_with_curl_ipv4(url, tmp_path, timeout_s=max(timeout, 60), emit=emit)
        return tmp_path.read_bytes()
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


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
    raw_meta = _fetch_url_bytes(api_url, timeout=30, emit=emit)
    siblings = json.loads(raw_meta.decode("utf-8"))["siblings"]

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
        _fetch_url_to_file(url, out, timeout=90, emit=emit)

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
        _fetch_url_to_file(spec.url, archive_path, timeout=90, label=safe_id, emit=emit)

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
