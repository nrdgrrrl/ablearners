import io
import re

import pytest

from app import db as app_db, variant_index
from storage import iso, now_utc


def csrf_token(client):
    client.get("/")
    with client.session_transaction() as flask_session:
        return flask_session["_csrf_token"]


def test_core_routes_and_source_link(app_client):
    _app, client = app_client
    for path in ("/", "/study", "/exam", "/settings", "/source/guide.pdf"):
        response = client.get(path)
        assert response.status_code == 200, path
    assert client.get("/").get_data(as_text=True).count("Start a study round") >= 1


def test_study_answer_is_stored_once_and_feedback_requires_next(app_client):
    _app, client = app_client
    token = csrf_token(client)
    redirect = client.post("/study/start", data={"csrf_token": token}, follow_redirects=False)
    html = client.get(redirect.headers["Location"]).get_data(as_text=True)
    session_id = re.search(r'name="session_id" value="(\d+)"', html).group(1)
    position = re.search(r'name="position" value="(\d+)"', html).group(1)
    response = client.post("/study/answer", data={"csrf_token": token, "session_id": session_id, "position": position, "choice_id": "a"}, follow_redirects=True)
    assert response.status_code == 200
    assert "Next question" in response.get_data(as_text=True)
    client.post("/study/answer", data={"csrf_token": token, "session_id": session_id, "position": position, "choice_id": "b"})
    from app import db as app_db
    db = app_db()
    assert db.execute("SELECT COUNT(*) AS n FROM attempts").fetchone()["n"] == 1
    db.close()


def test_exam_submission_is_idempotent_and_25_is_pass_threshold(app_client):
    _app, client = app_client
    token = csrf_token(client)
    redirect = client.post("/exam/start", data={"csrf_token": token}, follow_redirects=False)
    html = client.get(redirect.headers["Location"]).get_data(as_text=True)
    session_id = re.search(r'name="session_id" value="(\d+)"', html).group(1)
    client.post("/exam/submit", data={"csrf_token": token, "session_id": session_id})
    first = client.get(f"/exam/{session_id}/results").get_data(as_text=True)
    client.post("/exam/submit", data={"csrf_token": token, "session_id": session_id})
    second = client.get(f"/exam/{session_id}/results").get_data(as_text=True)
    assert first == second
    assert "25" in second


def test_malformed_settings_post_flashes_and_redirects(app_client):
    _app, client = app_client
    token = csrf_token(client)
    response = client.post(
        "/settings",
        data={"csrf_token": token, "session_length": "not-a-number", "test_at": "2026-99-99T99:99"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    page = client.get(response.headers["Location"]).get_data(as_text=True)
    assert "Settings rejected" in page


@pytest.mark.parametrize(
    "path",
    [
        "/study/start",
        "/study/answer",
        "/study/next",
        "/exam/start",
        "/exam/answer",
        "/exam/submit",
        "/settings",
        "/import",
        "/reset",
    ],
)
def test_state_changing_posts_require_csrf(path, app_client):
    _app, client = app_client
    assert client.post(path).status_code == 400
    assert client.post(path, data={"csrf_token": "wrong-token"}).status_code == 400


@pytest.mark.parametrize("session_id", [None, "not-an-integer", "0"])
def test_study_answer_rejects_missing_or_invalid_session_id(app_client, session_id):
    _app, client = app_client
    token = csrf_token(client)
    client.post("/study/start", data={"csrf_token": token})
    data = {"csrf_token": token, "position": "0", "choice_id": "a"}
    if session_id is not None:
        data["session_id"] = session_id
    response = client.post("/study/answer", data=data)
    assert response.status_code == 400
    db = app_db()
    assert db.execute("SELECT COUNT(*) AS n FROM attempts").fetchone()["n"] == 0
    db.close()


def test_oversized_import_is_rejected_with_413(app_client):
    _app, client = app_client
    token = csrf_token(client)
    response = client.post(
        "/import",
        data={
            "csrf_token": token,
            "progress_file": (io.BytesIO(b"x" * (_app.config["MAX_CONTENT_LENGTH"] + 1)), "too-large.json"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 413
    assert "too large" in response.get_data(as_text=True).lower()


def test_exam_response_ms_is_unknown_without_per_question_display_times(app_client):
    _app, client = app_client
    token = csrf_token(client)
    redirect = client.post("/exam/start", data={"csrf_token": token}, follow_redirects=False)
    session_id = re.search(r"session_id=(\d+)", redirect.headers["Location"]).group(1)
    client.post("/exam/submit", data={"csrf_token": token, "session_id": session_id})
    db = app_db()
    assert db.execute("SELECT COUNT(*) AS n FROM attempts WHERE response_ms IS NOT NULL").fetchone()["n"] == 0
    db.close()


def test_sparse_attempt_sequences_use_count_based_scheduler_ordinal(app_client):
    _app, client = app_client
    token = csrf_token(client)
    redirect = client.post("/study/start", data={"csrf_token": token}, follow_redirects=False)
    session_id = int(re.search(r"session_id=(\d+)", redirect.headers["Location"]).group(1))
    db = app_db()
    item = db.execute("SELECT * FROM study_items WHERE session_id=? AND position=0", (session_id,)).fetchone()
    _, variant = variant_index()[(item["concept_id"], item["variant_id"])]
    wrong_choice = next(choice["id"] for choice in variant["choices"] if choice["id"] != variant["correct_choice_id"])
    displayed_order = item["displayed_choice_order"]
    timestamp = iso(now_utc())
    for sequence in (10, 20):
        db.execute(
            "INSERT INTO attempts(attempt_sequence, session_id, concept_id, variant_id, mode, shown_at, answered_at, selected_choice_id, correct, displayed_choice_order, response_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (sequence, session_id, item["concept_id"], item["variant_id"], "study", timestamp, timestamp, wrong_choice, 0, displayed_order, None),
        )
    db.close()

    client.post("/study/answer", data={"csrf_token": token, "session_id": session_id, "position": "0", "choice_id": wrong_choice})
    db = app_db()
    progress = db.execute("SELECT minimum_attempt_index FROM concept_progress WHERE concept_id=?", (item["concept_id"],)).fetchone()
    assert progress["minimum_attempt_index"] == 8
    assert db.execute("SELECT attempt_sequence FROM attempts ORDER BY id DESC LIMIT 1").fetchone()["attempt_sequence"] == 3
    db.close()
