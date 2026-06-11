# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec: build a single-file executable with no console window.
#   pyinstaller PokerNight.spec

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=['tkinter', 'unittest', 'pydoc', 'doctest',
              # the pygame hook pulls these in; the game never uses them
              'numpy', 'PIL', 'matplotlib', 'scipy', 'pandas', 'IPython',
              'OpenGL', 'cv2'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='PokerNight',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
