"""Start en herstart Balatro (via `uvx balatrobot serve`) vanuit de bot.

Het spel kan tijdens lange sessies zelf uitvallen. De bot herstart het dan en
speelt dezelfde seed nog eens, zodat we zien of een crash bij een seed hoort
(reproduceerbaar) of toeval is.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from balatro_bot.client import BalatroClient

BALATROBOT_SPEC = "balatrobot@1.5.2"


@dataclass
class GameManager:
    client: BalatroClient
    fast: bool = True
    log_dir: Path = Path("logs")
    start_timeout: float = 90.0
    start_attempts: int = 3
    extra_args: list[str] = field(default_factory=list)
    _proc: subprocess.Popen | None = field(default=None, init=False, repr=False)
    restarts: int = field(default=0, init=False)

    def command(self) -> list[str]:
        cmd = ["uvx", BALATROBOT_SPEC, "serve", "--port", str(self.client.port)]
        if self.fast:
            cmd.append("--fast")
        return cmd + self.extra_args

    def start(self) -> None:
        last = ""
        for attempt in range(1, self.start_attempts + 1):
            self.stop()
            self.log_dir.mkdir(parents=True, exist_ok=True)
            log = (self.log_dir / f"serve-{int(time.time())}-{attempt}.log").open("w")
            self._proc = subprocess.Popen(
                self.command(), stdout=log, stderr=subprocess.STDOUT, start_new_session=True
            )
            deadline = time.monotonic() + self.start_timeout
            while time.monotonic() < deadline:
                if self.client.health():
                    return
                if self._proc.poll() is not None:
                    last = f"serve stopte met code {self._proc.returncode}"
                    break
                time.sleep(1)
            else:
                last = f"geen health-antwoord binnen {self.start_timeout:.0f}s"
            print(f"Start van het spel mislukt (poging {attempt}): {last}")
        raise RuntimeError(f"Kon Balatro niet starten: {last}")

    def restart(self) -> None:
        self.restarts += 1
        self.start()

    def stop(self) -> None:
        if self._proc is None:
            return
        if self._proc.poll() is None:
            try:
                os.killpg(self._proc.pid, signal.SIGTERM)
                self._proc.wait(timeout=15)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(self._proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        self._proc = None
        # Wacht tot de poort vrij is, zodat een nieuwe start niet botst.
        for _ in range(20):
            if not self.client.health():
                break
            time.sleep(0.5)
