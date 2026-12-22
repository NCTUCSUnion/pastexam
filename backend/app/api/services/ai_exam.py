import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime

from arq.jobs import Job, JobStatus
from fastapi import APIRouter, Depends, HTTPException, WebSocket, status
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect, WebSocketState

from app.db import session as db_session
from app.db.session import get_session
from app.models.models import (
    ApiKeyResponse,
    ApiKeyUpdate,
    GenerateExamRequest,
    TaskStatusResponse,
    TaskSubmitResponse,
    User,
    UserRoles,
)
from app.utils.auth import get_active_user, get_current_token, get_current_user
from app.utils.auth_ws import get_ws_ticket_payload, issue_ws_ticket
from app.utils.crypto import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

router = APIRouter()

# Longer than the worker's job timeout plus queueing; the job status is always rechecked
ACTIVE_TASK_TTL_SECONDS = 60 * 60
# A slot claimed this recently may hold a job that is not in ARQ yet
ENQUEUE_GRACE_SECONDS = 10
# Delete KEYS[1] only while it still holds ARGV[1]
_DELETE_IF_EQUALS = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('del', KEYS[1]) end return 0"
)


def _active_task_key(user_id: int) -> str:
    return f"ai_task_active:{user_id}"


def _validate_gemini_api_key(api_key: str) -> None:
    """Raise if Google rejects the key; listing models does not depend on any
    particular model being available to the key and spends no tokens."""
    from google import genai

    client = genai.Client(api_key=api_key)
    next(iter(client.models.list(config={"page_size": 1})), None)


_ACTIVE_JOB_STATUSES = (JobStatus.queued, JobStatus.deferred, JobStatus.in_progress)

_STATUS_MAP = {
    JobStatus.queued: "pending",
    JobStatus.deferred: "pending",
    JobStatus.in_progress: "in_progress",
    JobStatus.complete: "complete",
    JobStatus.not_found: "not_found",
}

TASK_EVENT_STREAM_BLOCK_MS = 5000


async def _wait_for_disconnect(websocket: WebSocket) -> None:
    """Return once the client has closed the socket; it sends nothing else."""
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return


async def _close_quietly(websocket: WebSocket, code: int) -> None:
    if WebSocketState.DISCONNECTED in (
        websocket.client_state,
        websocket.application_state,
    ):
        return
    try:
        await websocket.close(code=code)
    except (RuntimeError, WebSocketDisconnect):
        # The client went away in the meantime
        pass


@router.websocket("/ws/task/{task_id}")
async def stream_task_status(websocket: WebSocket, task_id: str):
    await websocket.accept()

    payload = await get_ws_ticket_payload(websocket, f"task:{task_id}")
    if not payload:
        await websocket.close(code=4401)
        return
    user_id = payload["uid"]
    # A suspended user's token is still valid until it expires
    async with db_session.AsyncSessionLocal() as db:
        if not await get_active_user(db, user_id):
            await websocket.close(code=4401)
            return
    exp = payload.get("exp")
    exp_ts = float(exp) if exp is not None else None

    # Stop following the task as soon as the client leaves, instead of reading
    # its event stream until the task ends
    stream = asyncio.create_task(
        _stream_task_status(websocket, task_id, user_id, exp_ts)
    )
    client_gone = asyncio.create_task(_wait_for_disconnect(websocket))
    try:
        await asyncio.wait({stream, client_gone}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (stream, client_gone):
            task.cancel()
        await asyncio.gather(stream, client_gone, return_exceptions=True)

    if client_gone.done() and not client_gone.cancelled():
        return
    error = stream.exception() if not stream.cancelled() else None
    if error is not None and not isinstance(error, WebSocketDisconnect):
        logger.error("Task status stream failed (task_id=%s)", task_id, exc_info=error)
        await _close_quietly(websocket, 1011)


async def _stream_task_status(
    websocket: WebSocket, task_id: str, user_id: int, exp_ts: float | None
) -> None:
    from app.worker import get_redis_pool

    redis = await get_redis_pool()

    metadata_key = f"task_metadata:{task_id}"
    metadata_str = await redis.get(metadata_key)
    if not metadata_str:
        # Task metadata is kept for 24 hours
        await websocket.send_json(
            TaskStatusResponse(
                task_id=task_id, status="not_found", error="expired"
            ).model_dump()
        )
        await websocket.close(code=1000)
        return

    metadata = json.loads(metadata_str.decode("utf-8"))
    if metadata.get("user_id") != user_id:
        await websocket.close(code=1008)
        return

    stream_key = f"ai_exam:task_events:{task_id}"

    job = Job(task_id, redis)
    job_status_enum = await job.status()
    if job_status_enum is None:
        job_status = "not_found"
    else:
        job_status = _STATUS_MAP.get(job_status_enum, "unknown")

    response = TaskStatusResponse(
        task_id=task_id,
        status=job_status,
        created_at=metadata.get("created_at"),
    )

    def _extract_status(fields):
        if not isinstance(fields, dict):
            return ""
        status_raw = fields.get(b"status") or fields.get("status")
        if isinstance(status_raw, bytes):
            return status_raw.decode("utf-8", errors="ignore").strip()
        return str(status_raw or "").strip()

    def _extract_error(fields):
        if not isinstance(fields, dict):
            return None
        error_raw = fields.get(b"error") or fields.get("error")
        if isinstance(error_raw, bytes):
            return error_raw.decode("utf-8", errors="ignore")
        if error_raw is None:
            return None
        return str(error_raw)

    async def _finish(failed_error: str | None = None) -> None:
        """Send the final state of a finished job and close the socket.

        `failed_error` comes from the worker's "failed" event; otherwise the
        outcome is read from ARQ, which stores it shortly after the event.
        """
        from app.worker import classify_generation_error

        info = None
        if failed_error is None:
            for _ in range(20):
                info = await job.result_info()
                if info is not None:
                    break
                await asyncio.sleep(0.1)

        if failed_error is not None or info is None or not info.success:
            # A failed job stores the exception it raised as its result
            error = failed_error or (
                classify_generation_error(info.result)
                if info is not None and isinstance(info.result, BaseException)
                else "failed"
            )
            await websocket.send_json(
                TaskStatusResponse(
                    task_id=task_id,
                    status="failed",
                    created_at=metadata.get("created_at"),
                    error=error,
                ).model_dump()
            )
            await websocket.close(code=1000)
            return

        completed_at = metadata.get("completed_at") or datetime.now(UTC).isoformat()
        if metadata.get("status") != "complete":
            metadata["completed_at"] = completed_at
            metadata["status"] = "complete"
            await redis.set(metadata_key, json.dumps(metadata), ex=86400)

        await websocket.send_json(
            TaskStatusResponse(
                task_id=task_id,
                status="complete",
                created_at=metadata.get("created_at"),
                completed_at=completed_at,
                result=info.result if isinstance(info.result, dict) else None,
            ).model_dump()
        )
        await websocket.close(code=1000)

    if job_status == "complete":
        await _finish()
        return

    await websocket.send_json(response.model_dump())

    if job_status in {"not_found"}:
        await websocket.close(code=1000)
        return

    last_stream_id = "0-0"
    last_sent_status = job_status

    while True:
        if exp_ts is not None and exp_ts < datetime.now(UTC).timestamp():
            await websocket.close(code=4401)
            return

        streams = await redis.xread(
            {stream_key: last_stream_id},
            count=10,
            block=TASK_EVENT_STREAM_BLOCK_MS,
        )
        if not streams:
            # Fallback: if stream events were not published for any reason,
            # still keep the client updated by checking ARQ job status.
            try:
                status_enum = await job.status()
                current_status = (
                    "not_found"
                    if status_enum is None
                    else _STATUS_MAP.get(status_enum, "unknown")
                )
            except Exception:  # noqa: BLE001 - status polling is best-effort
                current_status = last_sent_status

            if current_status and current_status != last_sent_status:
                last_sent_status = current_status

                if current_status == "complete":
                    await _finish()
                    return

                await websocket.send_json(
                    TaskStatusResponse(
                        task_id=task_id,
                        status=current_status,
                        created_at=metadata.get("created_at"),
                    ).model_dump()
                )

            continue

        for _stream_name, entries in streams:
            for entry_id, fields in entries:
                last_stream_id = entry_id

                status_value = _extract_status(fields)

                if not status_value or status_value == last_sent_status:
                    continue
                last_sent_status = status_value

                if status_value == "failed":
                    await _finish(_extract_error(fields) or "failed")
                    return
                if status_value == "complete":
                    await _finish()
                    return

                await websocket.send_json(
                    TaskStatusResponse(
                        task_id=task_id,
                        status=status_value,
                        created_at=metadata.get("created_at"),
                    ).model_dump()
                )


async def _claim_active_slot(redis, active_key: str, task_id: str) -> str | None:
    """Claim the user's single active-task slot for `task_id`.

    Returns None once claimed, otherwise the id of the task holding the slot.
    SET NX makes the claim atomic, so concurrent submits cannot both get through.
    """
    holder_id = None
    for _ in range(2):
        if await redis.set(active_key, task_id, ex=ACTIVE_TASK_TTL_SECONDS, nx=True):
            return None
        holder = await redis.get(active_key)
        if holder is None:
            # Expired in between; try again
            continue
        holder_id = holder.decode()
        holder_status = await Job(holder_id, redis).status()
        if holder_status in _ACTIVE_JOB_STATUSES:
            return holder_id
        if holder_status in (None, JobStatus.not_found):
            # Claimed a moment ago and still being enqueued
            claimed_seconds_ago = ACTIVE_TASK_TTL_SECONDS - await redis.ttl(active_key)
            if claimed_seconds_ago < ENQUEUE_GRACE_SECONDS:
                return holder_id
        # The holder has finished: free its slot, unless another request took it
        await redis.eval(_DELETE_IF_EQUALS, 1, active_key, holder_id)
    # Another request claimed the freed slot first
    return holder_id or task_id


@router.post("/generate", response_model=TaskSubmitResponse)
async def submit_generate_task(
    request: GenerateExamRequest,
    current_user: UserRoles = Depends(get_current_user),
    token: str = Depends(get_current_token),
):
    """Submit AI exam generation task"""
    from app.worker import get_redis_pool

    if not request.archive_ids or len(request.archive_ids) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least 1 archive is required",
        )

    try:
        redis = await get_redis_pool()

        # Only the user's latest task can still be running; it holds this slot
        active_key = _active_task_key(current_user.user_id)
        task_id = uuid.uuid4().hex
        active_task_id = await _claim_active_slot(redis, active_key, task_id)
        if active_task_id is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "You already have an active task. Please wait for it to "
                    "complete before submitting a new one."
                ),
                # Lets the client follow the running task instead of being stuck
                headers={"X-Active-Task-Id": active_task_id},
            )

        task_data = {
            "archive_ids": request.archive_ids,
            "user_id": current_user.user_id,
            "prompt": request.prompt,
            "temperature": request.temperature,
        }

        try:
            job = await redis.enqueue_job(
                "generate_ai_exam_task", task_data, _job_id=task_id
            )
        except Exception:
            # Nothing runs, so do not keep the user blocked
            await redis.eval(_DELETE_IF_EQUALS, 1, active_key, task_id)
            raise

        metadata = {
            "user_id": current_user.user_id,
            "archive_ids": request.archive_ids,
            "created_at": datetime.now(UTC).isoformat(),
            "status": "pending",
        }
        await redis.set(
            f"task_metadata:{job.job_id}",
            json.dumps(metadata),
            ex=86400,  # 24 hours TTL
        )

        return TaskSubmitResponse(
            task_id=job.job_id,
            status="pending",
            message="Task submitted, please check results later",
            # The client opens the status socket right away
            ws_ticket=await issue_ws_ticket(
                token, current_user.user_id, f"task:{job.job_id}"
            ),
        )

    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to submit AI exam task")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to submit task",
        )


@router.delete("/task/{task_id}")
async def delete_task(
    task_id: str,
    current_user: UserRoles = Depends(get_current_user),
):
    """Delete a finished task. A running task cannot be deleted: the slot it holds
    is what keeps the user from starting a second one while it runs."""
    from app.worker import get_redis_pool

    try:
        redis = await get_redis_pool()

        metadata_key = f"task_metadata:{task_id}"
        metadata_str = await redis.get(metadata_key)

        if not metadata_str:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Task not found"
            )

        metadata = json.loads(metadata_str.decode("utf-8"))

        if metadata["user_id"] != current_user.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to delete this task",
            )

        if await Job(task_id, redis).status() in _ACTIVE_JOB_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Task is still running",
            )

        await redis.delete(metadata_key)
        await redis.delete(f"arq:result:{task_id}")

        active_key = _active_task_key(current_user.user_id)
        await redis.eval(_DELETE_IF_EQUALS, 1, active_key, task_id)

        return {"success": True, "message": "Task deleted successfully"}

    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to delete AI exam task %s", task_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete task",
        )


@router.get("/api-key", response_model=ApiKeyResponse)
async def get_api_key_status(
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """Get user's API key status"""
    try:
        user = await get_active_user(db, current_user.user_id)
        if not user:
            return ApiKeyResponse(has_api_key=False, api_key_masked=None)

        api_key = decrypt_secret(user.gemini_api_key)
        has_api_key = bool(api_key)
        api_key_masked = None

        if has_api_key:
            # Show only last 4 characters
            api_key_masked = f"****{api_key[-4:]}"

        return ApiKeyResponse(has_api_key=has_api_key, api_key_masked=api_key_masked)
    except Exception:
        logger.exception("Failed to get API key status")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to get API key status",
        )


@router.put("/api-key", response_model=ApiKeyResponse)
async def update_api_key(
    request: ApiKeyUpdate,
    current_user: UserRoles = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """Update user's API key"""
    try:
        if request.gemini_api_key:
            await asyncio.to_thread(_validate_gemini_api_key, request.gemini_api_key)

        stmt = (
            update(User)
            .where(User.id == current_user.user_id, User.deleted_at.is_(None))
            .values(
                gemini_api_key=(
                    encrypt_secret(request.gemini_api_key)
                    if request.gemini_api_key
                    else None
                )
            )
        )
        result = await db.execute(stmt)
        await db.commit()

        # No row updated: the account is gone, so it has no key either
        api_key = request.gemini_api_key if result.rowcount else None
        has_api_key = bool(api_key)
        api_key_masked = f"****{api_key[-4:]}" if api_key else None

        return ApiKeyResponse(has_api_key=has_api_key, api_key_masked=api_key_masked)
    except Exception as e:
        # Check if it's an API key validation error
        if "API key" in str(e) or "authentication" in str(e).lower():
            logger.info("Rejected a Gemini API key: %s", e)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid API Key",
            )
        logger.exception("Failed to update API key")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update API key",
        )
