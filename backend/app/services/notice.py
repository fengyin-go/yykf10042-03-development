"""航行通告领域服务。

通告按漂移更正办理单登记受影响的浮标和测点依据；签发受更正单状态约束，
同一漂移事件只保留一条实际签发记录；撤回时取消尚未执行的核查请求。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


class NoticeService(BaseModuleService):
    MODULE = "notice"
    ENTITY = "航行通告"
    OPERATION_TERM = "确认通告"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "通告编号", "发布单位", "发布时间", "有效期限", "通告类型", "受影响浮标",
        "依据测点", "关联更正单", "登记编号", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["通告编号", "发布单位", "发布时间", "受影响浮标"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "签发通告": "已确认",
        "撤回通告": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录", "撤回通告"]

    def create_entry(
        self, values: dict[str, Any], remark: str | None = None
    ) -> tuple[dict[str, Any] | None, list[str], str]:
        with store.edit(self.MODULE, "drift", "position"):
            return self._create_entry(values)

    def run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        # 撤回通告要取消尚未执行的核查，签发要校验更正单与测点依据，均为跨模块事务。
        with store.edit(self.MODULE, "drift", "position", "driftcheck"):
            return self._run_action(entry_id, action, remark)

    def _run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        notice = store.find(self.MODULE, entry_id)
        if notice is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "签发通告":
            if notice.get("status") not in ("草稿", "待确认"):
                return None, "只有草稿或待确认通告可以签发"
            event = self._event_of(notice)
            if event:
                # 真实筛选依据下的唯一性：同一漂移事件只留一条实际签发记录。
                duplicate = next(
                    (row for row in store.rows(self.MODULE)
                     if row is not notice and row.get("status") == "已确认"
                     and self._event_of(row) == event),
                    None,
                )
                if duplicate is not None:
                    return None, (
                        f"漂移事件 {event} 已有实际签发通告 {duplicate['通告编号']}，"
                        "本次提交不产生重复记录"
                    )
                form = self._linked_form(notice)
                if form is not None:
                    if form.get("签发资格") == "已撤销" or form.get("status") == "已撤销":
                        return None, (
                            f"更正单 {form['办理单编号']} 已被撤销签发资格，"
                            "该通告不能签发"
                        )
                    # 复测先生效：依据旧测点的旧稿不能成为通告。
                    if form.get("status") == "已生效" and self._stale_basis(notice, form):
                        return None, (
                            "复测结论已随更正单生效，本稿依据的是已被更正的旧测点，"
                            "不能成为通告"
                        )
            notice["status"] = "已确认"
            notice["pending"] = False
            notice["abnormal"] = False
            return notice, f"通告 {notice['通告编号']} 已实际签发"
        if action == "撤回通告":
            if notice.get("status") != "已确认":
                return None, "只有已签发通告可以撤回"
            notice["status"] = "已撤回"
            notice["pending"] = False
            notice["abnormal"] = True
            cancelled = self._cancel_pending_checks(notice)
            tail = f"，并取消 {cancelled} 项尚未执行的核查" if cancelled else "，无待执行核查"
            return notice, f"通告 {notice['通告编号']} 已撤回{tail}"
        return super()._run_action(entry_id, action)

    def _linked_form(self, notice: dict[str, Any]) -> dict[str, Any] | None:
        form_no = str(notice.get("关联更正单") or "").strip()
        if form_no:
            return next(
                (row for row in store.rows("drift")
                 if row.get("办理单编号") == form_no),
                None,
            )
        event = self._event_of(notice)
        if not event:
            return None
        return next(
            (row for row in store.rows("drift") if row.get("漂移事件") == event),
            None,
        )

    @staticmethod
    def _event_of(notice: dict[str, Any]) -> str:
        for point in store.rows("position"):
            if point.get("测点编号") == notice.get("依据测点"):
                return str(point.get("漂移事件") or "")
        form_no = str(notice.get("关联更正单") or "").strip()
        if form_no:
            form = next(
                (row for row in store.rows("drift")
                 if row.get("办理单编号") == form_no),
                None,
            )
            if form:
                return str(form.get("漂移事件") or "")
        return ""

    @staticmethod
    def _stale_basis(notice: dict[str, Any], form: dict[str, Any]) -> bool:
        basis = str(notice.get("依据测点") or "").strip()
        if not basis:
            return False
        remeasure = str(form.get("复测测点") or "").strip()
        initial = str(form.get("初测测点") or "").strip()
        return bool(remeasure) and basis == initial and basis != remeasure

    @staticmethod
    def _cancel_pending_checks(notice: dict[str, Any]) -> int:
        count = 0
        for check in store.rows("driftcheck"):
            if (check.get("关联通告") == notice.get("通告编号")
                    and check.get("status") in ("待执行", "执行中")):
                check["status"] = "已取消"
                check["pending"] = False
                check["abnormal"] = True
                check["安排结论"] = (
                    f"通告 {notice['通告编号']} 已撤回，尚未执行的核查取消（{_now()}）"
                )
                count += 1
        return count
