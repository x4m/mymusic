"""Compute non-sequential descriptors of local audio. No service access."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess

import numpy as np

if __package__:
    from .import_local import EXTENSIONS, fingerprint
    from .inventory import load_index, save
else:
    from import_local import EXTENSIONS, fingerprint
    from inventory import load_index, save

RATE = 16000
FRAME = 512
HOP = 256
BANDS = 40
CODECS = {"audio/mp3": "mp3", "audio/mpeg": "mp3", "audio/wav": "wav",
          "audio/x-wav": "wav", "audio/flac": "flac", "audio/mp4": "mov",
          "audio/ogg": "ogg", "audio/aiff": "aiff"}
VERSION = "acoustic-v1"


@lru_cache(maxsize=1)
def filters():
    # Triangular filters equally spaced in mel, and a DCT with the level term omitted.
    edges = 700 * np.expm1(np.linspace(np.log1p(40/700), np.log1p(7800/700), BANDS + 2))
    freq = np.fft.rfftfreq(FRAME, 1/RATE)[:, None]
    left = (freq - edges[:-2]) / (edges[1:-1] - edges[:-2])
    right = (edges[2:] - freq) / (edges[2:] - edges[1:-1])
    bank = np.maximum(0, np.minimum(left, right))
    bank /= bank.sum(axis=0)
    dct = np.cos(np.pi / BANDS * (np.arange(BANDS)[:, None] + .5) * np.arange(1, 16))
    return bank.astype("f"), dct.astype("f"), np.hanning(FRAME).astype("f")


def descriptor(samples):
    bank, dct, window = filters()
    frames = np.lib.stride_tricks.sliding_window_view(samples, FRAME)[::HOP]
    power = np.abs(np.fft.rfft(frames * window, axis=1)) ** 2
    bands = power @ bank
    if not np.isfinite(bands).all() or bands.max() < 1e-10:
        return None
    bands = bands / bands.max()
    logband = np.log(bands + 1e-7)
    cep = logband @ dct
    delta = np.diff(cep, axis=0)
    energy = np.log(bands.sum(axis=1) + 1e-7)
    dynamics = np.percentile(energy, [10, 50, 90])
    # Positive spectral differences give a coarse onset envelope.
    flux = np.maximum(np.diff(np.log1p(bands * 1000), axis=0), 0).mean(axis=1)
    centered = flux - flux.mean()
    ac = np.correlate(centered, centered, mode="full")[len(centered)-1:]
    ac = ac / max(ac[0], 1e-10)
    rhythm = [ac[i-1:i+2].max() for i in range(10, 69, 3)]
    return np.r_[cep.mean(axis=0), cep.std(axis=0), delta.std(axis=0),
                 rhythm, np.diff(dynamics), flux.mean(), flux.std()]


def aggregate(samples):
    if len(samples) < 2 * RATE:
        return None
    # Six disjoint, equally spaced windows. Short tracks use fewer or shorter windows.
    n = min(6, len(samples) // (2 * RATE))
    width = min(len(samples) // n, 12 * RATE)
    starts = ((np.arange(n) + .5) * len(samples) / n - width / 2).astype(int)
    sections = [v for i in starts if (v := descriptor(samples[i:i+width])) is not None]
    if not sections:
        return None
    return np.concatenate([np.mean(sections, axis=0), np.std(sections, axis=0)])


def decode(path, fmt):
    proc = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-threads", "1",
         "-protocol_whitelist", "file,pipe", "-f", fmt, "-i", str(path),
         "-map", "0:a:0", "-vn", "-t", "600", "-ac", "1", "-ar", str(RATE),
         "-f", "f32le", "pipe:1"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=60)
    return np.frombuffer(proc.stdout, dtype="<f4")


def identify(path):
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or not before.st_blocks
            or getattr(before, "st_flags", 0) & 0x40000000):
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return "local:" + digest.hexdigest(), path, fingerprint(before)


def compute(job):
    key, path, stamp, fmt = job
    try:
        if stamp == fingerprint(path.lstat()):
            result = aggregate(decode(path, fmt))
            if result is not None and np.isfinite(result).all() and stamp == fingerprint(path.lstat()):
                return key, {"id": key, "features": result.round(6).tolist(), "version": VERSION}
    except (OSError, subprocess.SubprocessError):
        pass
    return key, None


def collect(directory, root, workers):
    rows = load_index(root / "sources/local/ipod.jsonl")
    if not rows:
        raise ValueError("Import the directory first.")
    output = root / ".staging" / (VERSION + ".jsonl")
    output.parent.mkdir(exist_ok=True)
    records = {k: v for k, v in load_index(output).items() if k in rows and v["version"] == VERSION}

    def checkpoint():
        save(output, "".join(json.dumps(records[k], sort_keys=True) + "\n" for k in sorted(records)))

    paths = []
    for folder, dirs, names in os.walk(directory):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (Path(folder) / d).is_symlink()]
        paths.extend(Path(folder)/n for n in names if not n.startswith(".") and Path(n).suffix.lower() in EXTENSIONS)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {}
        for file in pool.map(identify, paths):
            if file:
                key, path, stamp = file
                if key in rows and key not in records:
                    fmt = CODECS.get(rows[key]["format"])
                    if fmt:
                        jobs[key] = (key, path, stamp, fmt)
        print(f"cached={len(records)} queued={len(jobs)} total={len(rows)}", flush=True)
        for i, (key, record) in enumerate(pool.map(compute, jobs.values()), 1):
            if record:
                records[key] = record
            if i % 100 == 0:
                checkpoint()
                print(f"analyzed={len(records)}/{len(rows)}", flush=True)
        checkpoint()
    print(f"analyzed={len(records)} skipped={len(rows)-len(records)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[2] / "mymusic-data")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    root = args.dataset.resolve()
    if not args.directory.is_dir() or args.workers < 1 or root.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Choose a local directory, a separate dataset and a positive worker count.")
    collect(args.directory.resolve(), root, args.workers)
