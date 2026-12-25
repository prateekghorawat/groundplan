import shutil
import socket
import subprocess
import sys

import uvicorn

from .settings import ROOT, settings

PORT = 8000
USAGE = """uv run python -m groundplan            on this computer
uv run python -m groundplan --phone    also for your phone, in the same Wi-Fi"""


def build_page() -> None:
    web = ROOT / "web"
    built = web / "dist" / "index.html"
    sources = [*(web / "src").rglob("*"), *(web / "public").rglob("*"), web / "index.html", web / "package-lock.json"]
    if built.exists() and built.stat().st_mtime > max(file.stat().st_mtime for file in sources):
        return
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("Install Node.js first: https://nodejs.org. Then run this again.")
    print("Building the page. This takes a minute the first time.")
    for step in ("ci", "run build"):
        if subprocess.run([npm, *step.split()], cwd=web).returncode:
            raise SystemExit("The page could not be built. The lines above say why.")


def my_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as way_out:
        way_out.connect(("192.0.2.1", 9))
        return way_out.getsockname()[0]


def main() -> None:
    if sys.argv[1:] not in ([], ["--phone"]):
        raise SystemExit(USAGE)
    phone = "--phone" in sys.argv
    with socket.socket() as taken:
        taken.settimeout(1)
        if taken.connect_ex(("127.0.0.1", PORT)) == 0:
            raise SystemExit(f"Port {PORT} is in use. Is Groundplan already running? Look at http://127.0.0.1:{PORT}")
    if not (ROOT / ".env").exists():
        shutil.copy(ROOT / ".env.example", ROOT / ".env")
    build_page()

    if not settings.openai_api_key.get_secret_value():
        print(f"There is no OpenAI key yet. Put it in {ROOT / '.env'} and start again. You can look around without it.")
    print(f"\nGroundplan is running. Open http://127.0.0.1:{PORT}. The first time, you make your account there.")
    if phone:
        address = my_address()
        settings.allowed_hosts.append(address)
        print(f"On your phone, in the same Wi-Fi: http://{address}:{PORT}")
    print("Stop it with Ctrl+C.\n")
    host = "0.0.0.0" if phone else "127.0.0.1"
    uvicorn.run("groundplan.app:app", host=host, port=PORT, access_log=False)


if __name__ == "__main__":
    main()
