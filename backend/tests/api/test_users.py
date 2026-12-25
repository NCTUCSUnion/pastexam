import uuid

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.api.services.users import (
    create_user,
    delete_user,
    get_users,
    update_user,
)
from app.main import app
from app.models.models import User, UserCreate, UserRoles, UserUpdate
from app.utils.auth import get_current_user
from app.utils.sessions import create_session, rotate_refresh_token

ADMIN_PATH = "/users/admin/users"


@pytest.mark.asyncio
async def test_admin_can_create_and_delete_user(client):
    unique_suffix = uuid.uuid4().hex[:8]
    payload = {
        "name": f"test-user-{unique_suffix}",
        "email": f"test-{unique_suffix}@example.com",
        "password": "StrongPass123",
        "is_admin": False,
    }
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=1,
        is_admin=True,
    )

    try:
        create_response = await client.post(ADMIN_PATH, json=payload)
        assert create_response.status_code == 200
        created = create_response.json()
        assert created["email"] == payload["email"]
        assert created["name"] == payload["name"]

        delete_response = await client.delete(f"{ADMIN_PATH}/{created['id']}")
        assert delete_response.status_code == 200
        assert delete_response.json()["detail"] == "User suspended successfully"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_non_admin_cannot_access_admin_user_routes(client):
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=2,
        is_admin=False,
    )

    try:
        list_response = await client.get(ADMIN_PATH)
        assert list_response.status_code == 403

        payload = {
            "name": "no-admin",
            "email": "no-admin@example.com",
            "password": "password123",
            "is_admin": False,
        }
        create_response = await client.post(ADMIN_PATH, json=payload)
        assert create_response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_admin_can_list_users(client):
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=1,
        is_admin=True,
    )

    try:
        response = await client.get(ADMIN_PATH)
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 1, "Expected at least one user in seed data"
        assert 1 <= len(data["items"]) <= 10
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_admin_can_update_user(client, session_maker):
    unique = uuid.uuid4().hex[:8]
    async with session_maker() as session:
        user = User(
            name=f"update-target-{unique}",
            email=f"update-{unique}@example.com",
            is_admin=False,
            is_local=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        user_id = user.id

    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=1,
        is_admin=True,
    )

    try:
        response = await client.put(
            f"{ADMIN_PATH}/{user_id}",
            json={"name": f"updated-{unique}", "is_admin": True},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["name"] == f"updated-{unique}"
        assert body["is_admin"] is True
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            record = await session.get(User, user_id)
            await session.delete(record)
            await session.commit()


@pytest.mark.asyncio
async def test_spaces_around_a_user_name_are_removed(client, session_maker):
    name = f"spaces-{uuid.uuid4().hex[:8]}"
    account = {"email": f"{name}@example.com", "password": "StrongPass123"}
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=1,
        is_admin=True,
    )

    try:
        # The last one is a full-width space
        created = await client.post(
            ADMIN_PATH, json={"name": f" {name} \u3000", **account}
        )
        assert created.status_code == 200
        assert created.json()["name"] == created.json()["nickname"] == name
        login = await client.post(
            "/auth/login", data={"username": name, "password": account["password"]}
        )
        assert login.status_code == 200

        path = f"{ADMIN_PATH}/{created.json()['id']}"
        renamed = await client.put(path, json={"name": f" {name} 2 "})
        assert renamed.json()["name"] == f"{name} 2"

        blank = {"name": "  "}
        assert (await client.put(path, json=blank)).status_code == 422
        response = await client.post(ADMIN_PATH, json={**account, **blank})
        assert response.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(User).where(User.email == account["email"]))
            await session.commit()


@pytest.mark.asyncio
async def test_update_user_prevents_duplicate_email(client, session_maker):
    unique = uuid.uuid4().hex[:8]
    other = uuid.uuid4().hex[:8]
    async with session_maker() as session:
        existing = User(
            name=f"existing-user-{unique}",
            email=f"existing-{unique}@example.com",
            is_admin=False,
            is_local=True,
        )
        target = User(
            name=f"target-user-{other}",
            email=f"target-{other}@example.com",
            is_admin=False,
            is_local=True,
        )
        session.add_all([existing, target])
        await session.commit()
        await session.refresh(target)
        target_id = target.id

    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=1,
        is_admin=True,
    )

    try:
        response = await client.put(
            f"{ADMIN_PATH}/{target_id}",
            json={"email": f"existing-{unique}@example.com"},
        )
        assert response.status_code == 400
        assert "already exists" in response.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(
                delete(User).where(
                    User.email.in_(
                        [
                            f"existing-{unique}@example.com",
                            f"target-{other}@example.com",
                        ]
                    )
                )
            )
            await session.commit()


@pytest.mark.asyncio
async def test_admins_cannot_change_their_own_admin_rights(
    client, make_user, session_maker
):
    admin = await make_user(is_admin=True)
    path = f"{ADMIN_PATH}/{admin.id}"
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=admin.id,
        is_admin=True,
    )

    try:
        refused = await client.put(
            path, json={"name": f"{admin.name}-x", "is_admin": False}
        )
        assert refused.status_code == 400
        assert refused.json()["detail"] == "Cannot change your own admin rights"
        async with session_maker() as session:
            stored = await session.get(User, admin.id)
            assert (stored.name, stored.is_admin) == (admin.name, True)

        # The form sends every field, also those that stay the same
        renamed = await client.put(
            path, json={"name": f"{admin.name}-x", "is_admin": True}
        )
        assert renamed.status_code == 200
        assert renamed.json()["name"] == f"{admin.name}-x"
        assert renamed.json()["is_admin"] is True
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_delete_user_cannot_delete_self(client):
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=5,
        is_admin=True,
    )

    try:
        response = await client.delete(f"{ADMIN_PATH}/5")
        assert response.status_code == 400
        assert response.json()["detail"] == "Cannot suspend yourself"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_delete_user_not_found(client):
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=1,
        is_admin=True,
    )

    try:
        response = await client.delete(f"{ADMIN_PATH}/999999")
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_get_users_direct_returns_users(session_maker):
    async with session_maker() as session:
        user = User(
            name="direct-list",
            email="direct-list@example.com",
            is_admin=False,
            is_local=True,
        )
        session.add(user)
        await session.commit()

        users = await get_users(
            page=1,
            page_size=10,
            search="direct-list",
            is_admin=None,
            sort="name",
            current_user=UserRoles(user_id=2, is_admin=True),
            db=session,
        )
        assert any(item.id == user.id for item in users.items)

        await session.delete(user)
        await session.commit()


@pytest.mark.asyncio
async def test_create_user_direct_duplicate_email(session_maker):
    async with session_maker() as session:
        existing = User(
            name="dup-email-existing",
            email="dup-email@example.com",
            is_admin=False,
            is_local=True,
        )
        session.add(existing)
        await session.commit()

        with pytest.raises(HTTPException) as exc:
            await create_user(
                user_data=UserCreate(
                    name="dup-email-new",
                    email="dup-email@example.com",
                    password="irrelevant",
                    is_admin=False,
                ),
                current_user=UserRoles(user_id=1, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 400

        await session.delete(existing)
        await session.commit()


@pytest.mark.asyncio
async def test_create_user_direct_duplicate_name(session_maker):
    async with session_maker() as session:
        existing = User(
            name="dup-name",
            email="dup-name-existing@example.com",
            is_admin=False,
            is_local=True,
        )
        session.add(existing)
        await session.commit()

        with pytest.raises(HTTPException) as exc:
            await create_user(
                user_data=UserCreate(
                    name="dup-name",
                    email="dup-name-new@example.com",
                    password="irrelevant",
                    is_admin=False,
                ),
                current_user=UserRoles(user_id=1, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 400

        await session.delete(existing)
        await session.commit()


@pytest.mark.asyncio
async def test_create_user_direct_success(monkeypatch, session_maker):
    async with session_maker() as session:
        monkeypatch.setattr(
            "app.api.services.users.get_password_hash",
            lambda password: f"hashed-{password}",
        )
        created = await create_user(
            user_data=UserCreate(
                name="direct-create",
                email="direct-create@example.com",
                password="SecretPass1!",
                is_admin=True,
            ),
            current_user=UserRoles(user_id=1, is_admin=True),
            db=session,
        )
        assert created.password_hash == "hashed-SecretPass1!"
        assert created.is_admin is True

        await session.delete(created)
        await session.commit()


@pytest.mark.asyncio
async def test_update_user_direct_not_found(session_maker):
    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await update_user(
                user_id=99999,
                user_data=UserUpdate(name="missing"),
                current_user=UserRoles(user_id=1, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_update_user_direct_duplicate_name(session_maker):
    async with session_maker() as session:
        existing = User(
            name="existing-name",
            email="existing-name@example.com",
            is_admin=False,
            is_local=True,
        )
        target = User(
            name="target-name",
            email="target-name@example.com",
            is_admin=False,
            is_local=True,
        )
        session.add_all([existing, target])
        await session.commit()
        await session.refresh(target)

        with pytest.raises(HTTPException) as exc:
            await update_user(
                user_id=target.id,
                user_data=UserUpdate(name="existing-name"),
                current_user=UserRoles(user_id=1, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 400

        await session.delete(existing)
        await session.delete(target)
        await session.commit()


@pytest.mark.asyncio
async def test_update_user_direct_duplicate_email(session_maker):
    async with session_maker() as session:
        existing = User(
            name="existing-email",
            email="existing-email@example.com",
            is_admin=False,
            is_local=True,
        )
        target = User(
            name="target-email",
            email="target-email@example.com",
            is_admin=False,
            is_local=True,
        )
        session.add_all([existing, target])
        await session.commit()
        await session.refresh(target)

        with pytest.raises(HTTPException) as exc:
            await update_user(
                user_id=target.id,
                user_data=UserUpdate(email="existing-email@example.com"),
                current_user=UserRoles(user_id=1, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 400

        await session.delete(existing)
        await session.delete(target)
        await session.commit()


@pytest.mark.asyncio
async def test_update_user_direct_updates_fields(monkeypatch, session_maker):
    async with session_maker() as session:
        user = User(
            name="update-direct",
            email="update-direct@example.com",
            is_admin=False,
            is_local=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

        monkeypatch.setattr(
            "app.api.services.users.get_password_hash",
            lambda password: f"hashed-{password}",
        )

        updated = await update_user(
            user_id=user.id,
            user_data=UserUpdate(
                name="update-direct-new",
                email="update-direct-new@example.com",
                password="NewPass!",
                is_admin=True,
            ),
            current_user=UserRoles(user_id=1, is_admin=True),
            db=session,
        )
        assert updated.name == "update-direct-new"
        assert updated.email == "update-direct-new@example.com"
        assert updated.password_hash == "hashed-NewPass!"
        assert updated.is_admin is True

        await session.delete(updated)
        await session.commit()


@pytest.mark.asyncio
async def test_non_admin_cannot_change_users(client, session_maker):
    suffix = uuid.uuid4().hex[:8]
    async with session_maker() as session:
        user = User(
            name=f"requires-admin-{suffix}",
            email=f"requires-admin-{suffix}@example.com",
            is_admin=False,
            is_local=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=user.id + 1, is_admin=False
    )
    try:
        responses = [
            await client.put(f"{ADMIN_PATH}/{user.id}", json={"name": "nope"}),
            await client.delete(f"{ADMIN_PATH}/{user.id}"),
            await client.post(f"{ADMIN_PATH}/{user.id}/restore"),
        ]
        assert [r.status_code for r in responses] == [403, 403, 403]

        async with session_maker() as session:
            stored = await session.get(User, user.id)
            assert stored.name == user.name
            assert stored.deleted_at is None
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()


@pytest.mark.asyncio
async def test_delete_user_direct_self_forbidden(session_maker):
    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await delete_user(
                user_id=5,
                current_user=UserRoles(user_id=5, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_delete_user_direct_not_found(session_maker):
    async with session_maker() as session:
        with pytest.raises(HTTPException) as exc:
            await delete_user(
                user_id=12345,
                current_user=UserRoles(user_id=1, is_admin=True),
                db=session,
            )
        assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_delete_user_direct_success(session_maker):
    async with session_maker() as session:
        unique = uuid.uuid4().hex[:8]
        user = User(
            name=f"delete-direct-{unique}",
            email=f"delete-direct-{unique}@example.com",
            is_admin=False,
            is_local=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

        response = await delete_user(
            user_id=user.id,
            current_user=UserRoles(user_id=1, is_admin=True),
            db=session,
        )
        assert response["detail"] == "User suspended successfully"

        remaining = await session.get(User, user.id)
        assert remaining is not None
        assert remaining.deleted_at is not None


@pytest_asyncio.fixture
async def paged_users(session_maker):
    """Five users sharing a unique prefix; two of them admins."""
    prefix = f"page-{uuid.uuid4().hex[:6]}"
    users = [
        User(
            name=f"{prefix}-{i}",
            email=f"{prefix}-{i}@example.com",
            is_admin=i in (1, 3),
            is_local=True,
        )
        for i in range(5)
    ]
    async with session_maker() as session:
        session.add_all(users)
        await session.commit()
    yield prefix
    async with session_maker() as session:
        await session.execute(delete(User).where(User.name.like(f"{prefix}-%")))
        await session.commit()


async def _list(client, **params):
    app.dependency_overrides[get_current_user] = lambda: UserRoles(user_id=1, is_admin=True)
    try:
        return await client.get(ADMIN_PATH, params=params)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_list_users_paginates_with_total(client, paged_users):
    first = (await _list(client, search=paged_users, page_size=2, sort="name")).json()
    second = (await _list(client, search=paged_users, page=2, page_size=2, sort="name")).json()
    last = (await _list(client, search=paged_users, page=3, page_size=2, sort="name")).json()

    assert first["total"] == second["total"] == last["total"] == 5
    names = [u["name"] for page in (first, second, last) for u in page["items"]]
    assert names == [f"{paged_users}-{i}" for i in range(5)]


@pytest.mark.asyncio
async def test_list_users_search_is_case_insensitive_and_escapes_wildcards(
    client, paged_users
):
    by_email = (await _list(client, search=f"{paged_users.upper()}-2@")).json()
    assert [u["name"] for u in by_email["items"]] == [f"{paged_users}-2"]

    # "%" is a literal character, not a wildcard
    assert (await _list(client, search=f"{paged_users}%")).json()["total"] == 0


@pytest.mark.asyncio
async def test_list_users_filters_and_sorts(client, paged_users):
    admins = (await _list(client, search=paged_users, is_admin=True, sort="name")).json()
    assert [u["name"] for u in admins["items"]] == [f"{paged_users}-1", f"{paged_users}-3"]

    descending = (await _list(client, search=paged_users, sort="-name")).json()
    assert descending["items"][0]["name"] == f"{paged_users}-4"

    admins_first = (await _list(client, search=paged_users, sort="-is_admin,name")).json()
    assert [u["is_admin"] for u in admins_first["items"]] == [True, True, False, False, False]


@pytest.mark.asyncio
async def test_list_users_rejects_bad_parameters(client):
    assert (await _list(client, sort="password_hash")).status_code == 400
    assert (await _list(client, page_size=101)).status_code == 422
    assert (await _list(client, page=0)).status_code == 422


@pytest.mark.asyncio
async def test_suspend_and_restore_user(client, paged_users, session_maker):
    target_name = f"{paged_users}-1"  # an admin in the fixture
    async with session_maker() as session:
        target = (
            await session.execute(select(User).where(User.name == target_name))
        ).scalar_one()
        target_id = target.id

    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=-1, is_admin=True
    )
    try:
        suspend = await client.delete(f"{ADMIN_PATH}/{target_id}")
        assert suspend.status_code == 200

        active = (await client.get(ADMIN_PATH, params={"search": paged_users})).json()
        assert target_name not in [u["name"] for u in active["items"]]

        suspended = (
            await client.get(
                ADMIN_PATH, params={"search": paged_users, "status": "suspended"}
            )
        ).json()
        assert [u["name"] for u in suspended["items"]] == [target_name]
        assert suspended["items"][0]["suspended_at"] is not None
        assert suspended["items"][0]["is_admin"] is False

        everyone = (
            await client.get(ADMIN_PATH, params={"search": paged_users, "status": "all"})
        ).json()
        assert everyone["total"] == 5

        # Left over because Redis failed right after the suspension
        old_login = await create_session(target_id)
        restore = await client.post(f"{ADMIN_PATH}/{target_id}/restore")
        assert restore.status_code == 200
        assert (await rotate_refresh_token(old_login.token)).status == "invalid"
        assert restore.json()["suspended_at"] is None
        assert restore.json()["is_admin"] is False

        again = await client.post(f"{ADMIN_PATH}/{target_id}/restore")
        assert again.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_restore_user_requires_admin(client):
    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=2, is_admin=False
    )
    try:
        response = await client.post(f"{ADMIN_PATH}/1/restore")
        assert response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_restore_drops_admin_rights_kept_from_before_suspensions(
    client, session_maker
):
    from datetime import UTC, datetime

    suffix = uuid.uuid4().hex[:8]
    async with session_maker() as session:
        # Deleted before "delete" meant "suspend", so is_admin was never cleared
        legacy = User(
            name=f"legacy-admin-{suffix}",
            email=f"legacy-admin-{suffix}@example.com",
            is_admin=True,
            is_local=True,
            deleted_at=datetime.now(UTC),
        )
        session.add(legacy)
        await session.commit()
        legacy_id = legacy.id

    app.dependency_overrides[get_current_user] = lambda: UserRoles(
        user_id=-1, is_admin=True
    )
    try:
        response = await client.post(f"{ADMIN_PATH}/{legacy_id}/restore")
        assert response.status_code == 200
        assert response.json()["is_admin"] is False
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        async with session_maker() as session:
            await session.execute(delete(User).where(User.id == legacy_id))
            await session.commit()


@pytest.mark.asyncio
async def test_list_users_filters_by_account_type(client, session_maker):
    prefix = f"kind-{uuid.uuid4().hex[:6]}"
    users = [
        User(
            name=f"{prefix}-local", email=f"{prefix}-local@example.com", is_local=True
        ),
        User(
            name=f"{prefix}-nycu",
            email=f"{prefix}-nycu@nycu.edu.tw",
            is_local=False,
            oauth_provider="nycu",
            oauth_sub=f"{prefix}-nycu",
        ),
        # Labelled as an NYCU account in the admin list as well
        User(
            name=f"{prefix}-legacy",
            email=f"{prefix}-legacy@nycu.edu.tw",
            is_local=False,
        ),
        User(
            name=f"{prefix}-google",
            email=f"{prefix}-google@nycu.edu.tw",
            is_local=False,
            oauth_provider="google",
            oauth_sub=f"{prefix}-google",
        ),
    ]
    async with session_maker() as session:
        session.add_all(users)
        await session.commit()
    try:

        async def names(account_type):
            response = await _list(
                client, search=prefix, account_type=account_type, sort="name"
            )
            assert response.status_code == 200
            return [u["name"] for u in response.json()["items"]]

        assert await names("local") == [f"{prefix}-local"]
        assert await names("nycu") == [f"{prefix}-legacy", f"{prefix}-nycu"]
        assert await names("google") == [f"{prefix}-google"]
        assert (await _list(client, account_type="other")).status_code == 422
    finally:
        async with session_maker() as session:
            await session.execute(delete(User).where(User.name.like(f"{prefix}-%")))
            await session.commit()


@pytest.mark.asyncio
async def test_password_hashing_runs_off_the_event_loop(monkeypatch, session_maker):
    import threading

    hashing_threads = []

    def recording_hash(password):
        hashing_threads.append(threading.current_thread())
        return f"hashed-{password}"

    monkeypatch.setattr("app.api.services.users.get_password_hash", recording_hash)
    suffix = uuid.uuid4().hex[:8]
    admin = UserRoles(user_id=1, is_admin=True)

    async with session_maker() as session:
        created = await create_user(
            user_data=UserCreate(
                name=f"thread-{suffix}",
                email=f"thread-{suffix}@example.com",
                password="SecretPass1!",
                is_admin=False,
            ),
            current_user=admin,
            db=session,
        )
        await update_user(
            user_id=created.id,
            user_data=UserUpdate(password="NewPass1!"),
            current_user=admin,
            db=session,
        )
        await session.delete(created)
        await session.commit()

    # bcrypt takes a few hundred ms; it must not block the event loop thread
    assert len(hashing_threads) == 2
    assert threading.main_thread() not in hashing_threads
