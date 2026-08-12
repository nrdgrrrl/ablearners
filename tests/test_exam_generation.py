import re
import random

import app as app_module
import pytest

from app import exam_selection


def csrf_token(client):
    client.get("/")
    with client.session_transaction() as flask_session:
        return flask_session["_csrf_token"]


def test_exam_has_thirty_unique_concepts():
    selected = exam_selection(random.Random(9))
    assert len(selected) == 30
    assert len({item["concept_id"] for item in selected}) == 30


def test_exam_selection_does_not_round_robin_topics(monkeypatch):
    bank = [{"concept_id": f"main-{index}", "topic": "main"} for index in range(59)]
    bank.append({"concept_id": "tiny-topic", "topic": "tiny"})
    monkeypatch.setattr(app_module, "load_questions", lambda: bank)

    selected = exam_selection(random.Random(0))

    assert len(selected) == 30
    assert all(item["topic"] == "main" for item in selected)


def test_exam_selection_rejects_a_bank_with_fewer_than_thirty_concepts(monkeypatch):
    monkeypatch.setattr(app_module, "load_questions", lambda: [{"concept_id": str(index)} for index in range(29)])

    with pytest.raises(ValueError, match="fewer than 30 concepts"):
        exam_selection(random.Random(0))


def test_exam_does_not_reveal_correct_mapping_before_submission(app_client):
    _app, client = app_client
    response = client.post("/exam/start", data={"csrf_token": csrf_token(client)}, follow_redirects=False)
    page = client.get(response.headers["Location"]).get_data(as_text=True)
    assert response.status_code == 302
    assert "Submit exam" in page
    assert "correct_choice_id" not in page
    assert "Feedback is held until you submit" in page
