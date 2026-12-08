# PyInstaller spec: builds dist\signmaster\ (signmaster.exe + SignmasterManager.exe sharing one runtime).
# Run from packaging\windows after building the web and player assets:  pyinstaller signmaster.spec
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).resolve().parents[1]
pkg = root / "server" / "signmaster"
datas = [
    (str(pkg / "static"), "signmaster/static"),
    (str(pkg / "migrations"), "signmaster/migrations"),
    (str(pkg / "templates_lib"), "signmaster/templates_lib"),
]
if (pkg / "alembic.ini").exists():
    datas.append((str(pkg / "alembic.ini"), "signmaster"))
datas += collect_data_files("holidays") + collect_data_files("tzdata") + collect_data_files("segno")
hidden = (collect_submodules("signmaster") + collect_submodules("uvicorn") + collect_submodules("holidays")
          + collect_submodules("alembic") + ["argon2", "paho.mqtt.client"])

server = Analysis(["entry_server.py"], pathex=[str(root / "server")], datas=datas, hiddenimports=hidden,
                  excludes=["tkinter"], noarchive=False)
manager = Analysis(["server_manager.py"], pathex=[str(root / "server")], datas=[], hiddenimports=[], noarchive=False)

server_exe = EXE(PYZ(server.pure), server.scripts, [], exclude_binaries=True, name="signmaster", console=True,
                 icon=str(Path(SPECPATH) / "signmaster.ico") if (Path(SPECPATH) / "signmaster.ico").exists() else None)
manager_exe = EXE(PYZ(manager.pure), manager.scripts, [], exclude_binaries=True, name="SignmasterManager", console=False,
                  icon=str(Path(SPECPATH) / "signmaster.ico") if (Path(SPECPATH) / "signmaster.ico").exists() else None)
COLLECT(server_exe, server.binaries, server.datas, manager_exe, manager.binaries, manager.datas, name="signmaster")
