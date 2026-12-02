"""浮标定位领域服务。

测点按值班员填写的偏移范围分流：超过范围才进入待办；人工复核动作保留旧测点。
漂移更正视图通过 todos / timeline 读取同一浮标按时间排列的可用记录。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

OFFSET_LIMIT_KEY = "position_offset_limit_m"


def _to_float(value: Any) -> float | None:
    try:
        if value is None or str(value).strip() == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


class PositionService(BaseModuleService):
    MODULE = "position"
    ENTITY = "浮标定位"
    OPERATION_TERM = "确认定位"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "测点编号", "浮标编号", "当前经度", "当前纬度", "定位时间", "偏移米数",
        "测点类型", "漂移事件", "关联更正单", "办理结果", "登记编号", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["浮标编号", "当前经度", "当前纬度", "定位时间", "偏移米数"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "确认定位": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "人工复核": "已确认",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def offset_limit(self) -> float:
        value = _to_float(store.get_setting(OFFSET_LIMIT_KEY, "15"))
        return 15.0 if value is None else value

    def _create_entry(
        self, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, list[str], str]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing, ""
        offset = _to_float(values.get("偏移米数"))
        if offset is None:
            return None, ["偏移米数"], ""
        rows = store.rows(self.MODULE)
        entry: dict[str, Any] = {"id": store.next_id(self.MODULE)}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["偏移米数"] = offset
        if not str(entry.get("测点编号") or "").strip():
            entry["测点编号"] = f"{str(values['浮标编号']).strip()}-PT-{entry['id']:04d}"
        entry["测点类型"] = entry.get("测点类型") or "初测测点"
        # 只有超过值班员填写的偏移范围才进入待办；范围内测点直接确认留档。
        if offset > self.offset_limit():
            entry["status"] = "待确认"
            entry["pending"] = True
            entry["abnormal"] = True
        else:
            entry["status"] = "已确认"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["办理结果"] = entry.get("办理结果") or "偏移未超阈值，自动确认"
        rows.append(entry)
        return entry, [], ""

    def _run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "人工复核":
            # 人工复核过的旧测点原样保留，只更新状态与复核结论，不删除、不覆盖。
            entry["status"] = "已确认"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["测点类型"] = entry.get("测点类型") or "人工复核测点"
            entry["办理结果"] = entry.get("办理结果") or "人工复核留档"
            return entry, "测点已人工复核并留档"
        return super()._run_action(entry_id, action)

    def todos(self) -> list[dict[str, Any]]:
        """真实筛选依据：偏移米数严格大于当前阈值，且尚未办结的测点。"""
        limit = self.offset_limit()
        rows = [
            row for row in store.rows(self.MODULE)
            if (_to_float(row.get("偏移米数")) or 0.0) > limit
            and row.get("status") not in ("已确认", "已撤回")
        ]
        return sorted(rows, key=lambda row: str(row.get("定位时间", "")))

    def timeline(self, buoy: str | None = None) -> list[dict[str, Any]]:
        """按浮标分组、按定位时间排列全部可用测点（人工复核旧测点与后到测点都保留）。"""
        groups: dict[str, list[dict[str, Any]]] = {}
        for row in store.rows(self.MODULE):
            key = str(row.get("浮标编号", ""))
            if buoy and key != buoy:
                continue
            groups.setdefault(key, []).append(dict(row))
        result = []
        for key in sorted(groups):
            points = sorted(groups[key], key=lambda row: str(row.get("定位时间", "")))
            active_form = next(
                (
                    form for form in store.rows("drift")
                    if form.get("漂移事件") and form["漂移事件"]
                    == (points[0].get("漂移事件") or "")
                    and form.get("status") == "已生效"
                ),
                None,
            )
            result.append({
                "浮标编号": key,
                "偏移范围米": self.offset_limit(),
                "漂移事件": points[0].get("漂移事件", ""),
                "当前有效更正单": active_form.get("办理单编号") if active_form else "",
                "测点": points,
            })
        return result
