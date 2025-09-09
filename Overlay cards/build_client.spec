# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.building.datastruct import Tree

block_cipher = None

a = Analysis(
    ['client/main.py'],
    pathex=[],
    binaries=[],
    datas=[],  # add assets later as TOC triples
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

# Add our assets folder recursively (use Tree to expand directory)
# Add assets recursively (Tree returns a TOC; no tolist())
a.datas += Tree('assets', prefix='assets')

# Normalize TOCs to 3-tuples for PyInstaller >=6
def _ensure_toc3(toc, typecode):
    out = []
    for e in toc:
        if isinstance(e, (list, tuple)):
            if len(e) == 3:
                out.append(tuple(e))
            elif len(e) == 2:
                out.append((e[0], e[1], typecode))
    return out

a.datas = _ensure_toc3(a.datas, 'DATA')
a.binaries = _ensure_toc3(a.binaries, 'BINARY')

# Aggressively prune unused Qt modules and plugins to shrink size
def _filter_toc(toc, drop_contains):
    out = []
    for dest, src, t in toc:
        d = dest.replace('\\', '/').lower()
        if any(x in d for x in drop_contains):
            continue
        out.append((dest, src, t))
    return out

# Remove heavy/unused Qt modules (WebEngine, Qml/Quick, Multimedia, Pdf, etc.)
DROP_DLL_SUBSTR = [
    '/pyside6/qt6webengine',
    '/pyside6/qt6qml', '/pyside6/qt6quick', '/pyside6/qt6quickcontrols', '/pyside6/qt6quicktemplates',
    '/pyside6/qt6multimedia', '/pyside6/qt6bluetooth', '/pyside6/qt6positioning',
    '/pyside6/qt6sensors', '/pyside6/qt6datavisualization', '/pyside6/qt63d',
    '/pyside6/qt6pdf', '/pyside6/qt6scxml', '/pyside6/qt6serialport', '/pyside6/qt6serialbus',
    '/pyside6/qt6charts', '/pyside6/qt6websockets', '/pyside6/qt6help', '/pyside6/qt6sql',
]

a.binaries = _filter_toc(a.binaries, DROP_DLL_SUBSTR)

# Keep only essential Qt plugins: platforms/qwindows + imageformats (png, jpeg, ico)
KEEP_PLUGIN_SUBSTR = [
    '/plugins/platforms/qwindows',
    '/plugins/imageformats/qpng',
    '/plugins/imageformats/qjpeg',
    '/plugins/imageformats/qico',
]

filtered_bins = []
for dest, src, t in a.binaries:
    d = dest.replace('\\', '/').lower()
    if '/plugins/' in d and not any(k in d for k in KEEP_PLUGIN_SUBSTR):
        continue
    filtered_bins.append((dest, src, t))
a.binaries = filtered_bins

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='OverlayCards',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
)
