"""漂移更正领域服务。

在浮标定位办理漂移更正时生成「漂移更正办理单」：按时间汇总同一浮标的可用测点，
一个漂移事件至多有一项当前有效更正；生效时把办理结果回写到定位待办。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


class DriftService(BaseModuleService):
    MODULE = "drift"
    ENTITY = "漂移更正办理单"
    OPERATION_TERM = "办理漂移更正"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "办理单编号", "漂移事件", "浮标编号", "初测测点", "复测测点", "偏移米数",
        "更正后偏移米数", "依据测点清单", "状态依据", "登记时间", "生效时间",
        "控制点核对", "签发资格", "登记编号", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["浮标编号"]
    # 已失效：被同一漂移事件的新更正单取代，不再是当前有效更正，但单据保留可查。
    STATUS_ORDER = ["待办", "已生效", "已撤销", "已失效"]
    ACTION_RULES = {
        "生效": "已生效",
        "撤销签发资格": "已撤销",
    }
    NEGATIVE_ACTIONS = ["撤销签发资格"]

    def create_entry(
        self, values: dict[str, Any], remark: str | None = None
    ) -> tuple[dict[str, Any] | None, list[str], str]:
        # 办理单生成需要读取同一浮标的全部可用测点。
        with store.edit(self.MODULE, "position"):
            return self._create_entry(values)

    def run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        # 生效要把办理结果回写定位待办，跨模块写入须在同一事务内落库。
        with store.edit(self.MODULE, "position", "notice", "driftcheck"):
            return self._run_action(entry_id, action, remark)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str], str]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing, ""
        buoy = str(values["浮标编号"]).strip()
        points = sorted(
            (row for row in store.rows("position")
             if str(row.get("浮标编号", "")) == buoy and row.get("status") != "已撤回"),
            key=lambda row: str(row.get("定位时间", "")),
        )
        if not points:
            return None, [], f"浮标 {buoy} 没有可用测点，无法生成漂移更正办理单"
        event = str(values.get("漂移事件") or points[0].get("漂移事件") or f"{buoy}-D01").strip()
        # 一个漂移事件至多一项当前有效更正：已撤销的旧单允许重新办理。
        blocked = next(
            (row for row in store.rows(self.MODULE)
             if row.get("漂移事件") == event and row.get("status") in ("待办", "已生效")),
            None,
        )
        if blocked is not None:
            return None, [], f"漂移事件 {event} 已存在{blocked['status']}更正单 {blocked['办理单编号']}，不能重复办理"
        initial = next((p for p in points if p.get("测点类型") == "初测测点"), points[0])
        remeasure = next((p for p in points if p.get("测点类型") == "复测测点"), None)
        latest = points[-1]
        basis = [str(p.get("测点编号", "")) for p in points if p.get("测点编号")]
        rows = store.rows(self.MODULE)
        next_no = store.next_id(self.MODULE)
        entry: dict[str, Any] = {
            "id": next_no,
            "办理单编号": f"DRFT-{next_no:04d}",
            "漂移事件": event,
            "浮标编号": buoy,
            "初测测点": initial.get("测点编号", ""),
            "复测测点": remeasure.get("测点编号", "") if remeasure else "",
            "偏移米数": initial.get("偏移米数", ""),
            "更正后偏移米数": (remeasure or latest).get("偏移米数", ""),
            "依据测点清单": "、".join(basis),
            "状态依据": f"按定位时间排列 {len(basis)} 个可用测点，以复测结论为准",
            "登记时间": _now(),
            "生效时间": "",
            "控制点核对": "未核对",
            "签发资格": "有效",
            "登记编号": f"DRFT-{next_no:04d}",
            "负责人": values.get("负责人") or "值班员",
            "附注": values.get("附注") or "",
            "status": "待办",
            "pending": True,
            "abnormal": False,
        }
        rows.append(entry)
        return entry, [], ""

    def _run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        form = store.find(self.MODULE, entry_id)
        if form is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "核对控制点":
            if form.get("status") != "待办":
                return None, "只有待办更正单可以继续核对控制点"
            detail = str(remark or "").strip()
            form["控制点核对"] = f"已核对（{_now()}）{detail}".strip()
            return form, "控制点核对结果已登记，更正单仍在待办"
        if action == "撤销签发资格":
            if form.get("status") != "待办":
                return None, "只有待办更正单可以撤销签发资格"
            form["status"] = "已撤销"
            form["pending"] = False
            form["abnormal"] = True
            form["签发资格"] = "已撤销"
            return form, f"更正单 {form['办理单编号']} 的签发资格已撤销"
        if action == "生效":
            if form.get("签发资格") == "已撤销":
                return None, "签发资格已撤销，更正单不能生效"
            if form.get("status") != "待办":
                return None, "只有待办更正单可以生效"
            event = form.get("漂移事件")
            # 同一漂移事件至多一项当前有效更正：旧生效单转为已失效并保留。
            for other in store.rows(self.MODULE):
                if (other is not form and other.get("漂移事件") == event
                        and other.get("status") == "已生效"):
                    other["status"] = "已失效"
                    other["pending"] = False
                    other["附注"] = (other.get("附注") or "") + f"；被 {form['办理单编号']} 取代"
            basis = {
                item.strip()
                for item in str(form.get("依据测点清单", "")).split("、")
                if item.strip()
            }
            # 办理结果回写到定位待办；两份原始测点都保留，仅状态与回写字段变化。
            for point in store.rows("position"):
                if point.get("测点编号") in basis:
                    point["关联更正单"] = form["办理单编号"]
                    if point.get("status") not in ("已确认",):
                        point["status"] = "已确认"
                        point["pending"] = False
                        point["abnormal"] = False
                    point["办理结果"] = (
                        f"更正单 {form['办理单编号']} 已生效，办理结果回写"
                    )
            form["status"] = "已生效"
            form["pending"] = False
            form["生效时间"] = _now()
            return form, f"更正单 {form['办理单编号']} 已生效，定位待办已回写"
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
