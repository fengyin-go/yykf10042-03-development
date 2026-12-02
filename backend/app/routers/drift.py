"""漂移更正专用接口：阈值配置、定位待办、浮标测点时间线。

与通用资源路由并行注册，路径不与 /api/{module} 冲突。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from app.services import SERVICES
from app.services.position import OFFSET_LIMIT_KEY, PositionService
from app.store import store

router = APIRouter(prefix="/api/drift", tags=["漂移更正"])


class ThresholdPayload(BaseModel):
    offset_limit_m: float


@router.get("/config")
def get_config() -> dict[str, Any]:
    service: PositionService = SERVICES["position"]
    return {"offset_limit_m": service.offset_limit()}


@router.put("/config")
def update_config(payload: ThresholdPayload) -> dict[str, Any]:
    if payload.offset_limit_m < 0:
        return {"ok": False, "message": "偏移范围不能为负数", "offset_limit_m": None}
    store.set_setting(OFFSET_LIMIT_KEY, str(payload.offset_limit_m))
    return {
        "ok": True,
        "message": f"偏移范围已设为 {payload.offset_limit_m:g} 米",
        "offset_limit_m": payload.offset_limit_m,
    }


@router.get("/todos")
def position_todos() -> dict[str, Any]:
    service: PositionService = SERVICES["position"]
    items = service.todos()
    return {"offset_limit_m": service.offset_limit(), "items": items, "total": len(items)}


@router.get("/timeline")
def buoy_timeline(buoy: str | None = None) -> dict[str, Any]:
    service: PositionService = SERVICES["position"]
    groups = service.timeline(buoy)
    return {"offset_limit_m": service.offset_limit(), "groups": groups}
