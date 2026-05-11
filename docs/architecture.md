# DM Runtime Architecture

## Constitution

1. Runtime owns state transitions.
2. Protocol files own human-facing guidance.
3. Router selects protocol by state, risk flags, and day stage.
4. Dashboard is a projection, not the source of truth.
5. Storage keeps both current snapshot and append-only event log.
6. CLI/REPL is only an adapter.
7. No command may hardcode protocol text.
8. All important changes emit events.

## Shape

```text
CLI/REPL
  -> command parser
  -> command object
  -> DayRuntime
  -> ProtocolRouter / ProtocolRegistry
  -> RuntimeDecision
  -> presenter/dashboard
  -> storage snapshot + event log
```

## Protocol files

Protocols live in Markdown files under `protocols/` or `~/.dm_runtime/protocols/`.

Each protocol starts with YAML frontmatter used by the runtime:

```markdown
---
id: stop_unwanted_activity
title: Stop Unwanted Activity
kind: recovery
applies_when:
  state_class:
    - DRIFT
outputs:
  recommended_next_command: check
steps:
  - id: name_activity
    title: Name the actual activity
    prompt: What are you doing now?
---

# Stop Unwanted Activity

Human-readable protocol text goes here.
```

Runtime code may depend on metadata fields like `id`, `kind`, `applies_when`, `steps`, and `outputs`. It must not hardcode human-facing protocol text.

## Protocol command surface

```text
proto list       # list registry
proto show <id>  # render protocol in terminal
proto open <id>  # open source .md file in $EDITOR or xdg-open
```

Legacy aliases are kept for muscle memory: `protocols`, `protocol <id>`, `open protocol <id>`.

## What is allowed to be hardcoded for now

- day stages
- state classes
- command names
- core state transitions
- router defaults
- dashboard layout

## What should not be hardcoded

- protocol titles
- protocol descriptions
- protocol steps
- protocol prompts
- protocol instructions
- recommended next commands from protocols


## v0.3 Goal System

Goals are edited as Markdown, not buried only in JSON. The runtime keeps `active_goal_id` in the day snapshot, while `~/.dm_runtime/current_goals.md` is the human-editable source for approved goals, allowed minor activities, and the parking lot.

Principles:

- Markdown is the human editing surface.
- JSON is the runtime snapshot.
- The event log remembers goal operations.
- `g` commands are fast adapters over the Markdown goal document.
- Parking Lot captures ideas without approving them for execution today.

Important commands:

```text
g add <text>
g ls
g edit
g on <id|number>
g done <id|number>
g drop <id|number>
g rename <id|number> <text>
inbox <text>
m add <text> [::10]
```
