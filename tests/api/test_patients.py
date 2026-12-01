from datetime import date

from factories import make_patient


def lookup(client, name: str, dob: str):
    return client.get("/patients/lookup", params={"name": name, "dob": dob})


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_exact_name_and_dob_returns_patient(client, db):
    patient = make_patient(db, name="Sarah Khan", dob=date(1992, 3, 3))

    response = lookup(client, "Sarah Khan", "1992-03-03")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == patient.id
    assert body["name"] == "Sarah Khan"
    assert body["dob"] == "1992-03-03"


def test_misspelled_name_still_matches(client, db):
    patient = make_patient(db, name="Sarah Khan", dob=date(1992, 3, 3))

    response = lookup(client, "sara khan", "1992-03-03")

    assert response.status_code == 200
    assert response.json()["id"] == patient.id


def test_right_name_wrong_dob_is_not_found(client, db):
    make_patient(db, name="Sarah Khan", dob=date(1992, 3, 3))

    response = lookup(client, "Sarah Khan", "1992-03-04")

    assert response.status_code == 404
    assert response.json()["detail"] == "patient_not_found"


def test_unrelated_name_with_matching_dob_is_not_found(client, db):
    make_patient(db, name="Sarah Khan", dob=date(1992, 3, 3))

    response = lookup(client, "Muhammad Bilal", "1992-03-03")

    assert response.status_code == 404
    assert response.json()["detail"] == "patient_not_found"


def test_shared_dob_picks_closest_name(client, db):
    make_patient(db, name="Ali Raza", dob=date(1985, 7, 20))
    hamza = make_patient(db, name="Hamza Ahmed", dob=date(1985, 7, 20))

    response = lookup(client, "Hamza Ahmad", "1985-07-20")

    assert response.status_code == 200
    assert response.json()["id"] == hamza.id
