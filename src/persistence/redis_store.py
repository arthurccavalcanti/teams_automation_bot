from __future__ import annotations

import json
import uuid
from typing import Any

import redis

from teams_automation_bot.config import Settings, get_settings
from models.docs_pipeline import PipelineRun, PipelineStatus


class RedisRunStore:

    def __init__(self, client: redis.Redis, ttl_seconds: int) -> None:
        self._client = client
        self._ttl_seconds = ttl_seconds

    def create(self, **kwargs: Any) -> PipelineRun:
        run_id = kwargs.pop("run_id", None) or str(uuid.uuid4())
        status = kwargs.pop("status", PipelineStatus.RECEIVED)
        run = PipelineRun(run_id=run_id, status=status, **kwargs)
        self.save(run)
        return run

    def get(self, run_id: str) -> PipelineRun | None:
        data = self._client.get(f"pipeline_run:{run_id}")
        if not data:
            return None

        return PipelineRun.from_storage_dict(json.loads(data))

    def save(self, run: PipelineRun) -> PipelineRun:
        self._client.set(
            f"pipeline_run:{run.run_id}",
            json.dumps(run.to_storage_dict(), default=str),
            ex=self._ttl_seconds,
        )
        return run

    def list_runs(self) -> list[PipelineRun]:
        keys = self._client.keys("pipeline_run:*")
        runs = []
        for key in keys:
            data = self._client.get(key)
            if data:
                runs.append(PipelineRun.from_storage_dict(json.loads(data)))
        return runs


"""Para debug local. Dados em memória"""
class MockRedis:
    def __init__(self) -> None:
        self._dict: dict[str, str] = {}

    def create(self, **kwargs: Any) -> PipelineRun:
        run_id = kwargs.pop("run_id", None) or str(uuid.uuid4())
        status = kwargs.pop("status", PipelineStatus.RECEIVED)
        run = PipelineRun(run_id=run_id, status=status, **kwargs)
        self.save(run)
        return run

    def get(self, run_id: str) -> PipelineRun | None:
        data = self._dict.get(f"pipeline_run:{run_id}")
        if not data:
            return None

        return PipelineRun.from_storage_dict(json.loads(data))

    def save(self, run: PipelineRun) -> PipelineRun:
        serialized = json.dumps(run.to_storage_dict(), default=str)
        self._dict[f"pipeline_run:{run.run_id}"] = serialized
        return run

    def list_runs(self) -> list[PipelineRun]:
        runs = []
        for key, data in self._dict.items():
            if key.startswith("pipeline_run:") and data:
                runs.append(PipelineRun.from_storage_dict(json.loads(data)))
        return runs


def _redis_client(settings: Settings) -> redis.Redis:
    return redis.Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        db=settings.redis_db,
        password=settings.redis_password,
        decode_responses=True,
    )


_in_memory_run_store: MockRedis | None = None


def get_run_store() -> RedisRunStore | MockRedis:
    global _in_memory_run_store
    settings = get_settings()
    if settings.use_in_memory_run_store:
        if _in_memory_run_store is None:
            _in_memory_run_store = MockRedis()
        return _in_memory_run_store
    
    return RedisRunStore(_redis_client(settings), settings.run_ttl_seconds)
