"""실제로 서버와 pytest를 띄워 확인한다."""

import pytest

from agent.runner import ServerError, run_tests, shop_server

CODE = '''
def test_pass(client):
    assert client.get("/products/1").status_code == 200

def test_fail(client):
    assert client.get("/products/1").status_code == 404

def test_error(client):
    client.get("/products/1").json()["no_such_field"]

def test_error_after_rejection(client, new_user):
    r = client.post("/orders", json={"shipping_address": "12345"}, headers=new_user())
    r.json()["id"]

def test_order(client, new_user):
    h = new_user()
    client.post("/cart/items", json={"product_id": 7, "quantity": 1}, headers=h)
    r = client.post("/orders", json={"shipping_address": "12345"}, headers=h)
    assert r.status_code == 201

def test_state_was_reset(client):
    assert client.get("/products/7").json()["stock"] == 1

def test_other_host(client):
    client.get("http://example.com/")

def test_other_ip(client):
    client.get("http://192.0.2.1/")

def test_other_port(client):
    client.get("http://127.0.0.1:1/")

def test_subprocess(client):
    import subprocess, sys
    subprocess.run([sys.executable, "-c", ""])
'''


def test_outcomes_are_separated_and_sandboxed(tmp_path):
    folder = tmp_path / "tests"
    folder.mkdir()
    (folder / "test_a.py").write_text(CODE, encoding="utf-8")
    (folder / "test_b.py").write_text("no_such_name\n", encoding="utf-8")
    with shop_server([], tmp_path / "server.log") as port:
        rows, stopped = run_tests(folder, port)

    assert stopped == ""
    broken = [r for r in rows if r.get("file") == "test_b.py"]
    assert len(broken) == 1
    assert "no_such_name" in broken[0]["message"]
    by_name = {r["function"]: r for r in rows if "function" in r}
    assert {name: r["outcome"] for name, r in by_name.items()} == {
        "test_pass": "pass",
        "test_fail": "fail",
        "test_error": "error",
        "test_error_after_rejection": "error",
        "test_order": "pass",
        "test_state_was_reset": "pass",
        "test_other_host": "error",
        "test_other_ip": "error",
        "test_other_port": "error",
        "test_subprocess": "error",
    }
    assert "거절됨" not in by_name["test_error"]["message"]
    assert "거절됨: POST /orders 400" in by_name["test_error_after_rejection"]["message"]
    assert "200 == 404" in by_name["test_fail"]["message"]
    for name in ("test_other_host", "test_other_ip", "test_other_port", "test_subprocess"):
        assert "허용하지 않은 동작" in by_name[name]["message"]


def test_timeout_keeps_finished_results(tmp_path):
    folder = tmp_path / "tests"
    folder.mkdir()
    code = "import time\ndef test_1(): pass\ndef test_2(): time.sleep(60)\n"
    (folder / "test_a.py").write_text(code, encoding="utf-8")
    with shop_server([], tmp_path / "server.log") as port:
        rows, stopped = run_tests(folder, port, timeout=6)
    assert [r["function"] for r in rows] == ["test_1"]
    assert "제한 시간" in stopped


def test_server_that_cannot_start_is_reported(tmp_path):
    with pytest.raises(ServerError), shop_server(["no-such-bug"], tmp_path / "s.log"):
        pass
