"""Start the app in the background (run with pythonw.exe: no console window).

Used by the desktop shortcut that `Abrir Financas.bat` creates. If the app is already
running it only opens the browser. Messages go to `data/financas.log`; problems the user must
act on are shown in a Windows message box. The app stops from "⏻ Encerrar app" in the menu.
"""

import subprocess
import sys
import urllib.request
import webbrowser
from pathlib import Path

from financas import cli
from financas.config import APP_DIR, default_paths

URL = f"http://{cli.HOST}:{cli.PORT}"
LOG = APP_DIR / "data" / "financas.log"
REQUIREMENTS = APP_DIR / "requirements.txt"


def message(text: str) -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "Finanças", 0x40)
    else:
        print(text)


def already_running() -> bool:
    try:
        with urllib.request.urlopen(f"{URL}/saude", timeout=2) as response:
            return response.read() == b"financas"
    except OSError:
        return False


def dependencies_changed() -> bool:
    """After an update the requirements differ from what the venv got: rerun the installer."""
    installed = Path(sys.prefix) / "requirements.installed"
    return not installed.exists() or installed.read_bytes() != REQUIREMENTS.read_bytes()


def main() -> int:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    log = open(LOG, "w", encoding="utf-8", buffering=1)  # noqa: SIM115 - lives with the process
    sys.stdout = sys.stderr = log
    if already_running():
        webbrowser.open(URL)
        return 0
    if dependencies_changed():
        subprocess.Popen(["cmd", "/c", str(APP_DIR.parent / "Abrir Financas.bat")])
        return 0
    if cli.port_in_use(cli.HOST, cli.PORT):
        message(
            f"A porta {cli.PORT} está sendo usada por outro programa. "
            "Feche-o e abra o Finanças de novo."
        )
        return 1
    try:
        return cli.cmd_start(default_paths())
    except Exception as exc:  # last resort: the user has no console to read
        print(repr(exc))
        message(f"O Finanças não conseguiu abrir: {exc}\n\nDetalhes em {LOG}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
