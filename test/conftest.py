"""测试公共夹具：直接加载 examples/fast_common_base.py 里的示例路由。"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_PATH = ROOT / "examples" / "fast_common_base.py"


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
