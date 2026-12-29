# Contributing to FLACScope

Thanks for helping improve FLACScope.

## Development setup

```bash
python -m venv .venv
pip install -e ".[dev]"
pytest
```

## Reporting classification problems

A useful report includes:

- operating system and FLACScope version;
- sample rate and bit depth;
- verdict and confidence score;
- treble cutoff and highest-content values;
- why you believe the verdict is wrong;
- a spectrogram screenshot if available.

Please do not attach copyrighted music. Synthetic samples, public-domain recordings, or measurements from the report are preferred.

## Pull requests

- Keep the app read-only with respect to music files.
- Add or update tests for classifier changes.
- Keep interface text in `src/flacscope/i18n.py`.
- Do not add telemetry, accounts, or network access without discussing it first.
