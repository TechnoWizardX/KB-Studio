# -*- mode: python ; coding: utf-8 -*-

import os
import sys

# The application version is defined once in src/__init__.py.
sys.path.insert(0, SPECPATH)
from src import __version__ as APP_VERSION


def windows_version_file():
    """Write the version resource that Windows builds embed in the exe."""
    numbers = [int(part) for part in APP_VERSION.split('.')[:4]]
    numbers += [0] * (4 - len(numbers))
    template = """VSVersionInfo(
  ffi=FixedFileInfo(filevers=%(numbers)s, prodvers=%(numbers)s, mask=0x3f,
                    flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
                    date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'OSTIS'),
      StringStruct('FileDescription', 'KB-Studio'),
      StringStruct('FileVersion', '%(version)s'),
      StringStruct('InternalName', 'KB-Studio'),
      StringStruct('OriginalFilename', 'KB-Studio.exe'),
      StringStruct('ProductName', 'KB-Studio'),
      StringStruct('ProductVersion', '%(version)s'),
    ])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])]),
  ],
)
"""
    build_dir = os.path.join(SPECPATH, 'build')
    os.makedirs(build_dir, exist_ok=True)
    path = os.path.join(build_dir, 'version_info.txt')
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(
            template % {'numbers': tuple(numbers), 'version': APP_VERSION}
        )
    return path


# Only Windows executables carry a version resource; other platforms ignore it.
version_file = windows_version_file() if sys.platform == 'win32' else None


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[('src/lark_syntax/grammar.lark', 'src/lark_syntax'), ('src/resources/themes', 'src/resources/themes')],
    hiddenimports=['src.resources.themes', 'src.lark_syntax.parser', 'lark'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

# Use the system fontconfig: the copy from the build distribution is older
# than the configuration files shipped by newer distributions.
binaries = [b for b in a.binaries if not b[0].startswith('libfontconfig')]

exe = EXE(
    pyz,
    a.scripts,
    binaries,
    a.datas,
    [],
    name='KB-Studio',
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
    version=version_file,
)
