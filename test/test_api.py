"""FastAPI 侧测试：examples/fast_common_base.py 的三个路由。

单独运行：uv run pytest test/test_api.py -v
"""

import pytest
from fastapi.testclient import TestClient

from fast_common import FastapiMgr

HTTP_URL = "/read-file-http"
MCP_URL = "/read-file-mcp"
UNPACK_URL = "/read-file-unpack"


@pytest.fixture()
def client(demo_router):
    mgr = FastapiMgr()
    mgr.load_tools_router(demo_router)
    return TestClient(mgr.api)


@pytest.fixture()
def openapi(client):
    return client.get("/openapi.json").json()


def test_routes_registered(openapi):
    paths = openapi["paths"]
    assert HTTP_URL in paths
    assert MCP_URL in paths
    assert UNPACK_URL in paths
    for url in (HTTP_URL, MCP_URL, UNPACK_URL):
        assert "post" in paths[url]


def test_read_file_httpversion_returns_content(client, sample_file):
    resp = client.post(HTTP_URL, json={"file_path": str(sample_file)})
    assert resp.status_code == 200
    assert resp.json() == "hello-fast-common"


def test_read_file_mcpversion_returns_content(client, sample_file):
    resp = client.post(MCP_URL, json={"file_path": str(sample_file), "encoding": "utf-8"})
    assert resp.status_code == 200
    assert resp.json() == "hello-fast-common"


def test_unpack_accepts_flat_json_body(client, sample_file):
    """register_tool_unpack 展开后仍应是扁平 JSON body。"""
    resp = client.post(UNPACK_URL, json={"file_path": str(sample_file)})
    assert resp.status_code == 200
    assert resp.json() == "hello-fast-common"


def test_unpack_body_is_flat_not_nested(openapi):
    """回归：展开参数必须留在 body 里，而不是被 FastAPI 当成 query 参数。"""
    op = openapi["paths"][UNPACK_URL]["post"]
    assert "requestBody" in op
    assert op.get("parameters", []) == []
    props = openapi["components"]["schemas"][
        op["requestBody"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]
    ]["properties"]
    assert set(props) == {"file_path", "encoding"}
    assert "req_body" not in props


def test_unpack_rejects_nested_body(client, sample_file):
    """旧的嵌套写法（{"req_body": ...}）不应再被接受。"""
    resp = client.post(UNPACK_URL, json={"req_body": {"file_path": str(sample_file)}})
    assert resp.status_code == 422
    locs = [err["loc"] for err in resp.json()["detail"]]
    assert ["body", "file_path"] in locs


def test_unpack_rejects_missing_required_field(client):
    resp = client.post(UNPACK_URL, json={"encoding": "utf-8"})
    assert resp.status_code == 422
    detail = resp.json()["detail"][0]
    assert detail["type"] == "missing"
    assert detail["loc"] == ["body", "file_path"]


def test_unpack_rejects_query_params(client, sample_file):
    """扁平参数是 body 而非 query，用 query 传应失败。"""
    resp = client.post(f"{UNPACK_URL}?file_path={sample_file}")
    assert resp.status_code == 422


def test_unpack_honours_encoding(client, gbk_file):
    resp = client.post(UNPACK_URL, json={"file_path": str(gbk_file), "encoding": "gbk"})
    assert resp.status_code == 200
    assert resp.json() == "你好世界"


def test_unknown_path_returns_404(client):
    assert client.post("/no-such-route", json={}).status_code == 404
