# PyInstaller recipe for the standalone app: pyinstaller packaging/omnishell.spec
from pathlib import Path

root = Path(SPECPATH).parent

analysis = Analysis(
    [str(root / "packaging" / "launch.py")],
    pathex=[str(root)],
    datas=[(str(root / "omnishell" / "webui"), "omnishell/webui")],
    hiddenimports=["anthropic", "uvicorn.loops.auto", "uvicorn.protocols.http.auto", "uvicorn.lifespan.on"],
    excludes=["tkinter", "unittest", "pytest"],
)
# A folder rather than a single file: a single file unpacks itself on every start.
app = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name="omni",
    console=True,
    icon=str(root / "packaging" / "omnishell.ico"),
)
COLLECT(app, analysis.binaries, analysis.datas, name="omni")
