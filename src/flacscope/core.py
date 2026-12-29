"""FLACScope analysis engine.

The engine estimates whether a FLAC file looks like genuine lossless audio,
a lossy transcode, or limited hi-res. It examines representative fragments,
the shape of the treble spectrum, the highest meaningful content, and the
effective bit depth.

This is a probability estimate, not proof of provenance. High-bitrate
MP3/AAC can resemble a genuine master, and a genuine master can naturally
contain little treble.
"""

from __future__ import annotations

import csv
import html
import math
import os
import struct
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

import numpy as np
import soundfile as sf

from . import __version__
from .i18n import translate

VERDICTS = (
    "likely_authentic",
    "questionable",
    "likely_fake",
    "limited_hires",
    "inconclusive",
    "error",
)


class AnalysisError(Exception):
    """An error with a translation key and optional formatting values."""

    def __init__(self, key: str, **values: object) -> None:
        super().__init__(key)
        self.key = key
        self.values = values

    def localized(self, language: str) -> str:
        return translate(language, self.key, **self.values)


@dataclass
class FlacHeader:
    sample_rate: int
    channels: int
    bits_per_sample: int
    total_samples: int
    tags: list[tuple[str, str]] = field(default_factory=list)

    @property
    def duration(self) -> float:
        if not self.sample_rate or not self.total_samples:
            return 0.0
        return self.total_samples / self.sample_rate


@dataclass
class AnalysisResult:
    path: Path
    relative_path: Path
    verdict: str = "error"
    score: int = 0
    sample_rate: int = 0
    bits_per_sample: int = 0
    channels: int = 0
    duration: float = 0.0
    cutoff_hz: float | None = None
    highest_hz: float | None = None
    drop_db: float | None = None
    effective_bits: int | None = None
    reason_key: str = ""
    reason_values: dict[str, object] = field(default_factory=dict)
    error_key: str | None = None
    error_values: dict[str, object] = field(default_factory=dict)
    band_levels: list[tuple[float, float]] = field(default_factory=list)
    tags: list[tuple[str, str]] = field(default_factory=list)

    def verdict_text(self, language: str) -> str:
        return translate(language, self.verdict)

    def reason_text(self, language: str) -> str:
        if self.error_key:
            return translate(language, self.error_key, **self.error_values)
        text = translate(language, self.reason_key, **self.reason_values)
        declared = self.reason_values.get("declared")
        effective = self.reason_values.get("effective")
        if declared and effective and int(declared) > int(effective):
            text += translate(
                language,
                "reason_bit_depth",
                declared=declared,
                effective=effective,
            )
        return text

    @property
    def format_text(self) -> str:
        if not self.sample_rate:
            return "—"
        return f"{self.sample_rate / 1000:g} kHz / {self.bits_per_sample} bit"


def _parse_vorbis_tags(data: bytes) -> list[tuple[str, str]]:
    offset = 0

    def read_u32() -> int:
        nonlocal offset
        if offset + 4 > len(data):
            raise AnalysisError("error_truncated")
        value = struct.unpack_from("<I", data, offset)[0]
        offset += 4
        return value

    vendor_length = read_u32()
    offset += vendor_length
    if offset > len(data):
        raise AnalysisError("error_truncated")

    count = read_u32()
    tags: list[tuple[str, str]] = []
    for _ in range(min(count, 100_000)):
        length = read_u32()
        if offset + length > len(data):
            raise AnalysisError("error_truncated")
        text = data[offset : offset + length].decode("utf-8", errors="replace")
        offset += length
        if "=" in text:
            name, value = text.split("=", 1)
        else:
            name, value = text, ""
        tags.append((name, value))
    return tags


def parse_flac_header(path: Path) -> FlacHeader:
    """Read STREAMINFO and Vorbis comments without modifying the file."""

    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            if handle.read(4) != b"fLaC":
                raise AnalysisError("error_not_native")

            streaminfo: bytes | None = None
            tags: list[tuple[str, str]] = []
            while True:
                header = handle.read(4)
                if len(header) != 4:
                    raise AnalysisError("error_truncated")
                is_last = bool(header[0] & 0x80)
                block_type = header[0] & 0x7F
                length = int.from_bytes(header[1:4], "big")
                if handle.tell() + length > size:
                    raise AnalysisError("error_truncated")

                if block_type in (0, 4):
                    data = handle.read(length)
                    if block_type == 0:
                        streaminfo = data
                    else:
                        tags.extend(_parse_vorbis_tags(data))
                else:
                    handle.seek(length, os.SEEK_CUR)

                if is_last:
                    break
    except AnalysisError:
        raise
    except OSError as exc:
        raise AnalysisError("error_decode", detail=str(exc)) from exc

    if streaminfo is None or len(streaminfo) != 34:
        raise AnalysisError("error_no_streaminfo")

    packed = int.from_bytes(streaminfo[10:18], "big")
    total_samples = packed & ((1 << 36) - 1)
    packed >>= 36
    bits_per_sample = (packed & 0x1F) + 1
    packed >>= 5
    channels = (packed & 0x7) + 1
    packed >>= 3
    sample_rate = packed & ((1 << 20) - 1)

    if sample_rate <= 0:
        raise AnalysisError("error_bad_sample_rate")
    return FlacHeader(
        sample_rate=sample_rate,
        channels=channels,
        bits_per_sample=bits_per_sample,
        total_samples=total_samples,
        tags=tags,
    )


def _decode_segments(
    path: Path,
    header: FlacHeader,
    segments: Iterable[tuple[float, float]],
) -> np.ndarray:
    """Decode representative fragments with libsndfile through soundfile."""

    chunks: list[np.ndarray] = []
    try:
        with sf.SoundFile(str(path), mode="r") as audio:
            if audio.format != "FLAC":
                raise AnalysisError("error_not_native")
            sample_rate = int(audio.samplerate)
            total_frames = int(audio.frames)
            for start_seconds, length_seconds in segments:
                start_frame = max(0, int(start_seconds * sample_rate))
                frame_count = max(1, int(length_seconds * sample_rate))
                if total_frames:
                    start_frame = min(start_frame, max(0, total_frames - 1))
                    frame_count = min(frame_count, total_frames - start_frame)
                audio.seek(start_frame)
                samples = audio.read(
                    frames=frame_count,
                    dtype="int32",
                    always_2d=True,
                )
                if samples.size:
                    # Two channels are enough for spectral analysis and keep
                    # memory predictable for multichannel files.
                    chunks.append(np.asarray(samples[:, :2], dtype=np.int32))
    except AnalysisError:
        raise
    except Exception as exc:  # libsndfile raises several exception types.
        raise AnalysisError("error_decode", detail=str(exc)) from exc

    if not chunks:
        raise AnalysisError("error_no_audio")
    return np.concatenate(chunks, axis=0)


def _effective_bits(samples_i32: np.ndarray, declared_bits: int) -> int | None:
    if declared_bits <= 16 or samples_i32.size == 0:
        return declared_bits

    expected_trailing = max(0, 32 - declared_bits)
    values = samples_i32.reshape(-1).view(np.uint32)
    nonzero = values[values != 0]
    if nonzero.size < 1000:
        return None

    combined_or = int(np.bitwise_or.reduce(nonzero))
    trailing = 0
    while trailing < 31 and ((combined_or >> trailing) & 1) == 0:
        trailing += 1
    extra = max(0, trailing - expected_trailing)
    return max(1, declared_bits - extra)


def _spectrum(
    samples_i32: np.ndarray,
    sample_rate: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Return frequencies, p90 power, median power, and maximum RMS dBFS."""

    audio = samples_i32.astype(np.float64) / 2147483648.0
    if audio.ndim == 1:
        audio = audio[:, None]

    frame_size = 8192 if sample_rate >= 44100 else 4096
    hop = frame_size // 2
    if len(audio) < frame_size:
        audio = np.pad(audio, ((0, frame_size - len(audio)), (0, 0)))

    frame_count = 1 + (len(audio) - frame_size) // hop
    shape = (frame_count, frame_size, audio.shape[1])
    strides = (audio.strides[0] * hop, audio.strides[0], audio.strides[1])
    frames = np.lib.stride_tricks.as_strided(audio, shape=shape, strides=strides)

    rms = np.sqrt(np.mean(frames * frames, axis=(1, 2)) + 1e-20)
    rms_db = 20.0 * np.log10(rms + 1e-12)
    max_rms_db = float(np.max(rms_db)) if len(rms_db) else -120.0

    threshold = max(-55.0, float(np.percentile(rms_db, 70)) - 18.0)
    loud = rms_db >= threshold
    if np.count_nonzero(loud) < 8:
        loud = rms_db >= np.percentile(rms_db, 75)

    window = np.hanning(frame_size).astype(np.float64)
    selected = frames[loud] * window[None, :, None]
    spectrum = np.fft.rfft(selected, axis=1)
    power = np.max(np.abs(spectrum) ** 2, axis=2)
    p90 = np.percentile(power, 90, axis=0)
    median = np.median(power, axis=0)
    frequencies = np.fft.rfftfreq(frame_size, d=1.0 / sample_rate)
    return frequencies, p90, median, max_rms_db


def _band_level(
    frequencies: np.ndarray,
    power: np.ndarray,
    low: float,
    high: float,
    reference: float,
) -> float:
    mask = (frequencies >= low) & (frequencies < high)
    if not np.any(mask) or reference <= 0:
        return -120.0
    value = float(np.mean(power[mask]))
    return 10.0 * math.log10(max(value, 1e-30) / reference)


def _analyze_spectrum(
    frequencies: np.ndarray,
    p90: np.ndarray,
    median: np.ndarray,
    sample_rate: int,
) -> dict:
    reference_mask = (frequencies >= 500) & (frequencies < 8000)
    reference = (
        float(np.mean(p90[reference_mask]))
        if np.any(reference_mask)
        else float(np.max(p90))
    )
    nyquist = sample_rate / 2.0

    edges = np.arange(0, nyquist + 250, 250, dtype=float)
    levels: list[tuple[float, float]] = []
    median_levels: list[tuple[float, float]] = []
    for low, high in zip(edges[:-1], edges[1:]):
        center = (low + high) / 2.0
        levels.append((center, _band_level(frequencies, p90, low, high, reference)))
        median_levels.append(
            (center, _band_level(frequencies, median, low, high, reference))
        )

    meaningful = [
        center for center, level in levels if center >= 8000 and level > -80.0
    ]
    highest = max(meaningful) if meaningful else None

    def mean_level(low: float, high: float) -> float:
        values = [level for center, level in levels if low <= center < high]
        return float(np.mean(values)) if values else -120.0

    cutoff: float | None = None
    drop: float | None = None
    best_score = -999.0
    candidate = 12000.0
    while candidate < nyquist - 750:
        below = mean_level(candidate - 1000, candidate)
        above = mean_level(candidate, candidate + 1000)
        far_above = mean_level(candidate + 1000, min(nyquist, candidate + 3000))
        current_drop = below - above
        if below > -68 and above < -76 and far_above < -72 and current_drop > 16:
            score = current_drop + max(0.0, -above - 76.0)
            if score > best_score:
                best_score = score
                cutoff = candidate
                drop = current_drop
        candidate += 250.0

    bands_1k: list[tuple[float, float]] = []
    edge = 0.0
    while edge < nyquist:
        bands_1k.append(
            (
                edge + 500.0,
                _band_level(
                    frequencies,
                    p90,
                    edge,
                    min(nyquist, edge + 1000),
                    reference,
                ),
            )
        )
        edge += 1000.0

    return {
        "levels": levels,
        "median_levels": median_levels,
        "bands_1k": bands_1k,
        "highest": highest,
        "cutoff": cutoff,
        "drop": drop,
        "mean_level": mean_level,
    }


def _khz(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value / 1000:.1f}"


def _classify(
    header: FlacHeader,
    features: dict,
    max_rms_db: float,
    effective_bits: int | None,
) -> tuple[str, int, str, dict[str, object]]:
    sample_rate = header.sample_rate
    nyquist = sample_rate / 2.0
    cutoff = features["cutoff"]
    highest = features["highest"]
    drop = features["drop"] or 0.0
    mean_level = features["mean_level"]

    values: dict[str, object] = {
        "sample_rate": f"{sample_rate / 1000:g}",
        "cutoff": _khz(cutoff),
        "highest": _khz(highest),
        "nyquist": _khz(nyquist),
        "drop": f"{drop:.0f}",
        "declared": header.bits_per_sample,
        "effective": effective_bits or header.bits_per_sample,
    }

    if max_rms_db < -45:
        return "inconclusive", 50, "reason_too_quiet", values
    if highest is None:
        return "inconclusive", 45, "reason_no_treble", values

    bit_cap = 100
    if effective_bits and header.bits_per_sample > effective_bits:
        bit_cap = 72

    if sample_rate > 48000:
        if cutoff and cutoff <= 20500 and drop >= 16:
            return "likely_fake", 22, "reason_hires_fake", values

        level_25_32 = mean_level(25000, 32000)
        level_32_nyquist = mean_level(32000, nyquist)

        if cutoff and 20500 < cutoff <= 30000 and drop >= 16:
            if cutoff > 26500:
                return (
                    "limited_hires",
                    min(74, bit_cap),
                    "reason_hires_limited_high",
                    values,
                )
            return "limited_hires", min(60, bit_cap), "reason_hires_limited", values

        if highest <= 23000 and level_25_32 < -78:
            return (
                "limited_hires",
                min(62, bit_cap),
                "reason_hires_limited_highest",
                values,
            )
        if highest >= 32000 and level_32_nyquist > -82:
            return (
                "likely_authentic",
                min(94, bit_cap),
                "reason_hires_authentic",
                values,
            )
        if highest >= 26000:
            return (
                "likely_authentic",
                min(86, bit_cap),
                "reason_hires_authentic_25",
                values,
            )
        return "questionable", min(58, bit_cap), "reason_hires_questionable", values

    expected_top = nyquist - 700
    top_level = mean_level(expected_top - 1000, nyquist)
    level_20_21 = mean_level(20000, 21000) if nyquist > 20500 else -120.0

    if cutoff and cutoff <= 17500 and drop >= 16:
        return "likely_fake", 14, "reason_fake_low", values
    if cutoff and cutoff <= 19300 and drop >= 16:
        return "likely_fake", 30, "reason_fake_192", values
    if cutoff and cutoff <= 20500 and drop >= 18 and highest < 21200:
        return "questionable", min(52, bit_cap), "reason_questionable_320", values
    if highest >= expected_top and top_level > -82:
        score = 94 if top_level > -65 else 80
        return "likely_authentic", min(score, bit_cap), "reason_authentic_top", values
    if highest >= 20500 and level_20_21 > -82:
        return "likely_authentic", min(86, bit_cap), "reason_authentic_205", values
    if cutoff:
        return "questionable", min(58, bit_cap), "reason_questionable_cutoff", values
    if highest < 18000:
        return "inconclusive", min(55, bit_cap), "reason_dark_master", values
    return "questionable", min(68, bit_cap), "reason_questionable_top", values


def analyze_file(path: Path, relative_path: Path) -> AnalysisResult:
    result = AnalysisResult(path=path, relative_path=relative_path)
    try:
        header = parse_flac_header(path)
        result.sample_rate = header.sample_rate
        result.bits_per_sample = header.bits_per_sample
        result.channels = header.channels
        result.duration = header.duration
        result.tags = header.tags

        duration = header.duration
        if duration > 45:
            segments = [(duration * 0.30, 8.0), (duration * 0.65, 8.0)]
        elif duration > 12:
            segments = [(max(0.0, duration * 0.35 - 5.0), min(16.0, duration))]
        else:
            segments = [(0.0, max(duration, 1.0))]

        samples = _decode_segments(path, header, segments)
        effective = _effective_bits(samples, header.bits_per_sample)
        result.effective_bits = effective

        frequencies, p90, median, max_rms_db = _spectrum(samples, header.sample_rate)
        features = _analyze_spectrum(frequencies, p90, median, header.sample_rate)
        result.cutoff_hz = features["cutoff"]
        result.highest_hz = features["highest"]
        result.drop_db = features["drop"]
        result.band_levels = features["bands_1k"]

        verdict, score, reason_key, reason_values = _classify(
            header,
            features,
            max_rms_db,
            effective,
        )
        result.verdict = verdict
        result.score = score
        result.reason_key = reason_key
        result.reason_values = reason_values
        return result
    except AnalysisError as exc:
        result.verdict = "error"
        result.score = 0
        result.error_key = exc.key
        result.error_values = exc.values
        return result
    except Exception as exc:  # Keep one damaged file from stopping a library scan.
        result.verdict = "error"
        result.score = 0
        result.error_key = "error_decode"
        result.error_values = {"detail": str(exc)}
        return result


def iter_flac_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for current, dir_names, file_names in os.walk(root, followlinks=False):
        dir_names.sort(key=str.casefold)
        dir_names[:] = [
            name for name in dir_names if not (Path(current) / name).is_symlink()
        ]
        for name in sorted(file_names, key=str.casefold):
            if name.casefold().endswith(".flac"):
                path = Path(current) / name
                if not path.is_symlink():
                    files.append(path)
    return files


def analyze_folder(
    root: Path,
    progress: Callable[[int, int, Path], None] | None = None,
    cancelled: threading.Event | None = None,
    workers: int = 4,
) -> list[AnalysisResult]:
    files = iter_flac_files(root)
    if not files:
        return []

    results: list[AnalysisResult] = []
    completed = 0
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(files)))) as executor:
        future_map = {
            executor.submit(analyze_file, path, path.relative_to(root)): path
            for path in files
        }
        for future in as_completed(future_map):
            if cancelled and cancelled.is_set():
                for pending in future_map:
                    pending.cancel()
                break
            result = future.result()
            results.append(result)
            completed += 1
            if progress:
                progress(completed, len(files), result.path)

    results.sort(key=lambda item: (item.score, str(item.relative_path).casefold()))
    return results


def export_csv(results: Iterable[AnalysisResult], destination: Path, language: str) -> None:
    with destination.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "relative_path",
                "verdict",
                "confidence",
                "sample_rate_hz",
                "bits_per_sample",
                "effective_bits",
                "channels",
                "duration_seconds",
                "cutoff_hz",
                "highest_content_hz",
                "treble_drop_db",
                "reason",
            ]
        )
        for item in results:
            writer.writerow(
                [
                    str(item.relative_path),
                    item.verdict,
                    item.score,
                    item.sample_rate or "",
                    item.bits_per_sample or "",
                    item.effective_bits or "",
                    item.channels or "",
                    f"{item.duration:.2f}" if item.duration else "",
                    f"{item.cutoff_hz:.0f}" if item.cutoff_hz else "",
                    f"{item.highest_hz:.0f}" if item.highest_hz else "",
                    f"{item.drop_db:.1f}" if item.drop_db is not None else "",
                    item.reason_text(language),
                ]
            )


def export_html(results: Iterable[AnalysisResult], destination: Path, language: str) -> None:
    rows = []
    for item in results:
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(item.relative_path))}</td>"
            f"<td class='verdict {html.escape(item.verdict)}'>"
            f"{html.escape(item.verdict_text(language))}</td>"
            f"<td>{item.score}/100</td>"
            f"<td>{html.escape(item.format_text)}</td>"
            f"<td>{_khz(item.cutoff_hz)} kHz</td>"
            f"<td>{_khz(item.highest_hz)} kHz</td>"
            f"<td>{html.escape(item.reason_text(language))}</td>"
            "</tr>"
        )

    title = translate(language, "report_title")
    generated = translate(language, "generated_by")
    document = f"""<!doctype html>
<html lang="{html.escape(language)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:2rem;background:#0d1117;color:#e6edf3}}
h1{{margin-bottom:.25rem}} .meta{{color:#8b949e;margin-bottom:1.5rem}}
table{{border-collapse:collapse;width:100%;font-size:.92rem}}
th,td{{border-bottom:1px solid #30363d;padding:.65rem;text-align:left;vertical-align:top}}
th{{color:#8b949e}} .likely_authentic{{color:#3fb950}} .likely_fake{{color:#f85149}}
.questionable,.limited_hires{{color:#d29922}} .inconclusive,.error{{color:#8b949e}}
footer{{color:#8b949e;margin-top:2rem;font-size:.85rem}}
</style>
</head>
<body>
<h1>FLACScope</h1>
<div class="meta">{html.escape(title)} · {datetime.now().strftime('%Y-%m-%d %H:%M')} · v{__version__}</div>
<table>
<thead><tr>
<th>{html.escape(translate(language, 'file'))}</th>
<th>{html.escape(translate(language, 'verdict'))}</th>
<th>{html.escape(translate(language, 'score'))}</th>
<th>{html.escape(translate(language, 'format'))}</th>
<th>{html.escape(translate(language, 'cutoff'))}</th>
<th>{html.escape(translate(language, 'highest'))}</th>
<th>{html.escape(translate(language, 'details'))}</th>
</tr></thead>
<tbody>{''.join(rows)}</tbody>
</table>
<footer>{html.escape(generated)}</footer>
</body>
</html>
"""
    destination.write_text(document, encoding="utf-8")
