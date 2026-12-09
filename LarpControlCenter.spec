# -*- mode: python ; coding: utf-8 -*-


import os

_datas = [('assets/app.ico', 'assets'), ('assets/app.png', 'assets')]
if os.path.isdir('bundled_assets'):
    for _f in os.listdir('bundled_assets'):
        if _f.lower().endswith('.zip'):
            _datas.append((os.path.join('bundled_assets', _f), 'bundled_assets'))

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=_datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebEngineQuick', 'PySide6.QtPdf', 'PySide6.QtPdfWidgets', 'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuickWidgets', 'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets', 'PySide6.QtSql', 'PySide6.QtCharts', 'PySide6.QtDataVisualization', 'PySide6.QtBluetooth', 'PySide6.QtNetwork', 'PySide6.QtOpenGL', 'PySide6.QtOpenGLWidgets', 'PySide6.QtSvg', 'PySide6.QtDesigner', 'PySide6.QtHelp', 'PySide6.QtPositioning', 'PySide6.QtPrintSupport', 'PySide6.QtRemoteObjects', 'PySide6.QtSensors', 'PySide6.QtSerialPort', 'PySide6.QtTest', 'PySide6.QtWebChannel', 'PySide6.QtWebSockets', 'PySide6.QtXml'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='LarpControlCenter',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/app.ico'],
)
