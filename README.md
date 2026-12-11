# VaultX

A modern desktop password manager with AES-256 encryption, Argon2id key derivation,
breach checking via HaveIBeenPwned, TOTP support, and a cyberpunk-themed PyQt6 GUI.

## Project Structure

```
VaultX/
├── vaultx_core.py          ← Crypto, DB, session logic (untouched original)
├── vaultx_gui.py           ← Thin entry point — just main()
└── ui/
    ├── __init__.py
    ├── theme.py            ← Color tokens + QSS stylesheet
    ├── widgets.py          ← Toast, NavRow, StrengthBar, AnimatedBackground, TotpRing
    ├── crack_time.py       ← Pure crack-time estimation logic
    ├── unlock.py           ← Unlock / init screen
    ├── dialogs.py          ← Modal dialogs (Generator, Entry add/edit)
    ├── main_window.py      ← MainWindow + VaultXApp wrapper
    └── pages/
        ├── __init__.py
        ├── vault.py        ← Main vault page (list + detail panel)
        ├── generator.py    ← Standalone generator page
        ├── strength_lab.py ← Crack-time analyzer page
        ├── health.py       ← Vault health metrics + bulk breach check
        └── audit.py        ← Audit log viewer
```

## File Sizes

After splitting:

| File                      | Lines |
|---------------------------|-------|
| `vaultx_gui.py`           |    21 |
| `ui/theme.py`             |   361 |
| `ui/widgets.py`           |   496 |
| `ui/crack_time.py`        |   155 |
| `ui/unlock.py`            |   161 |
| `ui/dialogs.py`           |   395 |
| `ui/main_window.py`       |   318 |
| `ui/pages/vault.py`       |   823 |
| `ui/pages/health.py`      |   179 |
| `ui/pages/audit.py`       |   119 |
| `ui/pages/generator.py`   |    47 |
| `ui/pages/strength_lab.py`|   331 |

(was: one 3,277-line file)

## Setup

```bash
pip install PyQt6 argon2-cffi cryptography requests rich questionary pyperclip
```

## Run

```bash
python vaultx_gui.py
```

## Where to Add Things

- **New page**: Create `ui/pages/your_page.py`, register it in `ui/main_window.py`
- **New dialog**: Add to `ui/dialogs.py`
- **New widget**: Add to `ui/widgets.py`
- **Style change**: Edit `ui/theme.py`
- **Crypto change**: Edit `vaultx_core.py` (the rest of the app uses it through imports)

## Credits

UI built on top of the original CLI `vaultx_core.py`. All cryptography lives in
that file and is unchanged by this restructuring.
