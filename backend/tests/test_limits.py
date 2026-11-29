from conftest import default_project_id


def _upload_bytes(client, pid, name, raw: bytes):
    return client.post(
        "/api/datasets/upload",
        data={"project_id": pid},
        files={"file": (name, raw, "text/csv")},
    )


def test_oversize_bytes_rejected_with_plain_message(client):
    pid = default_project_id(client)
    # ~61 MB: a filler column line of 60 bytes, enough rows to exceed 60 MB.
    line = ("x" * 58 + ",1\n").encode()
    raw = b"filler,c\n" + line * ((61 * 1024 * 1024) // len(line))
    resp = _upload_bytes(client, pid, "big.csv", raw)
    assert resp.status_code == 413
    assert "60 MB" in resp.json()["detail"]
    assert "Traceback" not in resp.text


def test_too_many_rows_rejected_with_plain_message(client):
    pid = default_project_id(client)
    raw = b"c\n" + b"1\n" * 1_000_001
    resp = _upload_bytes(client, pid, "rows.csv", raw)
    assert resp.status_code == 413
    assert "1,000,000 rows" in resp.json()["detail"]


def test_file_at_the_row_limit_loads(client):
    pid = default_project_id(client)
    raw = b"c\n" + b"1\n" * 1_000_000
    resp = _upload_bytes(client, pid, "limit.csv", raw)
    assert resp.status_code == 200
    assert resp.json()["row_count"] == 1_000_000
