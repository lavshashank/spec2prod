# Build with: uv run --group desktop pyinstaller packaging/spec2prod.spec
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).parent
a = Analysis(
    [str(root / "packaging/desktop.py")], pathex=[str(root)],
    datas=[(str(root / "spec2prod/templates"), "spec2prod/templates"), (str(root / "spec2prod/specs"), "spec2prod/specs"), (str(root / "web/out"), "spec2prod/web")],
    hiddenimports=collect_submodules("uvicorn"),
)
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Spec2Prod", console=False, icon=str(root / "packaging/icon.ico") if sys.platform == "win32" else None)
coll = COLLECT(exe, a.binaries, a.datas, name="Spec2Prod")
if sys.platform == "darwin":
    app = BUNDLE(coll, name="Spec2Prod.app", icon=str(root / "packaging/icon.icns"), bundle_identifier="app.spec2prod.desktop", info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "0.1.0"})
