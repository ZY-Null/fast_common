"""测试公共夹具。

- demo_router：直接加载 examples/fast_common_base.py 里的示例路由（进程内测试用）
- calc_api_url / calc_mcp_url：用子进程真实启动 examples/fast_common_calc.py，
  返回可访问的地址（e2e 测试用）
"""

import importlib.util
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx2 as httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_PATH = ROOT / "examples" / "fast_common_base.py"
CALC_SCRIPT = ROOT / "examples" / "fast_common_calc.py"

STARTUP_TIMEOUT = 30.0


@pytest.fixture(scope="session")
def demo_router():
    spec = importlib.util.spec_from_file_location("fast_common_example", EXAMPLE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.router


@pytest.fixture()
def sample_file(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_text("hello-fast-common", encoding="utf-8")
    return path


@pytest.fixture()
def gbk_file(tmp_path):
    path = tmp_path / "sample_gbk.txt"
    path.write_text("你好世界", encoding="gbk")
    return path


def free_port() -> int:
    """让内核挑一个空闲端口再释放。

    有小概率被别的进程抢走，但比写死端口导致并行跑测试时冲突要可靠得多。
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_until_serving(proc: subprocess.Popen, port: int, log) -> None:
    """等到端口真的能建立 TCP 连接并且能返回 HTTP 响应。

    只等端口可连是不够的：uvicorn 在 lifespan 完成前就已经 listen 了。
    """
    deadline = time.monotonic() + STARTUP_TIMEOUT
    last_error = None
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            log.seek(0)
            raise RuntimeError(
                f"service exited with code {proc.returncode} before serving\n"
                f"--- service output ---\n{log.read()}"
            )
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                pass
            httpx.get(f"http://127.0.0.1:{port}/", timeout=1.0)
            return
        except (OSError, httpx.HTTPError) as exc:
            last_error = exc
            time.sleep(0.1)
    log.seek(0)
    raise RuntimeError(
        f"service did not serve port {port} within {STARTUP_TIMEOUT}s: {last_error}\n"
        f"--- service output ---\n{log.read()}"
    )


@contextmanager
def spawn_service(mode: str, port: int):
    """按 examples/fast_common_calc.py 的命令行约定启动一个真实服务进程。"""
    if mode == "api":
        argv = ["api", str(port)]
    elif mode == "mcp":
        argv = ["mcp", "streamable-http", str(port)]
    else:
        raise ValueError(f"unknown mode: {mode}")

    env = dict(os.environ)
    # 被测服务的 import 路径：不依赖 -e 安装，也不依赖 pytest 的 pythonpath 配置
    paths = [str(ROOT / "src"), str(ROOT)]
    if existing := env.get("PYTHONPATH"):
        paths.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(paths)
    env["PYTHONUNBUFFERED"] = "1"

    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as log:
        proc = subprocess.Popen(
            [sys.executable, str(CALC_SCRIPT), *argv],
            cwd=str(ROOT),
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            # 独立进程组，teardown 时能连同子进程一起收掉
            start_new_session=True,
        )
        try:
            _wait_until_serving(proc, port, log)
            yield f"http://127.0.0.1:{port}"
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(os.getpgid(proc.pid), 15)
                except (ProcessLookupError, PermissionError):
                    proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(proc.pid), 9)
                except (ProcessLookupError, PermissionError):
                    proc.kill()
                proc.wait(timeout=5)


@pytest.fixture(scope="module")
def calc_api_url():
    with spawn_service("api", free_port()) as url:
        yield url


@pytest.fixture(scope="module")
def calc_mcp_url():
    with spawn_service("mcp", free_port()) as url:
        yield f"{url}/mcp"
