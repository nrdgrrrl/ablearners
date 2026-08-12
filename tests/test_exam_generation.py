import re

from app import exam_selection


def csrf_token(client):
    client.get("/")
    with client.session_transaction() as flask_session:
        return flask_session["_csrf_token"]


def test_exam_has_thirty_unique_concepts():
    selected = exam_selection(__import__("random").Random(9))
    assert len(selected) == 30
    assert len({item["concept_id"] for item in selected}) == 30


def test_exam_does_not_reveal_correct_mapping_before_submission(app_client):
    _app, client = app_client
    response = client.post("/exam/start", data={"csrf_token": csrf_token(client)}, follow_redirects=False)
    page = client.get(response.headers["Location"]).get_data(as_text=True)
    assert response.status_code == 302
    assert "Submit exam" in page
    assert "correct_choice_id" not in page
    assert "Feedback is held until you submit" in page
