from __future__ import annotations

import os
import subprocess
from dataclasses import replace
from pathlib import Path

from dm_runtime.domain.models import DayGoal, DayState
from dm_runtime.goals.markdown_codec import (
    GoalDocument,
    MinorActivity,
    ParkingItem,
    default_goals_markdown,
    parse_goals_markdown,
    render_goals_markdown,
)
from dm_runtime.storage.paths import APP_DIR, GOALS_FILE


class GoalStore:
    def __init__(self, goals_file: Path = GOALS_FILE):
        self.goals_file = goals_file

    def ensure_exists(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        if not self.goals_file.exists():
            self.goals_file.write_text(default_goals_markdown(), encoding="utf-8")

    def load(self) -> GoalDocument:
        self.ensure_exists()
        return parse_goals_markdown(self.goals_file.read_text(encoding="utf-8"))

    def save(self, doc: GoalDocument) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        self.goals_file.write_text(render_goals_markdown(doc), encoding="utf-8")

    def add_goal(self, title: str) -> DayGoal:
        doc = self.load()
        goal = DayGoal(id=doc.next_goal_id(), title=title.strip(), status="OPEN", priority=self._next_priority(doc))
        doc.goals.append(goal)
        self.save(doc)
        return goal

    def add_inbox(self, title: str) -> ParkingItem:
        doc = self.load()
        item = ParkingItem(title=title.strip(), status="OPEN")
        doc.parking_lot.append(item)
        self.save(doc)
        return item

    def add_minor(self, title: str, minutes: int | None = None) -> MinorActivity:
        doc = self.load()
        item = MinorActivity(id=doc.next_minor_id(), title=title.strip(), status="OPEN", time_limit_minutes=minutes)
        doc.minor_activities.append(item)
        self.save(doc)
        return item

    def find_goal(self, ref: str) -> DayGoal:
        doc = self.load()
        index = self._resolve_goal_index(doc, ref)
        return doc.goals[index]

    def set_goal_status(self, ref: str, status: str) -> DayGoal:
        doc = self.load()
        index = self._resolve_goal_index(doc, ref)
        old = doc.goals[index]
        new = replace(old, status=status)
        doc.goals[index] = new
        self.save(doc)
        return new

    def rename_goal(self, ref: str, title: str) -> DayGoal:
        doc = self.load()
        index = self._resolve_goal_index(doc, ref)
        old = doc.goals[index]
        new = replace(old, title=title.strip())
        doc.goals[index] = new
        self.save(doc)
        return new

    def sync_state(self, state: DayState) -> DayState:
        doc = self.load()
        open_minor = [
            self._format_minor(item)
            for item in doc.minor_activities
            if item.status in {"OPEN", "ACTIVE", "APPROVED"}
        ]
        active_goal_id = state.active_goal_id
        goal_ids = {goal.id for goal in doc.goals}
        if active_goal_id and active_goal_id not in goal_ids:
            active_goal_id = None
        if active_goal_id:
            active_goal = next((g for g in doc.goals if g.id == active_goal_id), None)
            if active_goal and active_goal.status in {"DONE", "DROPPED"}:
                active_goal_id = None
        return replace(state, approved_goals=doc.goals, allowed_minor=open_minor, active_goal_id=active_goal_id)

    def open_in_editor(self) -> None:
        self.ensure_exists()
        editor = os.environ.get("EDITOR")
        if editor:
            subprocess.run([editor, str(self.goals_file)], check=False)
            return
        subprocess.run(["xdg-open", str(self.goals_file)], check=False)

    def _resolve_goal_index(self, doc: GoalDocument, ref: str) -> int:
        normalized = ref.strip().lstrip("#")
        if normalized.isdigit():
            index = int(normalized) - 1
            if 0 <= index < len(doc.goals):
                return index
        for index, goal in enumerate(doc.goals):
            if goal.id == normalized:
                return index
        raise KeyError(f"Goal not found: {ref}")

    @staticmethod
    def _format_minor(item: MinorActivity) -> str:
        if item.time_limit_minutes:
            return f"{item.title} ({item.time_limit_minutes}m)"
        return item.title

    @staticmethod
    def _next_priority(doc: GoalDocument) -> int | None:
        priorities = [goal.priority for goal in doc.goals if getattr(goal, "priority", None) is not None]
        if not priorities:
            return 1
        return max(priorities) + 1
