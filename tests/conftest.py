from __future__ import annotations

import os

import pytest


@pytest.fixture()
def app_client(tmp_path):
    os.environ["ABLEARNERS_DATABASE"] = str(tmp_path / "progress.sqlite3")
    from app import app

    app.config.update(TESTING=True, DATABASE=os.environ["ABLEARNERS_DATABASE"])
    with app.test_client() as client:
        yield app, client
