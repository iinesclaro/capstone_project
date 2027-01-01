from capstone_project import auth
from capstone_project.storage import JsonDocStore, Repo


def test_password_is_hashed_and_verifies():
    encoded = auth.hash_password("correct horse battery")
    assert encoded != "correct horse battery"
    assert auth.verify_password("correct horse battery", encoded)
    assert not auth.verify_password("wrong password", encoded)


def test_register_and_login_new_account(tmp_path):
    store = JsonDocStore(tmp_path / "data.json")
    user_id = auth.register_account(store, "Person@Example.com", "password123")
    found_id, email = auth.authenticate(store, "person@example.com", "password123")
    assert found_id == user_id
    assert email == "person@example.com"
    assert auth.is_account_user(store, user_id)


def test_claim_existing_user_id_keeps_existing_trips(tmp_path):
    store = JsonDocStore(tmp_path / "data.json")
    old_id = "guest-abc123"
    repo = Repo(store, old_id)
    trip, _ = repo.create_trip({"trip_destination": "Lisbon"})

    claimed_id = auth.register_account(
        store, "traveller@example.com", "password123",
        existing_user_id=old_id,
    )

    assert claimed_id == old_id
    assert Repo(store, old_id).trip(trip["id"])["trip_destination"] == "Lisbon"
    assert auth.authenticate(store, "traveller@example.com", "password123")[0] == old_id


def test_duplicate_email_and_wrong_password_are_rejected(tmp_path):
    store = JsonDocStore(tmp_path / "data.json")
    auth.register_account(store, "person@example.com", "password123")

    try:
        auth.register_account(store, "PERSON@example.com", "password456")
        assert False, "duplicate email should fail"
    except ValueError as exc:
        assert "already exists" in str(exc)

    try:
        auth.authenticate(store, "person@example.com", "wrongpassword")
        assert False, "wrong password should fail"
    except ValueError as exc:
        assert "incorrect" in str(exc)


def test_password_length_is_validated():
    try:
        auth.hash_password("short")
        assert False, "short password should fail"
    except ValueError as exc:
        assert "8 characters" in str(exc)
