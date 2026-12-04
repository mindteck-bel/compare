from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

FIXTURES = Path(__file__).parent / "fixtures"
client = TestClient(app)


def test_health():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["ok"] is True


def test_formats():
    res = client.get("/api/formats")
    assert res.status_code == 200
    exts = res.json()["allowed_extensions"]
    assert ".pdf" in exts
    assert ".docx" in exts
    assert ".epub" in exts


def test_compare_txt_and_export():
    with (FIXTURES / "left.txt").open("rb") as left, (FIXTURES / "right.txt").open("rb") as right:
        res = client.post(
            "/api/compare",
            files={
                "left": ("left.txt", left, "text/plain"),
                "right": ("right.txt", right, "text/plain"),
            },
            data={"text_only": "false"},
        )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["stats"]["total"] >= 1
    assert data["session_id"]
    assert data.get("text_only") is False
    sid = data["session_id"]

    j = client.get(f"/api/compare/{sid}/export.json")
    assert j.status_code == 200
    assert "hunks" in j.json()

    h = client.get(f"/api/compare/{sid}/export.html")
    assert h.status_code == 200
    assert "Document compare report" in h.text

    pdf = client.get(f"/api/compare/{sid}/export.mistakes.pdf")
    assert pdf.status_code == 200
    assert pdf.content[:4] == b"%PDF"


def test_compare_docx():
    with (FIXTURES / "left.docx").open("rb") as left, (FIXTURES / "right.docx").open("rb") as right:
        res = client.post(
            "/api/compare",
            files={
                "left": ("left.docx", left, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
                "right": ("right.docx", right, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            },
        )
    assert res.status_code == 200, res.text
    assert res.json()["stats"]["substantive"] >= 1


def test_index_served():
    res = client.get("/")
    assert res.status_code == 200
    assert "Compare" in res.text
