from pathlib import Path

import numpy as np
import soundfile as sf

from flacscope.core import analyze_file, export_csv, export_html, parse_flac_header


def make_flac(
    path: Path,
    *,
    sample_rate: int = 44100,
    cutoff_hz: float | None = None,
    seconds: float = 14.0,
    subtype: str = "PCM_16",
) -> Path:
    rng = np.random.default_rng(42)
    frames = int(sample_rate * seconds)
    audio = rng.normal(0, 0.22, size=(frames, 2))

    # Give the synthetic signal a music-like spectral slope while retaining
    # measurable treble unless a hard cutoff is requested.
    spectrum = np.fft.rfft(audio, axis=0)
    frequencies = np.fft.rfftfreq(frames, d=1 / sample_rate)
    slope = 1.0 / np.sqrt(1.0 + (frequencies / 5000.0) ** 2)
    spectrum *= slope[:, None]
    if cutoff_hz is not None:
        spectrum[frequencies > cutoff_hz] = 0
    audio = np.fft.irfft(spectrum, n=frames, axis=0)
    audio /= max(1.0, np.max(np.abs(audio)) / 0.85)

    sf.write(path, audio, sample_rate, format="FLAC", subtype=subtype)
    return path


def test_parse_header(tmp_path: Path) -> None:
    path = make_flac(tmp_path / "full-band.flac")
    header = parse_flac_header(path)
    assert header.sample_rate == 44100
    assert header.channels == 2
    assert header.bits_per_sample == 16
    assert header.duration > 13


def test_full_band_is_likely_authentic(tmp_path: Path) -> None:
    path = make_flac(tmp_path / "full-band.flac")
    result = analyze_file(path, Path(path.name))
    assert result.verdict == "likely_authentic"
    assert result.score >= 80


def test_hard_16khz_wall_is_likely_fake(tmp_path: Path) -> None:
    path = make_flac(tmp_path / "low-pass.flac", cutoff_hz=16000)
    result = analyze_file(path, Path(path.name))
    assert result.verdict == "likely_fake"
    assert result.cutoff_hz is not None
    assert 15000 <= result.cutoff_hz <= 17500


def test_limited_hires_is_not_called_fake(tmp_path: Path) -> None:
    path = make_flac(
        tmp_path / "limited-hires.flac",
        sample_rate=96000,
        cutoff_hz=29000,
        subtype="PCM_24",
    )
    result = analyze_file(path, Path(path.name))
    assert result.verdict == "limited_hires"
    assert result.score >= 60


def test_reports_include_credit(tmp_path: Path) -> None:
    path = make_flac(tmp_path / "full-band.flac")
    result = analyze_file(path, Path(path.name))

    csv_path = tmp_path / "report.csv"
    html_path = tmp_path / "report.html"
    export_csv([result], csv_path, "en")
    export_html([result], html_path, "en")

    assert "likely_authentic" in csv_path.read_text(encoding="utf-8-sig")
    assert "Generated with FLACScope · by aru" in html_path.read_text(encoding="utf-8")
