# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for VaultX.

Build with:
    pyinstaller --clean VaultX.spec

Output: dist/VaultX.exe (Windows) or dist/VaultX (Linux/macOS)

Notes:
- Single-file mode for easy distribution. Tradeoff: slower first launch.
- --windowed flag suppresses the console window on Windows.
- icon.ico is embedded so the .exe shows the VaultX vault icon.
"""

from pathlib import Path

PROJECT_ROOT = Path(SPECPATH)


a = Analysis(
    ['vaultx_gui.py'],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=[
        # Bundle the icon so it's available at runtime
        ('icon.ico', '.'),
        ('icon.png', '.'),
    ],
    hiddenimports=[
        # Argon2's CFFI binding sometimes isn't auto-detected
        'argon2._ffi',
        # PyQt6 SVG support for any future SVG widgets
        'PyQt6.QtSvg',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Trim unnecessary stdlib + Qt modules to reduce binary size
        'tkinter',
        'matplotlib',
        'numpy',
        'pandas',
        'PyQt6.QtNetwork',
        'PyQt6.QtMultimedia',
        'PyQt6.Qt3DCore',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='VaultX',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,             # GUI app — no console window
    disable_windowed_traceback=False,
    icon='icon.ico',           # Embed the vault icon
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
