import re


def test_core_routes_and_source_link(app_client):
    _app, client = app_client
    for path in ("/", "/study", "/exam", "/settings", "/source/guide.pdf"):
        response = client.get(path)
        assert response.status_code == 200, path
    assert client.get("/").get_data(as_text=True).count("Start a study round") >= 1


def test_study_answer_is_stored_once_and_feedback_requires_next(app_client):
    _app, client = app_client
    redirect = client.post("/study/start", follow_redirects=False)
    html = client.get(redirect.headers["Location"]).get_data(as_text=True)
    session_id = re.search(r'name="session_id" value="(\d+)"', html).group(1)
    position = re.search(r'name="position" value="(\d+)"', html).group(1)
    response = client.post("/study/answer", data={"session_id": session_id, "position": position, "choice_id": "a"}, follow_redirects=True)
    assert response.status_code == 200
    assert "Next question" in response.get_data(as_text=True)
    client.post("/study/answer", data={"session_id": session_id, "position": position, "choice_id": "b"})
    from app import db as app_db
    db = app_db()
    assert db.execute("SELECT COUNT(*) AS n FROM attempts").fetchone()["n"] == 1
    db.close()


def test_exam_submission_is_idempotent_and_25_is_pass_threshold(app_client):
    _app, client = app_client
    redirect = client.post("/exam/start", follow_redirects=False)
    html = client.get(redirect.headers["Location"]).get_data(as_text=True)
    session_id = re.search(r'name="session_id" value="(\d+)"', html).group(1)
    client.post("/exam/submit", data={"session_id": session_id})
    first = client.get(f"/exam/{session_id}/results").get_data(as_text=True)
    client.post("/exam/submit", data={"session_id": session_id})
    second = client.get(f"/exam/{session_id}/results").get_data(as_text=True)
    assert first == second
    assert "25" in second
