import asyncio
from types import SimpleNamespace

import pytest
from arq.worker import JobExecutionFailed

from app import worker
from app.utils.crypto import encrypt_secret


class FakeSession:
    def __init__(self, results):
        self._results = results

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def execute(self, _query):
        if not self._results:
            raise AssertionError("No more results configured")
        return self._results.pop(0)


class FakeObject:
    def __init__(self, data: bytes):
        self._data = data
        self.closed = False
        self.released = False

    def read(self):
        return self._data

    def close(self):
        self.closed = True

    def release_conn(self):
        self.released = True


class FakeStorage:
    def __init__(self):
        self.requests: list[tuple[str, str]] = []

    def get_object(self, bucket_name, object_name):
        self.requests.append((bucket_name, object_name))
        return FakeObject(b"%PDF-1.4 fake data")


class FakeGenAIClient:
    def __init__(self, should_fail: bool = False):
        self.should_fail = should_fail
        self.uploads: list[bytes] = []
        self.deleted: list[str] = []
        self.last_contents = None

        client = self

        class Files:
            def upload(self, *, file, config):
                data = file.read()
                client.uploads.append(data)
                return SimpleNamespace(name=f"uploaded-{len(client.uploads)}")

            def delete(self, *, name):
                client.deleted.append(name)

        class Models:
            def generate_content(self, *, model, contents, config):
                client.last_model = model
                client.last_config = config
                client.last_contents = contents
                if client.should_fail:
                    raise RuntimeError("generation failed")
                return SimpleNamespace(text="Generated exam content")

        self.files = Files()
        self.models = Models()


def _user_result(user):
    return SimpleNamespace(scalar_one_or_none=lambda: user)


def _archives_result(items):
    return SimpleNamespace(all=lambda: items)


@pytest.mark.asyncio
async def test_generate_exam_content_success(monkeypatch):
    user = SimpleNamespace(gemini_api_key="API_KEY")
    archive = SimpleNamespace(
        id=1,
        name="Midterm",
        object_name="archives/1.pdf",
        professor="Prof X",
        academic_year=2024,
        archive_type="final",
        deleted_at=None,
    )
    course = SimpleNamespace(name="Algorithms", deleted_at=None)
    fake_session = FakeSession(
        [_user_result(user), _archives_result([(archive, course)])]
    )

    monkeypatch.setattr(
        worker,
        "AsyncSession",
        lambda *_args, **_kwargs: fake_session,
    )
    monkeypatch.setattr(
        worker,
        "load_default_prompt_template",
        lambda: "Prompt {professor} {course_name} "
        "{archives_count} {archives_details}",
    )

    fake_storage = FakeStorage()
    monkeypatch.setattr(worker, "get_storage_client", lambda: fake_storage)

    fake_client = FakeGenAIClient()
    monkeypatch.setattr(worker.genai, "Client", lambda api_key: fake_client)

    result = await worker.generate_exam_content(
        archive_ids=[1],
        user_id=7,
        prompt=None,
        temperature=0.5,
    )

    assert result["success"] is True
    # The disclaimer is a Markdown callout above the exam
    assert result["generated_content"].startswith("> ⚠️ **注意事項 / NOTICE**")
    assert len(result["archives_used"]) == 1
    assert fake_client.uploads
    assert fake_client.deleted == ["uploaded-1"]
    assert fake_storage.requests == [
        (worker.settings.RUSTFS_BUCKET_NAME, "archives/1.pdf")
    ]
    assert fake_client.last_model == worker.settings.GEMINI_MODEL
    assert fake_client.last_config == {"temperature": 0.5}

    # Without an explicit temperature the model's own default is used
    fake_client.uploads.clear()
    fake_client.deleted.clear()
    fake_session._results = [_user_result(user), _archives_result([(archive, course)])]
    await worker.generate_exam_content(archive_ids=[1], user_id=7)
    assert fake_client.last_config is None


@pytest.mark.asyncio
async def test_generate_exam_content_closes_the_session_before_slow_calls(
    monkeypatch,
):
    user = SimpleNamespace(gemini_api_key="API_KEY")
    archive = SimpleNamespace(
        id=1,
        name="Midterm",
        object_name="archives/1.pdf",
        professor="Prof X",
        academic_year=2024,
        archive_type="final",
    )
    course = SimpleNamespace(name="Algorithms")

    class TrackedSession(FakeSession):
        open = False

        async def __aenter__(self):
            TrackedSession.open = True
            return self

        async def __aexit__(self, exc_type, exc, tb):
            TrackedSession.open = False
            return False

    fake_session = TrackedSession(
        [_user_result(user), _archives_result([(archive, course)])]
    )
    monkeypatch.setattr(worker, "AsyncSession", lambda *_a, **_k: fake_session)
    monkeypatch.setattr(
        worker,
        "load_default_prompt_template",
        lambda: "{professor} {course_name} {archives_count} {archives_details}",
    )

    class CheckingStorage(FakeStorage):
        def get_object(self, bucket_name, object_name):
            # An open session here keeps a transaction idle for the whole job
            assert not TrackedSession.open
            return super().get_object(bucket_name, object_name)

    monkeypatch.setattr(worker, "get_storage_client", lambda: CheckingStorage())

    fake_client = FakeGenAIClient()
    original_generate = fake_client.models.generate_content

    def checking_generate(**kwargs):
        assert not TrackedSession.open
        return original_generate(**kwargs)

    fake_client.models.generate_content = checking_generate
    monkeypatch.setattr(worker.genai, "Client", lambda api_key: fake_client)

    result = await worker.generate_exam_content(archive_ids=[1], user_id=7)

    assert result["success"] is True
    assert result["archives_used"][0]["course"] == "Algorithms"
    assert result["archives_used"][0]["archive_type"] == "final"


@pytest.mark.asyncio
async def test_generate_exam_content_missing_user(monkeypatch):
    fake_session = FakeSession([_user_result(None)])
    monkeypatch.setattr(
        worker,
        "AsyncSession",
        lambda *_args, **_kwargs: fake_session,
    )

    with pytest.raises(ValueError, match="API key not found"):
        await worker.generate_exam_content(
            archive_ids=[1],
            user_id=99,
            prompt=None,
            temperature=0.7,
        )


@pytest.mark.asyncio
async def test_generate_exam_content_missing_archives(monkeypatch):
    user = SimpleNamespace(gemini_api_key="KEY")
    fake_session = FakeSession([_user_result(user), _archives_result([])])
    monkeypatch.setattr(
        worker,
        "AsyncSession",
        lambda *_args, **_kwargs: fake_session,
    )

    with pytest.raises(ValueError, match="Archives not found"):
        await worker.generate_exam_content(
            archive_ids=[1],
            user_id=8,
            prompt=None,
            temperature=0.7,
        )


@pytest.mark.asyncio
async def test_generate_exam_content_cleans_up_on_failure(monkeypatch):
    user = SimpleNamespace(gemini_api_key="KEY")
    archive = SimpleNamespace(
        id=1,
        name="Midterm",
        object_name="archives/1.pdf",
        professor="Prof",
        academic_year=2024,
        archive_type="final",
        deleted_at=None,
    )
    course = SimpleNamespace(name="Algorithms", deleted_at=None)
    fake_session = FakeSession(
        [_user_result(user), _archives_result([(archive, course)])]
    )
    monkeypatch.setattr(
        worker,
        "AsyncSession",
        lambda *_args, **_kwargs: fake_session,
    )
    monkeypatch.setattr(
        worker,
        "load_default_prompt_template",
        lambda: "Prompt {professor}",
    )
    monkeypatch.setattr(worker, "get_storage_client", FakeStorage)

    failing_client = FakeGenAIClient(should_fail=True)
    monkeypatch.setattr(worker.genai, "Client", lambda api_key: failing_client)

    with pytest.raises(RuntimeError, match="generation failed"):
        await worker.generate_exam_content(
            archive_ids=[1],
            user_id=1,
            prompt=None,
            temperature=1.0,
        )

    assert failing_client.deleted == ["uploaded-1"]


@pytest.mark.asyncio
async def test_generate_ai_exam_task_calls_generate(monkeypatch):
    called = {}

    async def fake_generate(**kwargs):
        called["kwargs"] = kwargs
        return {"success": True}

    monkeypatch.setattr(worker, "generate_exam_content", fake_generate)

    result = await worker.generate_ai_exam_task(
        None,
        {"archive_ids": [1, 2], "user_id": 3, "temperature": 0.9},
    )

    assert result == {"success": True}
    assert called["kwargs"]["archive_ids"] == [1, 2]
    assert called["kwargs"]["user_id"] == 3
    assert called["kwargs"]["temperature"] == 0.9


@pytest.mark.asyncio
async def test_get_redis_pool(monkeypatch):
    async def fake_create_pool(settings):
        return f"pool-for-{settings}"

    monkeypatch.setattr(worker, "create_pool", fake_create_pool)
    pool = await worker.get_redis_pool()
    assert pool == f"pool-for-{worker.WorkerSettings.redis_settings}"


@pytest.mark.asyncio
async def test_get_redis_pool_is_reused_within_an_event_loop():
    first = await worker.get_redis_pool()
    second = await worker.get_redis_pool()
    assert first is second
    assert await first.ping()


async def test_generate_exam_content_decrypts_the_stored_key(monkeypatch):
    user = SimpleNamespace(gemini_api_key=encrypt_secret("REAL_KEY"))
    archive = SimpleNamespace(
        id=1,
        name="Midterm",
        object_name="archives/1.pdf",
        professor="Prof X",
        academic_year=2024,
        archive_type="final",
        deleted_at=None,
    )
    course = SimpleNamespace(name="Algorithms", deleted_at=None)
    fake_session = FakeSession(
        [_user_result(user), _archives_result([(archive, course)])]
    )
    monkeypatch.setattr(worker, "AsyncSession", lambda *_a, **_k: fake_session)
    monkeypatch.setattr(worker, "get_storage_client", lambda: FakeStorage())

    used_keys = []
    fake_client = FakeGenAIClient()

    def make_client(api_key):
        used_keys.append(api_key)
        return fake_client

    monkeypatch.setattr(worker.genai, "Client", make_client)

    await worker.generate_exam_content(archive_ids=[1], user_id=7)

    assert used_keys == ["REAL_KEY"]


class RecordingStreamRedis:
    def __init__(self):
        self.events = []

    async def xadd(self, name, fields):
        self.events.append(fields)

    async def expire(self, name, seconds):
        return None


@pytest.mark.asyncio
async def test_generate_ai_exam_task_reports_interruptions(monkeypatch):
    async def cancelled(**kwargs):
        # ARQ cancels the job coroutine when job_timeout is reached
        raise asyncio.CancelledError

    monkeypatch.setattr(worker, "generate_exam_content", cancelled)
    redis = RecordingStreamRedis()

    with pytest.raises(asyncio.CancelledError):
        await worker.generate_ai_exam_task(
            {"redis": redis, "job_id": "job-1"},
            {"archive_ids": [1], "user_id": 1},
        )

    assert [e["status"] for e in redis.events] == ["in_progress", "failed"]
    assert redis.events[-1]["error"] == "interrupted"


def test_classify_generation_error():
    from google.genai import errors as genai_errors

    def client_error(code, message):
        return genai_errors.ClientError(code, {"error": {"message": message}})

    classify = worker.classify_generation_error
    assert classify(asyncio.CancelledError()) == "interrupted"
    assert classify(TimeoutError()) == "timeout"
    assert classify(JobExecutionFailed("max 1 retries exceeded")) == "interrupted"
    assert classify(worker.EmptyGenerationError()) == "empty_response"
    assert (
        classify(ValueError("User API key not found. Please configure it"))
        == "api_key_missing"
    )
    assert classify(client_error(429, "Resource exhausted")) == "quota_exceeded"
    assert classify(client_error(400, "API key not valid.")) == "api_key_invalid"
    assert classify(client_error(403, "Permission denied")) == "api_key_invalid"
    assert classify(RuntimeError("boom")) == "failed"


def test_classify_generation_error_after_result_round_trip():
    import pickle

    from google.genai import errors as genai_errors

    # ARQ stores a failed job's exception pickled; it comes back as APIError
    stored = pickle.loads(
        pickle.dumps(
            genai_errors.ClientError(429, {"error": {"message": "Resource exhausted"}})
        )
    )
    assert worker.classify_generation_error(stored) == "quota_exceeded"


def test_interrupted_jobs_are_not_retried():
    assert worker.WorkerSettings.retry_jobs is False
    assert worker.WorkerSettings.max_tries == 1
    assert 0 < worker.WorkerSettings.job_completion_wait
