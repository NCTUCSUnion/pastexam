import asyncio
import json
import threading
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Update
from starlette.websockets import WebSocketDisconnect

from app.api.services.ai_exam import JobStatus
from app.main import app
from app.models.models import User, UserRoles
from app.utils.auth import get_current_token, get_current_user
from app.utils.crypto import ENCRYPTED_PREFIX, decrypt_secret
from app.utils.redis import get_redis


@pytest.fixture(autouse=True)
def _request_token():
    # Endpoints that hand out WebSocket tickets also read the access token
    app.dependency_overrides[get_current_token] = lambda: "test-access-token"
    yield
    app.dependency_overrides.pop(get_current_token, None)


class FakeRedis:
    def __init__(self):
        self.metadata: dict[bytes, bytes] = {}
        self.expirations: dict[bytes, int | None] = {}
        # Remaining TTL to report instead of the full expiry it was set with
        self.ttls: dict[bytes, int] = {}
        self.enqueue_calls: list[tuple[str, dict]] = []
        self.job_statuses: dict[str, JobStatus | None] = {}
        self.results: dict[str, dict] = {}
        self.streams: dict[str, list[tuple[str, dict[bytes, bytes]]]] = {}
        self.stream_events: dict[str, threading.Event] = {}
        self.stream_seq = 0

    async def scan_iter(self, match: str | None = None):
        prefix = None
        if match:
            prefix = match.rstrip("*")
        for key in list(self.metadata.keys()):
            key_str = key.decode("utf-8")
            if prefix and not key_str.startswith(prefix):
                continue
            yield key

    async def get(self, key: str | bytes):
        # Yield like a network round trip, so concurrent requests interleave
        await asyncio.sleep(0)
        key_bytes = key if isinstance(key, bytes) else key.encode("utf-8")
        return self.metadata.get(key_bytes)

    async def set(
        self, key: str | bytes, value, ex: int | None = None, nx: bool = False
    ):
        await asyncio.sleep(0)
        key_bytes = key if isinstance(key, bytes) else key.encode("utf-8")
        if nx and key_bytes in self.metadata:
            return None
        if isinstance(value, str):
            value_bytes = value.encode("utf-8")
        elif isinstance(value, bytes):
            value_bytes = value
        else:
            value_bytes = json.dumps(value).encode("utf-8")
        self.metadata[key_bytes] = value_bytes
        self.expirations[key_bytes] = ex
        return True

    async def ttl(self, key: str | bytes):
        key_bytes = key if isinstance(key, bytes) else key.encode("utf-8")
        if key_bytes not in self.metadata:
            return -2
        if key_bytes in self.ttls:
            return self.ttls[key_bytes]
        ex = self.expirations.get(key_bytes)
        return -1 if ex is None else ex

    async def eval(self, _script: str, _numkeys: int, key: str, expected: str):
        # The only script in use: delete the key if it still holds `expected`
        key_bytes = key.encode("utf-8")
        if self.metadata.get(key_bytes) == expected.encode("utf-8"):
            await self.delete(key_bytes)
            return 1
        return 0

    async def enqueue_job(self, name: str, task_data: dict, _job_id: str | None = None):
        await asyncio.sleep(0)
        job_id = _job_id or f"job-{len(self.enqueue_calls) + 1}"
        self.enqueue_calls.append((name, task_data))
        self.job_statuses[job_id] = JobStatus.queued
        return SimpleNamespace(job_id=job_id)

    async def delete(self, key: str | bytes):
        key_bytes = key if isinstance(key, bytes) else key.encode("utf-8")
        self.metadata.pop(key_bytes, None)
        self.expirations.pop(key_bytes, None)
        self.ttls.pop(key_bytes, None)
        return 1

    async def xadd(
        self,
        name: str,
        fields: dict,
        maxlen: int | None = None,
        approximate: bool = True,
    ):
        self.stream_seq += 1
        entry_id = f"{self.stream_seq}-0"
        encoded: dict[bytes, bytes] = {}
        for k, v in fields.items():
            key_b = k if isinstance(k, bytes) else str(k).encode("utf-8")
            val_b = v if isinstance(v, bytes) else str(v).encode("utf-8")
            encoded[key_b] = val_b

        stream = self.streams.setdefault(name, [])
        stream.append((entry_id, encoded))
        if maxlen and len(stream) > maxlen:
            self.streams[name] = stream[-maxlen:]

        event = self.stream_events.setdefault(name, threading.Event())
        event.set()
        return entry_id

    async def xread(
        self, streams: dict, count: int | None = None, block: int | None = None
    ):
        (name, last_id) = next(iter(streams.items()))

        def parse_id(val: str) -> int:
            try:
                return int(str(val).split("-", 1)[0])
            except ValueError:
                return 0

        last_num = parse_id(last_id)

        def get_entries():
            out = []
            for entry_id, fields in self.streams.get(name, []):
                if parse_id(entry_id) > last_num:
                    out.append((entry_id, fields))
            return out

        entries = get_entries()
        if not entries and block:
            event = self.stream_events.setdefault(name, threading.Event())
            event.clear()
            await asyncio.to_thread(event.wait, block / 1000.0)
            entries = get_entries()

        if count:
            entries = entries[:count]

        if not entries:
            return []
        return [(name, entries)]

    async def expire(self, _key: str, _seconds: int):
        return True


class FakeJob:
    def __init__(self, job_id: str, redis: FakeRedis):
        self.job_id = job_id
        self.redis = redis

    async def status(self):
        return self.redis.job_statuses.get(self.job_id)

    async def result(self):
        return self.redis.results.get(self.job_id)

    async def result_info(self):
        if self.job_id not in self.redis.results:
            return None
        value = self.redis.results[self.job_id]
        # ARQ stores the raised exception as the result of a failed job
        if isinstance(value, BaseException):
            return SimpleNamespace(success=False, result=value)
        return SimpleNamespace(success=True, result=value)


@pytest.fixture
def fake_redis(monkeypatch) -> FakeRedis:
    redis = FakeRedis()

    async def get_pool():
        return redis

    monkeypatch.setattr("app.worker.get_redis_pool", get_pool)
    monkeypatch.setattr("app.api.services.ai_exam.Job", FakeJob)
    monkeypatch.setattr("arq.jobs.Job", FakeJob)
    return redis


@pytest.mark.asyncio
async def test_submit_generate_task_requires_archive_ids(
    client: AsyncClient,
    make_user,
):
    user = await make_user()

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user

    try:
        response = await client.post(
            "/ai-exam/generate",
            json={"archive_ids": [], "prompt": "ignored"},
        )
        assert response.status_code == 400
        assert response.json()["detail"] == "At least 1 archive is required"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        # The modal allows at most 3 archives
        {"archive_ids": [1, 2, 3, 4]},
        {"archive_ids": [1, 1]},
        {"archive_ids": [1], "prompt": "x" * 10_001},
        # Gemini accepts temperatures from 0 to 2
        {"archive_ids": [1], "temperature": -0.1},
        {"archive_ids": [1], "temperature": 2.1},
    ],
)
async def test_submit_generate_task_rejects_out_of_range_requests(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
    payload,
):
    user = await make_user()

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        response = await client.post("/ai-exam/generate", json=payload)
        assert response.status_code == 422
        assert fake_redis.enqueue_calls == []
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_submit_generate_task_enqueues_job(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
):
    user = await make_user()

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user

    try:
        payload = {
            "archive_ids": [1, 2],
            "prompt": "Generate exam.",
            "temperature": 0.5,
        }
        response = await client.post("/ai-exam/generate", json=payload)
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "pending"
        task_id = body["task_id"]
        assert fake_redis.job_statuses == {task_id: JobStatus.queued}
        # The status socket opens without asking for a ticket first
        ticket = json.loads(await get_redis().get(f"ws_ticket:{body['ws_ticket']}"))
        assert ticket["purpose"] == f"task:{task_id}"
        assert ticket["uid"] == user.id

        assert fake_redis.enqueue_calls == [
            ("generate_ai_exam_task", {**payload, "user_id": user.id})
        ]

        metadata_key = f"task_metadata:{task_id}".encode()
        assert metadata_key in fake_redis.metadata
        metadata = json.loads(fake_redis.metadata[metadata_key].decode("utf-8"))
        assert metadata["user_id"] == user.id
        assert metadata["archive_ids"] == [1, 2]
        assert metadata["status"] == "pending"
        assert fake_redis.expirations[metadata_key] == 86400

        active_key = f"ai_task_active:{user.id}".encode()
        assert fake_redis.metadata[active_key] == task_id.encode()
        assert fake_redis.expirations[active_key] == 3600
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_submit_generate_task_conflict_when_active_job(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
):
    user = await make_user()
    await fake_redis.set(f"ai_task_active:{user.id}", "job-existing")
    fake_redis.job_statuses["job-existing"] = JobStatus.in_progress

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        response = await client.post(
            "/ai-exam/generate",
            json={"archive_ids": [1], "prompt": "Test"},
        )
        assert response.status_code == 409
        assert "active task" in response.json()["detail"]
        assert response.headers["X-Active-Task-Id"] == "job-existing"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_submit_generate_task_allows_resubmit_after_previous_finished(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
):
    user = await make_user()
    await fake_redis.set(f"ai_task_active:{user.id}", "job-old")
    fake_redis.job_statuses["job-old"] = JobStatus.complete
    # Another user's running task does not block this user
    await fake_redis.set(f"ai_task_active:{user.id + 1}", "job-other")
    fake_redis.job_statuses["job-other"] = JobStatus.in_progress

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user

    try:
        response = await client.post(
            "/ai-exam/generate",
            json={"archive_ids": [1], "prompt": "Test"},
        )
        assert response.status_code == 200
        task_id = response.json()["task_id"]
        assert task_id != "job-old"
        assert fake_redis.metadata[f"ai_task_active:{user.id}".encode()] == (
            task_id.encode()
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_submit_generate_task_allows_only_one_of_concurrent_requests(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
):
    user = await make_user()

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        responses = await asyncio.gather(
            *(
                client.post("/ai-exam/generate", json={"archive_ids": [1]})
                for _ in range(2)
            )
        )
        assert sorted(r.status_code for r in responses) == [200, 409]
        assert len(fake_redis.enqueue_calls) == 1
        accepted = next(r for r in responses if r.status_code == 200)
        rejected = next(r for r in responses if r.status_code == 409)
        # The rejected request is pointed at the task that won
        assert rejected.headers["X-Active-Task-Id"] == accepted.json()["task_id"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_submit_generate_task_replaces_a_slot_whose_task_vanished(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
):
    user = await make_user()
    active_key = f"ai_task_active:{user.id}"
    await fake_redis.set(active_key, "job-gone", ex=3600)
    # Claimed long ago and never found in ARQ (e.g. its result expired)
    fake_redis.ttls[active_key.encode()] = 60

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        response = await client.post("/ai-exam/generate", json={"archive_ids": [1]})
        assert response.status_code == 200
        assert fake_redis.metadata[active_key.encode()] == (
            response.json()["task_id"].encode()
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_submit_generate_task_frees_the_slot_when_enqueue_fails(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
    monkeypatch,
):
    user = await make_user()

    async def failing_enqueue(*_args, **_kwargs):
        raise RuntimeError("redis down: secret-host:6379")

    monkeypatch.setattr(fake_redis, "enqueue_job", failing_enqueue)

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        response = await client.post("/ai-exam/generate", json={"archive_ids": [1]})
        assert response.status_code == 500
        # Internal error text is logged, not sent to the client
        assert "secret-host" not in response.json()["detail"]
        assert f"ai_task_active:{user.id}".encode() not in fake_redis.metadata
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_get_task_status_returns_result(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
    monkeypatch,
):
    user = await make_user()

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    task_id = "task-123"
    created_at = datetime.now(UTC).isoformat()

    await fake_redis.set(
        f"task_metadata:{task_id}",
        json.dumps(
            {
                "user_id": user.id,
                "archive_ids": [1],
                "created_at": created_at,
            }
        ),
        ex=86400,
    )
    fake_redis.job_statuses[task_id] = JobStatus.complete
    fake_redis.results[task_id] = {"success": True, "generated_content": "Example"}

    try:
        monkeypatch.setattr(
            "app.api.services.ai_exam.get_ws_ticket_payload", fake_ws_payload
        )
        with (
            TestClient(app) as ws_client,
            ws_client.websocket_connect(f"/ai-exam/ws/task/{task_id}") as ws,
        ):
            body = ws.receive_json()
        assert body["task_id"] == task_id
        assert body["status"] == "complete"
        assert body["created_at"] == created_at
        assert body["result"] == {
            "success": True,
            "generated_content": "Example",
        }
        assert body["completed_at"] is not None
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_get_task_status_reports_not_found_when_job_missing(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
    monkeypatch,
):
    user = await make_user()
    task_id = "job-missing"

    await fake_redis.set(
        f"task_metadata:{task_id}",
        json.dumps(
            {
                "user_id": user.id,
                "created_at": datetime.now(UTC).isoformat(),
            }
        ),
    )
    fake_redis.job_statuses[task_id] = None

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    try:
        monkeypatch.setattr(
            "app.api.services.ai_exam.get_ws_ticket_payload", fake_ws_payload
        )
        with (
            TestClient(app) as ws_client,
            ws_client.websocket_connect(f"/ai-exam/ws/task/{task_id}") as ws,
        ):
            body = ws.receive_json()
        assert body["status"] == "not_found"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_task_status_stream_emits_in_progress_transition(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
    monkeypatch,
):
    user = await make_user()

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    monkeypatch.setattr(
        "app.api.services.ai_exam.get_ws_ticket_payload", fake_ws_payload
    )

    task_id = "job-transition"
    created_at = datetime.now(UTC).isoformat()
    await fake_redis.set(
        f"task_metadata:{task_id}",
        json.dumps({"user_id": user.id, "created_at": created_at}),
    )

    fake_redis.job_statuses[task_id] = JobStatus.queued

    with (
        TestClient(app) as ws_client,
        ws_client.websocket_connect(f"/ai-exam/ws/task/{task_id}") as ws,
    ):
        first = ws.receive_json()
        assert first["status"] == "pending"

        await fake_redis.xadd(
            f"ai_exam:task_events:{task_id}",
            {"status": "in_progress"},
        )
        second = ws.receive_json()
        assert second["status"] == "in_progress"

        fake_redis.job_statuses[task_id] = JobStatus.complete
        fake_redis.results[task_id] = {
            "success": True,
            "generated_content": "Example",
        }
        await fake_redis.xadd(
            f"ai_exam:task_events:{task_id}",
            {
                "status": "complete",
            },
        )
        final = ws.receive_json()
        assert final["status"] == "complete"
        assert final["result"]["generated_content"] == "Example"


@pytest.mark.asyncio
async def test_get_task_status_handles_result_error(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
    monkeypatch,
):
    user = await make_user()
    task_id = "job-error"
    created_at = datetime.now(UTC).isoformat()

    await fake_redis.set(
        f"task_metadata:{task_id}",
        json.dumps({"user_id": user.id, "created_at": created_at}),
    )
    fake_redis.job_statuses[task_id] = JobStatus.complete
    fake_redis.results[task_id] = None

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    try:
        monkeypatch.setattr(
            "app.api.services.ai_exam.get_ws_ticket_payload", fake_ws_payload
        )
        with (
            TestClient(app) as ws_client,
            ws_client.websocket_connect(f"/ai-exam/ws/task/{task_id}") as ws,
        ):
            body = ws.receive_json()
        assert body["status"] == "complete"
        assert body["result"] is None
        assert body["completed_at"] is not None
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_update_api_key_persists_value(
    client: AsyncClient,
    make_user,
    session_maker,
    monkeypatch,
):
    user = await make_user(gemini_api_key=None)

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user

    class FakeModels:
        def __init__(self):
            self.calls = []

        def list(self, **kwargs):
            self.calls.append(kwargs)
            return iter([SimpleNamespace(name="models/gemini")])

    class FakeClient:
        instances: ClassVar[list] = []

        def __init__(self, api_key):
            self.api_key = api_key
            self.models = FakeModels()
            FakeClient.instances.append(self)

    monkeypatch.setattr("google.genai.Client", FakeClient)

    try:
        new_key = "abc12345XYZ"
        response = await client.put(
            "/ai-exam/api-key",
            json={"gemini_api_key": new_key},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["has_api_key"] is True
        assert body["api_key_masked"] == f"****{new_key[-4:]}"
        assert FakeClient.instances and FakeClient.instances[0].api_key == new_key
        assert FakeClient.instances[0].models.calls

        async with session_maker() as session:
            refreshed = await session.get(User, user.id)
            # Stored encrypted, never as the plain key
            assert refreshed.gemini_api_key.startswith(ENCRYPTED_PREFIX)
            assert new_key not in refreshed.gemini_api_key
            assert decrypt_secret(refreshed.gemini_api_key) == new_key
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_delete_task_success(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
):
    user = await make_user()
    task_id = "job-42"

    await fake_redis.set(
        f"task_metadata:{task_id}",
        json.dumps({"user_id": user.id}),
    )
    await fake_redis.set(f"ai_task_active:{user.id}", task_id)
    fake_redis.results[f"arq:result:{task_id}"] = {"some": "data"}

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user

    try:
        response = await client.delete(f"/ai-exam/task/{task_id}")
        assert response.status_code == 200
        assert response.json()["success"] is True
        assert f"task_metadata:{task_id}".encode() not in fake_redis.metadata
        assert f"ai_task_active:{user.id}".encode() not in fake_redis.metadata
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "job_status", [JobStatus.queued, JobStatus.deferred, JobStatus.in_progress]
)
async def test_delete_task_refuses_a_running_task(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
    job_status,
):
    user = await make_user()
    task_id = "job-running"
    await fake_redis.set(f"task_metadata:{task_id}", json.dumps({"user_id": user.id}))
    await fake_redis.set(f"ai_task_active:{user.id}", task_id)
    fake_redis.job_statuses[task_id] = job_status

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        response = await client.delete(f"/ai-exam/task/{task_id}")
        assert response.status_code == 409
        # The slot still blocks a second task while this one runs
        assert fake_redis.metadata[f"ai_task_active:{user.id}".encode()] == (
            task_id.encode()
        )
        assert f"task_metadata:{task_id}".encode() in fake_redis.metadata
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_delete_task_forbidden(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
):
    user = await make_user()
    await fake_redis.set(
        "task_metadata:job-owner",
        json.dumps({"user_id": user.id + 1}),
    )

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        response = await client.delete("/ai-exam/task/job-owner")
        assert response.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_delete_task_not_found(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
):
    user = await make_user()

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        response = await client.delete("/ai-exam/task/unknown")
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_get_task_status_not_found(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
    monkeypatch,
):
    user = await make_user()

    try:

        async def fake_ws_payload(websocket, purpose):
            return {"uid": user.id, "exp": 4102444800, "token": "tok"}

        monkeypatch.setattr(
            "app.api.services.ai_exam.get_ws_ticket_payload", fake_ws_payload
        )
        with (
            TestClient(app) as ws_client,
            ws_client.websocket_connect("/ai-exam/ws/task/missing") as ws,
        ):
            body = ws.receive_json()
        # Expired tasks are reported instead of a bare close the UI cannot explain
        assert body["status"] == "not_found"
        assert body["error"] == "expired"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_get_task_status_forbidden(
    client: AsyncClient,
    make_user,
    fake_redis: FakeRedis,
    monkeypatch,
):
    user = await make_user()
    await fake_redis.set(
        "task_metadata:job-secret",
        json.dumps({"user_id": user.id + 99}),
    )

    try:

        async def fake_ws_payload(websocket, purpose):
            return {"uid": user.id, "exp": 4102444800, "token": "tok"}

        monkeypatch.setattr(
            "app.api.services.ai_exam.get_ws_ticket_payload", fake_ws_payload
        )
        with (
            TestClient(app) as ws_client,
            pytest.raises(WebSocketDisconnect) as exc,
            ws_client.websocket_connect("/ai-exam/ws/task/job-secret") as ws,
        ):
            ws.receive_json()
        assert exc.value.code == 1008
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_get_task_status_handles_exception(
    monkeypatch,
    client,
    make_user,
):
    user = await make_user()

    async def raise_error():
        raise RuntimeError("boom")

    try:

        async def fake_ws_payload(websocket, purpose):
            return {"uid": user.id, "exp": 4102444800, "token": "tok"}

        monkeypatch.setattr(
            "app.api.services.ai_exam.get_ws_ticket_payload", fake_ws_payload
        )
        monkeypatch.setattr("app.worker.get_redis_pool", raise_error)
        with (
            TestClient(app) as ws_client,
            pytest.raises(WebSocketDisconnect) as exc,
            ws_client.websocket_connect("/ai-exam/ws/task/any") as ws,
        ):
            ws.receive_json()
        assert exc.value.code == 1011
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_delete_task_handles_exception(
    monkeypatch,
    client,
    make_user,
):
    user = await make_user()

    async def raise_error():
        raise RuntimeError("boom")

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    monkeypatch.setattr("app.worker.get_redis_pool", raise_error)

    try:
        response = await client.delete("/ai-exam/task/any")
        assert response.status_code == 500
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_get_api_key_status_with_key(
    client: AsyncClient,
    make_user,
):
    user = await make_user(gemini_api_key="secret-1234")

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        response = await client.get("/ai-exam/api-key")
        assert response.status_code == 200
        body = response.json()
        assert body["has_api_key"] is True
        assert body["api_key_masked"] == "****1234"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_get_api_key_status_user_missing(
    client: AsyncClient,
    make_user,
    session_maker,
):
    user = await make_user()

    async with session_maker() as session:
        db_user = await session.get(User, user.id)
        await session.delete(db_user)
        await session.commit()

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        response = await client.get("/ai-exam/api-key")
        assert response.status_code == 200
        body = response.json()
        assert body == {"has_api_key": False, "api_key_masked": None}
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_update_api_key_invalid_key(
    client: AsyncClient,
    make_user,
    monkeypatch,
):
    user = await make_user()

    class ErrorClient:
        def __init__(self, api_key):
            self.api_key = api_key
            self.models = self

        def list(self, **kwargs):
            raise ValueError("API key invalid")

    monkeypatch.setattr("google.genai.Client", ErrorClient)

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    try:
        response = await client.put(
            "/ai-exam/api-key",
            json={"gemini_api_key": "bad-key"},
        )
        assert response.status_code == 400
        # Google's error text is logged, not passed on
        assert response.json()["detail"] == "Invalid API Key"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_update_api_key_handles_other_errors(
    client: AsyncClient,
    make_user,
    monkeypatch,
):
    user = await make_user()

    class NoopClient:
        def __init__(self, api_key):
            self.api_key = api_key
            self.models = self

        def list(self, **kwargs):
            return iter([])

    async def fake_get_current_user():
        return UserRoles(user_id=user.id, is_admin=False)

    original_execute = AsyncSession.execute

    async def failing_execute(self, statement, *args, **kwargs):
        if isinstance(statement, Update):
            raise RuntimeError("db down")  # noqa: TRY004 - simulate a database failure
        return await original_execute(self, statement, *args, **kwargs)

    app.dependency_overrides[get_current_user] = fake_get_current_user
    monkeypatch.setattr("google.genai.Client", NoopClient)
    monkeypatch.setattr(
        AsyncSession,
        "execute",
        failing_execute,
        raising=False,
    )

    try:
        response = await client.put(
            "/ai-exam/api-key",
            json={"gemini_api_key": "123"},
        )
        assert response.status_code == 500
        assert "db down" not in response.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_task_status_reports_why_a_finished_job_failed(
    client: AsyncClient, make_user, fake_redis: FakeRedis, monkeypatch
):
    from google.genai import errors as genai_errors

    user = await make_user()
    task_id = "job-quota"
    await fake_redis.set(
        f"task_metadata:{task_id}",
        json.dumps({"user_id": user.id, "created_at": datetime.now(UTC).isoformat()}),
    )
    fake_redis.job_statuses[task_id] = JobStatus.complete
    fake_redis.results[task_id] = genai_errors.ClientError(
        429, {"error": {"message": "Resource exhausted"}}
    )

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    monkeypatch.setattr(
        "app.api.services.ai_exam.get_ws_ticket_payload", fake_ws_payload
    )
    with (
        TestClient(app) as ws_client,
        ws_client.websocket_connect(f"/ai-exam/ws/task/{task_id}") as ws,
    ):
        body = ws.receive_json()
    assert body["status"] == "failed"
    assert body["error"] == "quota_exceeded"


@pytest.mark.asyncio
async def test_task_status_passes_on_the_failed_event_error(
    client: AsyncClient, make_user, fake_redis: FakeRedis, monkeypatch
):
    user = await make_user()
    task_id = "job-stream-failed"
    await fake_redis.set(
        f"task_metadata:{task_id}",
        json.dumps({"user_id": user.id, "created_at": datetime.now(UTC).isoformat()}),
    )
    fake_redis.job_statuses[task_id] = JobStatus.in_progress
    await fake_redis.xadd(
        f"ai_exam:task_events:{task_id}",
        {"status": "failed", "error": "api_key_invalid"},
    )

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    monkeypatch.setattr(
        "app.api.services.ai_exam.get_ws_ticket_payload", fake_ws_payload
    )
    with (
        TestClient(app) as ws_client,
        ws_client.websocket_connect(f"/ai-exam/ws/task/{task_id}") as ws,
    ):
        first = ws.receive_json()
        final = ws.receive_json() if first["status"] != "failed" else first
    assert final["status"] == "failed"
    assert final["error"] == "api_key_invalid"


async def _run_task_socket(task_id: str, receive_messages: list[dict]):
    """Drive the task-status WebSocket at the ASGI level; returns what was sent."""
    sent: list[dict] = []
    incoming: asyncio.Queue = asyncio.Queue()
    for message in receive_messages:
        incoming.put_nowait(message)

    async def receive():
        return await incoming.get()

    async def send(message):
        sent.append(message)
        if message["type"] == "websocket.send":
            # The client leaves as soon as it has the first status
            incoming.put_nowait({"type": "websocket.disconnect", "code": 1001})

    scope = {
        "type": "websocket",
        "asgi": {"version": "3.0"},
        "scheme": "ws",
        "path": f"/ai-exam/ws/task/{task_id}",
        "raw_path": f"/ai-exam/ws/task/{task_id}".encode(),
        "query_string": b"",
        "headers": [],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
        "subprotocols": [],
        "state": {},
    }
    await asyncio.wait_for(app(scope, receive, send), timeout=3)
    return sent


@pytest.mark.asyncio
async def test_task_status_stream_stops_when_the_client_leaves(
    make_user, fake_redis: FakeRedis, monkeypatch
):
    user = await make_user()
    task_id = "job-abandoned"
    await fake_redis.set(
        f"task_metadata:{task_id}",
        json.dumps({"user_id": user.id, "created_at": datetime.now(UTC).isoformat()}),
    )
    # Stays queued: without noticing the disconnect the stream would wait forever
    fake_redis.job_statuses[task_id] = JobStatus.queued

    async def fake_ws_payload(websocket, purpose):
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    monkeypatch.setattr(
        "app.api.services.ai_exam.get_ws_ticket_payload", fake_ws_payload
    )
    monkeypatch.setattr(
        "app.utils.auth_ws.is_token_blacklisted", AsyncMock(return_value=False)
    )
    sent = await _run_task_socket(task_id, [{"type": "websocket.connect"}])
    # Release the fake's blocked stream read
    fake_redis.stream_events[f"ai_exam:task_events:{task_id}"].set()

    types = [message["type"] for message in sent]
    assert types[:2] == ["websocket.accept", "websocket.send"]
    # Nothing is sent to (or closed on) a socket the client already closed
    assert "websocket.close" not in types


@pytest.mark.asyncio
async def test_task_ws_refuses_suspended_users(
    make_user, session_maker, fake_redis: FakeRedis, monkeypatch
):
    user = await make_user()
    await fake_redis.set(
        "task_metadata:job-own", json.dumps({"user_id": user.id})
    )
    async with session_maker() as session:
        stored = await session.get(User, user.id)
        stored.deleted_at = datetime.now(UTC)
        await session.commit()

    purposes = []

    async def fake_ws_payload(websocket, purpose):
        # A ticket issued just before the suspension, token still unexpired
        purposes.append(purpose)
        return {"uid": user.id, "exp": 4102444800, "token": "tok"}

    monkeypatch.setattr(
        "app.api.services.ai_exam.get_ws_ticket_payload", fake_ws_payload
    )
    with (
        TestClient(app) as ws_client,
        pytest.raises(WebSocketDisconnect) as exc,
        ws_client.websocket_connect("/ai-exam/ws/task/job-own") as ws,
    ):
        ws.receive_json()
    assert exc.value.code == 4401
    # The socket only accepts tickets issued for this task
    assert purposes == ["task:job-own"]
