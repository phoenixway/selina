# DM Runtime

A small day-management runtime: state machine in code, Markdown protocols in files, editable Markdown goals, dashboard as projection, commands as adapter, events as memory.

## Install locally

```bash
cd dm_runtime_project
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Run

```bash
dm
```

Or without install:

```bash
python -m dm_runtime.app.cli
```

## First commands

```text
help
status
next
start day
g add Angelica: finish next runtime refactor step
g add DM Runtime: test goal workflow
g ls
g on 1
start impl
start task Inspect failing dump ::45
check
drift
proto list
proto show stop_unwanted_activity
proto open stop_unwanted_activity
finalize
```

## Fast goal workflow

Goals live in editable Markdown at:

```text
~/.dm_runtime/current_goals.md
```

Useful commands:

```text
g ls                           list goals, minor activities, parking lot
g add <text>                   add approved day goal
g edit                         open current_goals.md in $EDITOR or xdg-open
g on <id|number>               activate goal, e.g. g on 1 or g on g2
g done <id|number>             mark goal done
g drop <id|number>             mark goal dropped/skipped
g rename <id|number> <text>    rename goal
inbox <text>                   capture idea to Parking Lot, not approved for today
i <text>                       short alias for inbox
m add <text> [::10]            add allowed minor activity, optional minute limit
```

Long aliases also work:

```text
goal list
goal add <text>
goal edit
goal activate <id|number>
goal done <id|number>
goal drop <id|number>
goal rename <id|number> <text>
```

Legacy `goal <text>` still means `g add <text>`.

## Protocol commands

```text
proto list
proto show start_day
proto open start_day
```

Legacy aliases still work:

```text
protocol stop_unwanted_activity
open protocol stop_unwanted_activity
protocols
```

## REPL history

When Python `readline` is available, Up/Down arrows scroll command history. History is stored at:

```text
~/.dm_runtime/repl_history
```

## Data layout

By default runtime stores user state in:

```text
~/.dm_runtime/current_day.json
~/.dm_runtime/current_goals.md
~/.dm_runtime/event_log.jsonl
```

Protocol files are Markdown files with YAML frontmatter. They are discovered from:

1. `./protocols` in the current project directory, if present.
2. `~/.dm_runtime/protocols`, if present.

For this project, run `dm` from the project root so it uses the included `protocols/` directory.
