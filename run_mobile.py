"""Запустить API и Expo для демонстрации MotorPlus из VS Code."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent


def available(url):
    try:
        with urlopen(url, timeout=1) as response:
            return response.status == 200
    except (OSError, URLError):
        return False


def main():
    npm = shutil.which("npm")
    if npm is None:
        print("Для запуска установите Node.js с npm.", flush=True)
        return 1
    processes = []
    try:
        if not available("http://127.0.0.1:8765/api/health"):
            processes.append(subprocess.Popen(
                [sys.executable, "-B", str(ROOT / "mobile_api.py")], cwd=ROOT,
            ))
        mobile = ROOT / "mobile"
        if not available("http://localhost:8081/"):
            if not (mobile / "node_modules" / ".bin" / "expo").exists():
                print("Устанавливаю зависимости мобильного приложения…", flush=True)
                subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=mobile, check=True)
            processes.append(subprocess.Popen(
                [npm, "run", "web", "--", "--localhost", "--port", "8081"],
                cwd=mobile, env={**os.environ, "CI": "1"},
            ))
        deadline = time.monotonic() + 120
        while not (available("http://127.0.0.1:8765/api/health") and available("http://localhost:8081/")):
            if any(process.poll() is not None for process in processes):
                raise RuntimeError("Один из серверов завершился. Проверьте сообщения выше.")
            if time.monotonic() > deadline:
                raise RuntimeError("Серверы не запустились за две минуты.")
            time.sleep(0.5)
        print("MOTORPLUS_READY http://localhost:8081", flush=True)
        while True:
            if any(process.poll() is not None for process in processes):
                raise RuntimeError("Сервер остановился. Перезапустите демонстрацию.")
            time.sleep(1)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"MotorPlus: {error}", flush=True)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
