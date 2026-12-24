"""에이전트를 별도 프로세스로 실행한다. 화면을 새로 그려도 실행은 이어진다."""

import atexit
import os
import signal
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class Job:
    process: subprocess.Popen
    run_dir: Path
    log: Path
    title: str
    started: datetime
    stopped: bool = False

    @property
    def running(self) -> bool:
        return self.process.poll() is None

    @property
    def succeeded(self) -> bool:
        return self.process.poll() == 0

    def output(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")

    def stop(self) -> None:
        """에이전트와, 에이전트가 켠 가짜 서버·pytest까지 함께 끈다."""
        if not self.running:
            return
        self.stopped = True
        if sys.platform == "win32":
            command = ["taskkill", "/PID", str(self.process.pid), "/T", "/F"]
            subprocess.run(command, capture_output=True, check=False)
        else:
            os.killpg(self.process.pid, signal.SIGKILL)
        self.process.wait(timeout=10)


def start(root: Path, repo: Path, model: str, url: str, bugs: list[str] | None) -> Job:
    """bugs가 None이면 채점(agent.evaluate), 목록이면 그 버그를 켠 서버에 한 번 실행한다."""
    started = datetime.now()
    run_dir = root / started.strftime("%Y%m%d-%H%M%S-%f")
    root.mkdir(exist_ok=True)
    log = root / f"{run_dir.name}.log"
    module = "agent.evaluate" if bugs is None else "agent"
    command = [sys.executable, "-u", "-m", module, "--model", model]
    command += ["--ollama-url", url, "--out", str(run_dir)]
    if bugs:
        command += ["--bugs", *bugs]
    with log.open("w", encoding="utf-8") as out:
        process = subprocess.Popen(
            command,
            cwd=repo,
            env=os.environ | {"PYTHONUTF8": "1"},
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=sys.platform != "win32",
        )
    title = f"{model} {'채점' if bugs is None else '실행'}"
    job = Job(process, run_dir, log, title, started)
    atexit.register(job.stop)  # 화면을 끄면 실행도 끝낸다
    return job
