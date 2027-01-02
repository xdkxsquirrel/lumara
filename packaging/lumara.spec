"""Tells PyInstaller how to build `dist/Lumara.exe`. Run it from the repository:

    .venv/Scripts/python.exe -m PyInstaller --noconfirm --clean packaging/lumara.spec

PyInstaller provides the names `SPECPATH`, `Analysis`, `PYZ`, and `EXE`.
"""

from __future__ import annotations

import runpy
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

PACKAGING = Path(SPECPATH)
SOURCE = PACKAGING.parent / "src"
VERSION = runpy.run_path(str(SOURCE / "lumara" / "__init__.py"))["__version__"]
# Windows needs four numbers.
NUMBERS = (*map(int, VERSION.split(".")), 0)
# English (United States) in Unicode, as Windows writes it in a table and in a list.
LANGUAGE, UNICODE = 0x0409, 1200

# What Windows shows under Properties > Details.
details = VSVersionInfo(
    ffi=FixedFileInfo(filevers=NUMBERS, prodvers=NUMBERS),
    kids=[
        StringFileInfo(
            [
                StringTable(
                    f"{LANGUAGE:04x}{UNICODE:04x}",
                    [
                        # Windows shows this name in the Task Manager too.
                        StringStruct("FileDescription", "Lumara"),
                        StringStruct("ProductName", "Lumara"),
                        StringStruct("Comments", "Customer and document management"),
                        StringStruct("OriginalFilename", "Lumara.exe"),
                        StringStruct("FileVersion", VERSION),
                        StringStruct("ProductVersion", VERSION),
                    ],
                )
            ]
        ),
        VarFileInfo([VarStruct("Translation", [LANGUAGE, UNICODE])]),
    ],
)

analysis = Analysis(
    [str(SOURCE / "lumara" / "__main__.py")],
    pathex=[str(SOURCE)],
    # Lumara looks for these files in `sys._MEIPASS`.
    datas=[(str(PACKAGING / "assets"), "assets")],
)

EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    # With these two, everything is in one file. It unpacks itself at each start.
    analysis.binaries,
    analysis.datas,
    name="Lumara",
    icon=str(PACKAGING / "assets" / "lumara.ico"),
    version=details,
    # Lumara has a window, and a second black one would only confuse.
    console=False,
    # Antivirus programs often block files that UPX has compressed.
    upx=False,
)
