from __future__ import annotations

import atexit
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from rich.console import Console

from dm_runtime.app.commands import ParseError, help_text, parse_command, parse_state_class
from dm_runtime.domain.commands import ControlCheck, FinalizeDay
from dm_runtime.domain.enums import DayStage, StateClass
from dm_runtime.domain.models import RuntimeEvent
from dm_runtime.engine.router import ProtocolRouter
from dm_runtime.engine.runtime import DayRuntime
from dm_runtime.goals.goal_store import GoalStore
from dm_runtime.presentation.dashboard import DashboardPresenter
from dm_runtime.protocols.registry import ProtocolRegistry
from dm_runtime.storage.json_store import JsonStateStore, JsonlEventLog
from dm_runtime.storage.paths import APP_DIR, default_protocol_dirs


class App:
    def __init__(self) -> None:
        self.console = Console()
        self.store = JsonStateStore()
        self.event_log = JsonlEventLog()
        self.goal_store = GoalStore()
        self.registry = ProtocolRegistry.from_dirs(default_protocol_dirs())
        self.router = ProtocolRouter(self.registry)
        self.runtime = DayRuntime(self.router)
        self.presenter = DashboardPresenter(self.console)
        self._configure_history()

    def run(self) -> None:
        self.console.print("[bold]DayRuntime v0.3[/bold]")
        self.console.print("Run: help")
        state = self._sync_and_save_state(self.store.load())
        self.presenter.show_state(state, self.registry)
        while True:
            try:
                line = input("dm> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if not line:
                continue
            if line in {"exit", "quit"}:
                return
            state = self.handle_line(state, line)

    def handle_line(self, state, line: str):
        state = self._sync_and_save_state(state)

        if line == "help":
            self.console.print(help_text(), markup=False)
            return state
        if line == "status":
            self.presenter.show_state(state, self.registry)
            return state
        if line == "next":
            protocol_id = self.router.route(state)
            if protocol_id:
                self.console.print(f"Next protocol: [bold]{protocol_id}[/bold]")
                protocol = self.registry.get(protocol_id)
                if protocol:
                    self.presenter.show_protocol(protocol)
            else:
                self.console.print("No route selected.")
            return state
        if line in {"protocols", "proto list"}:
            self.presenter.show_protocols(self.registry.all())
            return state
        if line.startswith("protocol ") or line.startswith("proto show "):
            protocol_id = self._strip_first_matching_prefix(line, ["protocol ", "proto show "])
            protocol = self.registry.require(protocol_id)
            self.presenter.show_protocol(protocol)
            return state
        if line.startswith("open protocol ") or line.startswith("proto open "):
            protocol_id = self._strip_first_matching_prefix(line, ["open protocol ", "proto open "])
            protocol = self.registry.require(protocol_id)
            if protocol.source_path:
                self._open_path(protocol.source_path)
                self.console.print(f"Opened: {protocol.source_path}")
                self.event_log.append_many([RuntimeEvent.create("PROTOCOL_OPENED", {"protocol_id": protocol.id})])
            return state
        if self._is_goal_command(line):
            return self._handle_goal_line(state, line)
        if line == "check":
            return self._interactive_check(state)
        if line == "finalize":
            return self._interactive_finalize(state)

        try:
            command = parse_command(line)
            decision = self.runtime.handle(state, command)
        except (ParseError, KeyError) as exc:
            self.console.print(f"[red]{exc}[/red]")
            return state

        decision.new_state = self._sync_state(decision.new_state)
        self.store.save(decision.new_state)
        self.event_log.append_many(decision.events)
        self.presenter.show_decision(decision, self.registry)
        return decision.new_state

    def _is_goal_command(self, line: str) -> bool:
        return (
            line in {"g", "g ls", "g list", "goal ls", "goal list", "g edit", "goal edit", "g open", "goal open"}
            or line.startswith("g ")
            or line.startswith("goal ")
            or line.startswith("inbox ")
            or line.startswith("i ")
            or line.startswith("m add ")
            or line.startswith("minor-allow ")
        )

    def _handle_goal_line(self, state, line: str):
        try:
            state = self._handle_goal_line_unsafe(state, line)
        except KeyError as exc:
            self.console.print(f"[red]{exc}[/red]")
        return state

    def _handle_goal_line_unsafe(self, state, line: str):
        if line in {"g", "g ls", "g list", "goal ls", "goal list"}:
            doc = self.goal_store.load()
            self.presenter.show_goal_document(doc, active_goal_id=state.active_goal_id)
            return state

        if line in {"g edit", "goal edit", "g open", "goal open"}:
            self.goal_store.open_in_editor()
            state = self._sync_and_save_state(state)
            self.presenter.show_state(state, self.registry)
            return state

        if line.startswith("g add ") or line.startswith("goal add "):
            title = self._strip_first_matching_prefix(line, ["g add ", "goal add "])
            if not title:
                self.console.print("[red]Goal text is empty.[/red]")
                return state
            goal = self.goal_store.add_goal(title)
            state = self._sync_and_save_state(state)
            self.event_log.append_many([RuntimeEvent.create("GOAL_ADDED", {"goal_id": goal.id, "title": goal.title})])
            self.console.print(f"Added goal: [bold]{goal.id}[/bold] {goal.title}")
            self.presenter.show_goal_document(self.goal_store.load(), active_goal_id=state.active_goal_id)
            return state

        if line.startswith("goal ") and not self._goal_subcommand(line):
            # Legacy fast path: goal <text> still means add approved goal.
            title = line.removeprefix("goal ").strip()
            if not title:
                self.console.print("[red]Goal text is empty.[/red]")
                return state
            goal = self.goal_store.add_goal(title)
            state = self._sync_and_save_state(state)
            self.event_log.append_many([RuntimeEvent.create("GOAL_ADDED", {"goal_id": goal.id, "title": goal.title})])
            self.console.print(f"Added goal: [bold]{goal.id}[/bold] {goal.title}")
            return state

        if line.startswith("g on ") or line.startswith("goal activate ") or line.startswith("goal on "):
            ref = self._strip_first_matching_prefix(line, ["g on ", "goal activate ", "goal on "])
            goal = self.goal_store.find_goal(ref)
            if goal.status in {"DONE", "DROPPED"}:
                self.console.print(f"[red]Cannot activate {goal.id}: status is {goal.status}.[/red]")
                return state
            state = replace(state, active_goal_id=goal.id)
            if state.stage == DayStage.IMPLEMENTATION:
                state = replace(state, state_class=StateClass.IDLE)
            state = self._sync_and_save_state(state)
            self.event_log.append_many([RuntimeEvent.create("GOAL_ACTIVATED", {"goal_id": goal.id})])
            self.console.print(f"Active goal: [bold]{goal.id}[/bold] {goal.title}")
            self.presenter.show_state(state, self.registry)
            return state

        if line.startswith("g done ") or line.startswith("goal done "):
            ref = self._strip_first_matching_prefix(line, ["g done ", "goal done "])
            goal = self.goal_store.set_goal_status(ref, "DONE")
            if state.active_goal_id == goal.id:
                state = replace(state, active_goal_id=None, active_activity=None, state_class=StateClass.IDLE)
            state = self._sync_and_save_state(state)
            self.event_log.append_many([RuntimeEvent.create("GOAL_DONE", {"goal_id": goal.id})])
            self.console.print(f"Done: [bold]{goal.id}[/bold] {goal.title}")
            self.presenter.show_goal_document(self.goal_store.load(), active_goal_id=state.active_goal_id)
            return state

        if line.startswith("g drop ") or line.startswith("goal drop "):
            ref = self._strip_first_matching_prefix(line, ["g drop ", "goal drop "])
            goal = self.goal_store.set_goal_status(ref, "DROPPED")
            if state.active_goal_id == goal.id:
                state = replace(state, active_goal_id=None, active_activity=None, state_class=StateClass.IDLE)
            state = self._sync_and_save_state(state)
            self.event_log.append_many([RuntimeEvent.create("GOAL_DROPPED", {"goal_id": goal.id})])
            self.console.print(f"Dropped: [bold]{goal.id}[/bold] {goal.title}")
            self.presenter.show_goal_document(self.goal_store.load(), active_goal_id=state.active_goal_id)
            return state

        if line.startswith("g rename ") or line.startswith("goal rename "):
            rest = self._strip_first_matching_prefix(line, ["g rename ", "goal rename "])
            parts = rest.split(maxsplit=1)
            if len(parts) != 2:
                self.console.print("[red]Usage: g rename <id|number> <new text>[/red]")
                return state
            goal = self.goal_store.rename_goal(parts[0], parts[1])
            state = self._sync_and_save_state(state)
            self.event_log.append_many([RuntimeEvent.create("GOAL_RENAMED", {"goal_id": goal.id, "title": goal.title})])
            self.console.print(f"Renamed: [bold]{goal.id}[/bold] {goal.title}")
            return state

        if line.startswith("inbox ") or line.startswith("i "):
            title = self._strip_first_matching_prefix(line, ["inbox ", "i "])
            if not title:
                self.console.print("[red]Inbox text is empty.[/red]")
                return state
            item = self.goal_store.add_inbox(title)
            self.event_log.append_many([RuntimeEvent.create("INBOX_CAPTURED", {"title": item.title})])
            self.console.print(f"Captured to Parking Lot: {item.title}")
            return state

        if line.startswith("m add ") or line.startswith("minor-allow "):
            text = self._strip_first_matching_prefix(line, ["m add ", "minor-allow "])
            minutes = None
            if "::" in text:
                text, raw_minutes = text.rsplit("::", 1)
                minutes = int(raw_minutes.strip())
            item = self.goal_store.add_minor(text.strip(), minutes)
            state = self._sync_and_save_state(state)
            self.event_log.append_many([RuntimeEvent.create("MINOR_ACTIVITY_ADDED", {"id": item.id, "title": item.title})])
            self.console.print(f"Allowed minor: [bold]{item.id}[/bold] {item.title}")
            return state

        self.console.print("[red]Unknown goal command. Run: help[/red]")
        return state

    def _goal_subcommand(self, line: str) -> bool:
        return any(
            line.startswith(prefix)
            for prefix in [
                "goal add ", "goal ls", "goal list", "goal edit", "goal open",
                "goal activate ", "goal on ", "goal done ", "goal drop ", "goal rename ",
            ]
        )

    def _sync_state(self, state):
        return self.goal_store.sync_state(state)

    def _sync_and_save_state(self, state):
        synced = self._sync_state(state)
        self.store.save(synced)
        return synced

    def _interactive_check(self, state):
        actual = input("What are you actually doing? > ").strip()
        self.console.print("Classify:")
        self.console.print("  1. matches active target")
        self.console.print("  2. allowed minor useful activity")
        self.console.print("  3. drift / not approved")
        self.console.print("  4. recovery / maintenance")
        raw = input("> ").strip()
        try:
            classification = parse_state_class(raw)
        except ParseError as exc:
            self.console.print(f"[red]{exc}[/red]")
            return state
        decision = self.runtime.handle(state, ControlCheck(actual, classification))
        decision.new_state = self._sync_state(decision.new_state)
        self.store.save(decision.new_state)
        self.event_log.append_many(decision.events)
        self.presenter.show_decision(decision, self.registry)
        return decision.new_state

    def _interactive_finalize(self, state):
        completed = input("What was completed? > ").strip()
        open_items = input("What remains open? > ").strip()
        lesson = input("Main lesson? > ").strip()
        decision = self.runtime.handle(state, FinalizeDay(completed, open_items, lesson))
        decision.new_state = self._sync_state(decision.new_state)
        self.store.save(decision.new_state)
        self.event_log.append_many(decision.events)
        self.presenter.show_decision(decision, self.registry)
        return decision.new_state

    def _open_path(self, path: Path) -> None:
        editor = os.environ.get("EDITOR")
        if editor:
            subprocess.run([editor, str(path)], check=False)
            return
        subprocess.run(["xdg-open", str(path)], check=False)

    def _configure_history(self) -> None:
        try:
            import readline
        except ImportError:
            return

        APP_DIR.mkdir(parents=True, exist_ok=True)
        history_file = APP_DIR / "repl_history"
        try:
            readline.read_history_file(history_file)
        except FileNotFoundError:
            pass
        readline.set_history_length(1000)
        atexit.register(lambda: readline.write_history_file(history_file))

    @staticmethod
    def _strip_first_matching_prefix(line: str, prefixes: list[str]) -> str:
        for prefix in prefixes:
            if line.startswith(prefix):
                return line.removeprefix(prefix).strip()
        return line.strip()


def main() -> None:
    try:
        App().run()
    except KeyboardInterrupt:
        print()
        sys.exit(130)


if __name__ == "__main__":
    main()
