"""Everything the app says exists in English and in Vietnamese (app/i18n.py, frontend/src/i18n.tsx)."""
import ast
import io
import json
import re
from pathlib import Path

import openpyxl
import pytest

from app import autofill, backup, documents, i18n, jobs, main, stats
from app.vi import VI

APP = Path(i18n.__file__).parent
FRONTEND = APP.parents[1] / "frontend" / "src"
ELECTRON = APP.parents[1] / "electron"
STRING = r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\''


@pytest.fixture
def vietnamese(client):
    client.put("/api/language", json={"language": "vi"})
    yield
    client.put("/api/language", json={"language": "en"})


def names_in(text: str) -> list[str]:
    return sorted(re.findall(r"\{(\w+)\}", text))


def texts_of_the_server() -> set[str]:
    found = {
        documents.DISK_FULL, jobs.DAMAGED, jobs.INTERRUPTED, backup.NOT_A_BACKUP, stats.NO_SERVICE,
        *stats.STATUS_LABEL.values(), *stats.ACTIVITIES, *main.BOXES.values(), *(d.label for d in autofill.DETAILS),
    }
    for file in APP.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and isinstance(node.args[0], ast.Constant):
                found.add(node.args[0].value)
    return found


def pairs_in(file: Path) -> dict[str, str]:
    """The texts and their Vietnamese from a list in TypeScript or JavaScript."""
    pairs = re.findall(rf"^  ({STRING}|\w+):\s*({STRING}),$", file.read_text(encoding="utf-8"), re.MULTILINE)
    read = lambda s: ast.literal_eval(s) if s[0] in "\"'" else s  # noqa: E731
    return {read(k): read(v) for k, v in pairs}


INTERFACE, SHELL = pairs_in(FRONTEND / "vi.ts"), pairs_in(ELECTRON / "i18n.js")


def test_every_text_of_the_server_has_its_vietnamese():
    assert sorted(texts_of_the_server() - set(VI)) == []


def test_every_text_of_the_desktop_shell_has_its_vietnamese():
    code = (ELECTRON / "main.js").read_text(encoding="utf-8")
    hints = code[code.index("const EXIT_HINTS"):code.index("function describeExit")]
    used = {ast.literal_eval(s) for s in re.findall(rf"\btr\(({STRING})", code) + re.findall(rf"\bentry\(\"\w+\", ({STRING})", code) + re.findall(rf": ({STRING})", hints)}
    assert used == set(SHELL)


@pytest.mark.parametrize("texts", [VI, INTERFACE, SHELL], ids=["server", "interface", "shell"])
def test_the_vietnamese_says_the_same_values(texts):
    assert len(texts) > 40
    for english, vietnamese in texts.items():
        assert vietnamese.strip() == vietnamese != "", english
        assert names_in(english) == names_in(vietnamese), english
        assert english.endswith("…") == vietnamese.endswith("…"), english
        assert vietnamese == VI.get(english, vietnamese) == INTERFACE.get(english, vietnamese), f"{english}: not the same Vietnamese everywhere"


def test_no_text_of_the_interface_is_left_over():
    code = "\n".join(f.read_text(encoding="utf-8") for f in FRONTEND.rglob("*.ts*") if f.name not in ("vi.ts", "i18n.tsx"))
    unused = [t for t in INTERFACE if not any(form in code for form in (json.dumps(t, ensure_ascii=False), f"'{t}'", "'" + t.replace("'", "\\'") + "'"))]
    assert unused == []


def test_the_choice_is_kept(client, vietnamese):
    assert client.get("/api/language").json() == {"language": "vi"}
    assert json.loads(i18n.SETTINGS.read_text(encoding="utf-8")) == {"language": "vi"}
    i18n._chosen = None  # as after closing and opening the app
    assert i18n.language() == "vi"
    client.put("/api/language", json={"language": "en"})
    i18n._chosen = None
    assert i18n.language() == "en"
    assert client.put("/api/language", json={"language": "fr"}).status_code == 422


@pytest.mark.parametrize("content", [None, "", "{", "null", "[]", '{"language": "fr"}'])
def test_before_anyone_has_chosen_it_is_vietnamese(client, content):
    i18n.SETTINGS.unlink(missing_ok=True)
    if content is not None:
        i18n.SETTINGS.write_text(content, encoding="utf-8")
    i18n._chosen = None
    assert i18n.language() == "vi"
    i18n.use("en")


def test_what_is_wrong_is_said_in_the_chosen_language(client, project, vietnamese):
    say = lambda r: r.json()["detail"]  # noqa: E731
    assert say(client.get("/api/projects/99999")).startswith("Không tìm thấy dự án")
    assert say(client.post("/api/projects", json={"name": "  "})) == "Hãy nhập tên."
    assert say(client.post("/api/projects", json={"name": "A" * 201})) == "Tên: dài quá, tối đa 200."
    assert say(client.post("/api/projects", json={"name": "A", "contract_value": 10**12})) == "Giá trị hợp đồng: tối đa là 999,999,999,999."
    assert say(client.post("/api/projects", json={"name": "A", "contract_value": -1})) == "Giá trị hợp đồng: ít nhất phải là 0."
    assert say(client.post("/api/projects", json={"name": "A", "started_at": "0026-05-05"})) == "Hãy kiểm tra ngày 05/05/26: năm phải từ 2000 đến 2100."
    assert say(client.post("/api/projects", json={"name": "A", "started_at": "hôm qua"})) == "Ngày bắt đầu: giá trị này không dùng được."
    assert say(client.post("/api/quotes", json={"quote_date": "2026-12-02", "valid_date": "2026-12-01"})) == "Ngày hết hiệu lực không thể trước ngày báo giá."
    r = client.post(f"/api/projects/{project['id']}/documents", data={"slot": 1}, files={"file": ("cu.doc", b"x")})
    assert say(r).startswith("Không đọc được file .doc.") and "Save As" in say(r)
    client.put("/api/language", json={"language": "en"})
    assert say(client.post("/api/projects", json={"name": "A" * 201})) == "Name: this is too long, the most is 200."


def test_a_saved_message_follows_the_language(client, project, wait_done, vietnamese):
    client.post(f"/api/projects/{project['id']}/documents", data={"slot": 1}, files={"file": ("hong.docx", b"not a word file")})
    said = lambda: wait_done(project["id"])[0]["error"]  # noqa: E731
    assert said().startswith("Không mở được file này.")
    client.put("/api/language", json={"language": "en"})
    assert said() == jobs.DAMAGED
    client.put("/api/language", json={"language": "vi"})
    assert said().startswith("Không mở được file này.")


def test_the_statistics_in_vietnamese(client, vietnamese):
    p = client.post("/api/projects", json={"name": "Đám cưới", "started_at": "2025-08-10", "first_payment_at": "2025-08-11", "first_payment_amount": 5, "contract_value": 9}).json()
    try:
        data = client.get("/api/stats", params={"kind": "quarter", "year": 2025, "index": 3}).json()
        assert data["period"]["label"] == "Quý 3/2025 (tháng 7–9)"
        assert data["projects"][0]["activity"] == ["Bắt đầu", "Thanh toán đợt 1"]
        assert client.get("/api/stats", params={"kind": "month", "year": 2025, "index": 8}).json()["period"]["label"] == "Tháng 8/2025"
        book = openpyxl.load_workbook(io.BytesIO(client.get("/api/stats/export", params={"kind": "month", "year": 2025, "index": 8}).content))
        assert book.sheetnames == ["Tổng hợp", "Dự án", "Còn nợ"]
        said = {c.value for sheet in book for row in sheet for c in row if isinstance(c.value, str)}
        assert "Giá trị hợp đồng của dự án bắt đầu trong kỳ" in said and "Thanh toán đợt 1 đã nhận" in said
        assert {t for t in said if t.isascii()} <= {"VND"}  # nothing stayed in English
    finally:
        client.delete(f"/api/projects/{p['id']}")


def test_templates_are_filled_and_labelled_in_both_languages(client, vietnamese):
    assert "Giá trị hợp đồng" in client.get("/api/project-details").json()
    q = client.post("/api/quotes", json={"quote_number": "7", "customer_name": "Chị Mai", "quote_date": "2026-12-01", "items": [{"description": "", "qty": 2, "unit_price": 1000}]}).json()
    p = client.post(f"/api/quotes/{q['id']}/project").json()
    assert p["description"].splitlines() == ["Từ báo giá 7", "Tên khách hàng: Chị Mai", "- Hạng mục: 2 x 1,000 = 2,000 VND", "Tổng cộng gồm 8% VAT: 2,160 VND"]
    client.delete(f"/api/projects/{p['id']}")
    client.delete(f"/api/quotes/{q['id']}")
