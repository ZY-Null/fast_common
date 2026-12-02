"""端到端 API 测试：真实启动 uvicorn 进程，再用 HTTP 打进去。

和 test_api.py（进程内 TestClient）互补：这里覆盖的是
命令行启动 -> 端口监听 -> uvicorn -> FastAPI -> 路由 -> 业务函数 -> 序列化
这一整条真实链路，测试里拿到的就是客户端会拿到的响应。

单独运行：uv run pytest test/test_e2e_api.py -v
"""

import httpx2 as httpx
import pytest

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def api(calc_api_url):
    # 不复用 keep-alive 连接：uvicorn 在未捕获异常（500）之后会 RST 掉那条连接，
    # 复用它会让下一个请求拿到 ReadError，这不是被测代码的问题。
    # 每个请求新建连接，测的才是接口本身的行为。
    limits = httpx.Limits(max_keepalive_connections=0)
    with httpx.Client(base_url=calc_api_url, timeout=10.0, limits=limits) as client:
        yield client


def test_ping_over_real_http(api):
    resp = api.get("/calc/ping")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "service": "calc"}


def test_openapi_exposes_all_routes(api):
    paths = api.get("/openapi.json").json()["paths"]
    assert set(paths) == {"/calc/add", "/calc/sub", "/calc/mul", "/calc/div", "/calc/concat", "/calc/ping"}
    assert paths["/calc/ping"].keys() == {"get"}
    for url in ("/calc/add", "/calc/sub", "/calc/mul", "/calc/div", "/calc/concat"):
        assert "post" in paths[url]


@pytest.mark.parametrize(
    ("url", "payload", "expected"),
    [
        ("/calc/add", {"a": 1, "b": 2}, 3),
        ("/calc/add", {"a": -1.5, "b": 0.5}, -1),
        ("/calc/sub", {"a": 5, "b": 2}, 3),
        ("/calc/sub", {"a": 2, "b": 5}, -3),
        ("/calc/mul", {"a": 3, "b": 4}, 12),
        ("/calc/mul", {"a": -2, "b": 2.5}, -5),
        ("/calc/div", {"a": 8, "b": 2}, 4),
        ("/calc/div", {"a": 1, "b": 3}, 1 / 3),
    ],
)
def test_arithmetic_over_real_http(api, url, payload, expected):
    resp = api.post(url, json=payload)
    assert resp.status_code == 200, resp.text
    assert resp.json() == pytest.approx(expected)


def test_concat_over_real_http(api):
    resp = api.post("/calc/concat", json={"parts": ["a", "b", "c"], "sep": "-"})
    assert resp.status_code == 200
    assert resp.json() == "a-b-c"


def test_concat_uses_empty_sep_by_default(api):
    """sep 有默认值，省略时应能正常跑，验证默认值一路传到了业务函数。"""
    resp = api.post("/calc/concat", json={"parts": ["x", "y"]})
    assert resp.status_code == 200
    assert resp.json() == "xy"


def test_concat_accepts_empty_list(api):
    resp = api.post("/calc/concat", json={"parts": []})
    assert resp.status_code == 200
    assert resp.json() == ""


def test_body_is_flat_for_unpacked_routes(api):
    """register_tool_unpack 的路由：扁平 body 生效，嵌套写法失效。"""
    flat = api.post("/calc/add", json={"a": 1, "b": 2})
    assert flat.status_code == 200

    nested = api.post("/calc/add", json={"operands": {"a": 1, "b": 2}})
    assert nested.status_code == 422
    locs = [item["loc"] for item in nested.json()["detail"]]
    assert ["body", "a"] in locs
    assert ["body", "b"] in locs


def test_body_is_flat_for_discrete_param_route(api):
    """register_tool + Body(...) 的路由同样是扁平 body。"""
    assert api.post("/calc/mul", json={"a": 2, "b": 3}).status_code == 200
    assert api.post("/calc/mul", json={"a": 2}).status_code == 422


def test_query_params_are_rejected_on_post_routes(api):
    """POST 路由的参数在 body 里，只放在 query 里应校验失败。"""
    resp = api.post("/calc/add?a=1&b=2")
    assert resp.status_code == 422
    locs = [item["loc"] for item in resp.json()["detail"]]
    assert ["body", "a"] in locs and ["body", "b"] in locs


@pytest.mark.parametrize("url", ["/calc/add", "/calc/sub", "/calc/mul", "/calc/div"])
def test_missing_required_field_returns_422(api, url):
    resp = api.post(url, json={"a": 1})
    assert resp.status_code == 422
    detail = resp.json()["detail"][0]
    assert detail["type"] == "missing"
    assert detail["loc"] == ["body", "b"]


def test_non_numeric_input_returns_422(api):
    resp = api.post("/calc/add", json={"a": "abc", "b": 1})
    assert resp.status_code == 422
    assert resp.json()["detail"][0]["type"] == "float_parsing"


def test_division_by_zero_surfaces_as_500(api):
    """业务异常在真实服务里是 500，而不是把异常抛给调用方。"""
    resp = api.post("/calc/div", json={"a": 1, "b": 0})
    assert resp.status_code == 500


def test_unknown_route_returns_404(api):
    assert api.post("/calc/nope", json={}).status_code == 404


def test_docs_endpoint_available(api):
    assert api.get("/docs").status_code == 200


def test_server_survives_a_failing_request(api):
    """一个 500 不该把服务打挂，后续请求仍然正常。"""
    assert api.post("/calc/div", json={"a": 1, "b": 0}).status_code == 500
    assert api.post("/calc/add", json={"a": 2, "b": 3}).json() == 5
    assert api.get("/calc/ping").status_code == 200
