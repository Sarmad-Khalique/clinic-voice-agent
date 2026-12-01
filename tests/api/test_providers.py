from factories import make_provider


def test_lists_providers_by_name(client, db):
    carter = make_provider(db, name="Dr. James Carter")
    malik = make_provider(db, name="Dr. Ayesha Malik")

    response = client.get("/providers")

    assert response.status_code == 200
    assert response.json() == [
        {"id": malik.id, "name": "Dr. Ayesha Malik", "specialty": "General practice"},
        {"id": carter.id, "name": "Dr. James Carter", "specialty": "General practice"},
    ]


def test_no_providers_returns_empty_list(client):
    assert client.get("/providers").json() == []
