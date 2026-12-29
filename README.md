# FLACScope

**Check whether your FLAC library is truly lossless.**

FLACScope is a friendly desktop app for Windows, macOS, and Linux. Choose a music folder and it scans every FLAC file inside, including subfolders, then explains whether each track looks like:

- **Likely authentic** lossless audio
- **Likely fake** — probably converted from MP3/AAC
- **Questionable** — the spectrum is suspicious but not conclusive
- **Limited hi-res** — audible audio may be lossless, but the file does not contain true hi-res content
- **Inconclusive** — the track is too quiet or naturally dark to judge

![FLACScope screenshot](docs/images/flacscope.png)

## Why FLACScope?

A `.flac` extension only describes the container. A lossy MP3 or AAC file can be converted to FLAC, producing a much larger file without restoring the missing audio.

FLACScope looks for the evidence left behind by that conversion:

- a hard treble wall around 16, 19, or 20.5 kHz;
- how sharply the spectrum falls above that wall;
- whether meaningful content reaches the expected frequency limit;
- whether a 96/192 kHz file actually contains ultrasonic content;
- whether a file declaring 24 bits only carries lower effective resolution.

Every result includes a confidence score and a plain-language explanation. Double-click a track to see its 1 kHz band chart and metadata.

## Features

- Scan a whole folder and its subfolders
- No command line required
- English, Spanish, and Japanese interface
- Windows, macOS, and Linux builds through GitHub Actions
- CSV and HTML report export
- Read-only: FLACScope never modifies your music
- Private: no accounts, telemetry, uploads, or network access
- Optional command-line mode for scripts

## Download

Download the build for your operating system from the project's **Releases** page.

- **Windows:** `FLACScope-Windows.zip`
- **macOS:** `FLACScope-macOS.zip`
- **Linux:** `FLACScope-Linux.tar.gz`

The first public builds may be unsigned. Windows SmartScreen or macOS Gatekeeper may therefore ask for confirmation before opening the app.

## Run from source

Requirements:

- Python 3.11 or newer
- Tkinter, included with most Python installations

```bash
git clone https://github.com/flacscope/flacscope.git
cd flacscope
python -m venv .venv
```

Activate the virtual environment, then install and run:

```bash
pip install -e .
flacscope
```

On Linux distributions that package Tkinter separately, install the system Tk package first. For example, on Fedora/Nobara:

```bash
sudo dnf install python3-tkinter
```

## Command line

```bash
flacscope --scan "/path/to/music" --csv report.csv --html report.html
```

Choose a report language with `--lang en`, `--lang es`, or `--lang ja`.

## How accurate is it?

FLACScope is a spectral estimator, not a provenance detector.

It is good at finding obvious transcodes, such as MP3/AAC around 128–192 kbps converted to FLAC. It cannot prove that every file is genuine:

- MP3 320/V0 and high-bitrate AAC can look very similar to lossless audio.
- A genuine recording may naturally contain little treble.
- A production master may be low-pass filtered before release.
- A limited hi-res file can still contain perfectly lossless audible audio.

Treat **Likely fake** as strong evidence, **Questionable** as a reason to inspect the spectrogram, and **Likely authentic** as “no obvious lossy wall was found,” not as a legal or archival guarantee.

## Privacy

FLACScope works locally. It does not upload files, collect telemetry, or require an account. The only setting it stores is your last folder and preferred language.

## Development

```bash
pip install -e ".[dev]"
pytest
```

Build a local desktop executable with PyInstaller:

```bash
python scripts/build.py
```

## Contributing

Bug reports, test cases, translations, and improvements to the classifier are welcome. Please do not attach copyrighted music to issues; a short synthetic sample or a description of the spectral measurements is enough.

## License

MIT. See [LICENSE](LICENSE).

---

Created by aru.
