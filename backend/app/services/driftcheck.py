"""漂移核查请求领域服务。

另一班依据通告安排控制点核查；通告未签发或更正未生效时只能等待，
满足条件后可立即执行。通告撤回时由航行通告服务取消尚未执行的核查。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


class DriftCheckService(BaseModuleService):
    MODULE = "driftcheck"
    ENTITY = "漂移核查请求"
    OPERATION_TERM = "安排核查"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "核查编号", "关联通告", "关联更正单", "浮标编号", "控制点", "申请班组",
        "申请时间", "安排结论", "登记编号", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["关联通告", "浮标编号", "控制点"]
    STATUS_ORDER = ["待执行", "执行中", "已完成", "已取消"]
    ACTION_RULES = {
        "开始核查": "执行中",
        "完成核查": "已完成",
        "取消核查": "已取消",
    }
    NEGATIVE_ACTIONS = ["取消核查"]

    def create_entry(
        self, values: dict[str, Any], remark: str | None = None
    ) -> tuple[dict[str, Any] | None, list[str], str]:
        with store.edit(self.MODULE, "notice", "drift", "position"):
            return self._create_entry(values)

    def run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE, "notice", "drift"):
            return self._run_action(entry_id, action, remark)

    def _create_entry(
        self, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, list[str], str]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing, ""
        notice = next(
            (row for row in store.rows("notice")
             if row.get("通告编号") == str(values["关联通告"]).strip()),
            None,
        )
        if notice is None:
            return None, [], f"通告 {values['关联通告']} 不存在，无法据此安排核查"
        form_no = str(notice.get("关联更正单") or "").strip()
        if not form_no:
            # 通告未直接挂办理单时，按依据测点所属漂移事件解析更正单。
            event = ""
            for point in store.rows("position"):
                if point.get("测点编号") == notice.get("依据测点"):
                    event = str(point.get("漂移事件") or "")
                    break
            if event:
                linked = next(
                    (row for row in store.rows("drift")
                     if row.get("漂移事件") == event),
                    None,
                )
                if linked is not None:
                    form_no = str(linked.get("办理单编号") or "")
        form = next(
            (row for row in store.rows("drift")
             if row.get("办理单编号") == form_no),
            None,
        )
        rows = store.rows(self.MODULE)
        next_no = store.next_id(self.MODULE)
        ready = notice.get("status") == "已确认" and (form is None or form.get("status") == "已生效")
        if ready:
            status, pending, abnormal = "待执行", True, False
            conclusion = "通告已签发且更正已生效，可立即执行核查"
        else:
            reasons = []
            if notice.get("status") != "已确认":
                reasons.append("通告尚未签发")
            if form is not None and form.get("status") != "已生效":
                reasons.append("漂移更正尚未生效")
            status, pending, abnormal = "待执行", True, False
            conclusion = "等待：" + "、".join(reasons) + "，满足后再执行"
        entry: dict[str, Any] = {
            "id": next_no,
            "核查编号": f"CHK-{next_no:04d}",
            "关联通告": notice["通告编号"],
            "关联更正单": form_no,
            "浮标编号": str(values["浮标编号"]).strip(),
            "控制点": str(values["控制点"]).strip(),
            "申请班组": str(values.get("申请班组") or "另一班").strip(),
            "申请时间": _now(),
            "安排结论": conclusion,
            "登记编号": f"CHK-{next_no:04d}",
            "负责人": str(values.get("负责人") or "另一班值班员").strip(),
            "附注": str(values.get("附注") or "").strip(),
            "status": status,
            "pending": pending,
            "abnormal": abnormal,
        }
        rows.append(entry)
        return entry, [], conclusion

    def _run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        check = store.find(self.MODULE, entry_id)
        if check is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "开始核查":
            if check.get("status") == "已取消":
                return None, "核查已随通告撤回取消，不能执行"
            notice = next(
                (row for row in store.rows("notice")
                 if row.get("通告编号") == check.get("关联通告")),
                None,
            )
            form = self._resolve_form(check, notice)
            if notice is None or notice.get("status") != "已确认":
                return None, "通告尚未实际签发，核查继续等待，不能立即执行"
            if form is not None and form.get("status") != "已生效":
                return None, "漂移更正尚未生效，核查继续等待，不能立即执行"
            check["status"] = "执行中"
            check["安排结论"] = f"开始执行（{_now()}）"
            return check, f"核查 {check['核查编号']} 开始执行"
        if action == "完成核查":
            if check.get("status") not in ("执行中", "待执行"):
                return None, "只有待执行或执行中的核查可以完成"
            check["status"] = "已完成"
            check["pending"] = False
            check["安排结论"] = f"核查完成（{_now()}）"
            return check, f"核查 {check['核查编号']} 已完成"
        if action == "取消核查":
            if check.get("status") in ("已完成", "已取消"):
                return None, "已完成或已取消的核查不能再取消"
            check["status"] = "已取消"
            check["pending"] = False
            check["abnormal"] = True
            check["安排结论"] = f"人工取消（{_now()}）"
            return check, f"核查 {check['核查编号']} 已取消"
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    @staticmethod
    def _resolve_form(check: dict[str, Any], notice: dict[str, Any] | None) -> dict[str, Any] | None:
        form_no = str(check.get("关联更正单") or "").strip()
        form = next(
            (row for row in store.rows("drift")
             if row.get("办理单编号") == form_no),
            None,
        )
        if form is not None or notice is None:
            return form
        event = ""
        for point in store.rows("position"):
            if point.get("测点编号") == notice.get("依据测点"):
                event = str(point.get("漂移事件") or "")
                break
        if event:
            form = next(
                (row for row in store.rows("drift")
                 if row.get("漂移事件") == event),
                None,
            )
            if form is not None:
                check["关联更正单"] = form.get("办理单编号")
        return form
