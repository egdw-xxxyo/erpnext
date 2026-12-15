# Project Board: task tree + timeline + DoD + spend

Status: implemented (v2026.12.15). Deviation from the plan below: spend and work/pause time are
computed live in `get_board` (`erpnext/projects/board/spend.py`, `timing.py`) instead of being
denormalised into `custom_spent*` / `custom_*_hours` fields with a nightly job — always current,
no backfill. Code: `erpnext/projects/board/` (dod, pauses, timing, spend) and
`erpnext/projects/page/project_board/`.

## Goal

One desk page per project (`/app/project-board/<project>`): the project is the root, tasks form a
tree under it, every row has a bar on a timeline. From the page: create / edit tasks, tick the
Definition of Done, open the task chat, see unread counts, pause / resume, drag dates, and see how
much money a node, a branch, the visible set or the whole project consumed.

Sketch reference: the Miro-like flow (groups, "Витрачено N грн", "Днів в роботі / на паузі",
"Поставити паузу", "Працюють над проектом") — content kept, layout replaced by Jira-plan style
tree-grid + timeline.

## What already exists (reuse, do not rebuild)

| piece | where |
|---|---|
| Task tree (nested set `parent_task`, `lft/rgt`, `is_group`), `project`, `exp_start_date`, `exp_end_date`, `depends_on` | stock `Task` |
| Payment Request / Purchase Invoice / Material Request carry `custom_task`; roll-up of requests over descendants | `erpnext/projects/task_payments.py` (`_task_with_descendants`, `get_task_payment_overview`) |
| Task timeline log of linked docs | `erpnext/projects/task_activity.py` |
| One chat per record, unread from `last_read_on` | `employee_chat.open_document_thread`, `_thread_row` |
| Embeddable chat view | `erpnext.chat_view.ChatView` (embedded mode, see `form_sidebar_chat.js`) |
| Person chip | `erpnext.entity.user` |
| Tables in drawers/dialogs | `erpnext.DataTable` |
| Projects User row-level restriction | `setup_custom_fields.py` ~4653 |

## Data model

All additions via `erpnext/patches/setup_custom_fields.py` (Custom Fields on `Task`) and new
child DocTypes in our own folder — no edits to `task.json`.

### `Task DoD Item` (new, istable, module Projects)

| field | type | notes |
|---|---|---|
| `kind` | Select `Check` / `Task` | |
| `description` | Small Text | required for `Check`; for `Task` mirrors the child subject |
| `task` | Link Task, read-only | set when a `Task` row is created; always a **child** of this task |
| `done` | Check | `Check`: user ticks; `Task`: read-only, mirrors `task.status == Completed` |
| `done_by` | Link User, read-only | |
| `done_on` | Datetime, read-only | |

### `Task Pause` (new, istable)

`paused_on` (Datetime), `resumed_on` (Datetime, empty while paused), `reason_type` (Link
`Task Pause Reason`), `comment` (Small Text, **required**), `paused_by` / `resumed_by` (Link
User), `source_task` (Link Task — the group whose pause cascaded here; empty for a direct pause).

### `Task Pause Reason` (new, simple master)

`reason_name`, `is_active`. Seed: "Очікуємо комплектуючі", "Очікуємо рішення",
"Очікуємо оплату", "Немає ресурсу", "Інше". Grouping key for the bottleneck view; the free
`comment` says the specifics.

### Custom fields on `Task`

| field | type |
|---|---|
| `custom_dod` | Table `Task DoD Item` |
| `custom_dod_total`, `custom_dod_done` | Int, read-only (progress `3/5` on the bar) |
| `custom_pauses` | Table `Task Pause` |
| `custom_is_paused` | Check, read-only |
| `custom_work_hours`, `custom_pause_hours` | Float, read-only — own, recomputed on save + nightly |
| `custom_work_hours_total`, `custom_pause_hours_total` | Float, read-only — subtree |
| `custom_spent` | Currency, read-only — own spend (company currency) |
| `custom_spent_total` | Currency, read-only — own + descendants |

Also: `custom_task` Link on `Stock Entry` (material issues). Expense Claim (HRMS) and Timesheet
Detail already have `task`.

## Business rules

### DoD and completion (`erpnext/projects/task_dod.py`, wired via `doc_events["Task"]`)

* Adding a `Task` DoD row creates a child Task (`parent_task = this`, same `project`, dates
  inside the parent's), sets parent `is_group = 1`. Row stores the link.
* Child Task `on_update`: when status flips to/from `Completed`, set `done` on the parent's row
  and re-evaluate the parent.
* Parent re-evaluation: all rows done and ≥ 1 row → status `Completed`, `completed_on = today`;
  a row reopens → parent back to `Working`. Cascades up the tree (parent of parent).
* `validate`: manual `Completed` refused while any DoD row is open (`_("Definition of Done is not met: {0} of {1} items done")`).
* Task with no DoD rows: manual completion as today.
* Deleting a DoD `Task` row does not delete the child task (asks in UI: unlink or delete).
* Stock checks stay: `validate_depends_on_tasks`, parent end-date check. The board surfaces
  their `frappe.throw` text instead of failing silently.

### Pause

* `pause_task(task, reason_type, comment)` — comment mandatory. Appends an open `Task Pause`
  row, sets `custom_is_paused`, writes the comment to the task timeline and posts it into the
  task chat (so the team sees why).
* **Pausing a group pauses the whole subtree**: every open, not-yet-paused descendant gets its
  own row with the same reason/comment and `source_task = group`. Already-paused descendants
  keep their own pause.
* `resume_task(task)` closes the task's open row and, for a group, the descendants' rows whose
  `source_task` is this group. Rows from a direct pause stay open (they were stopped for their
  own reason).
* Completed / Cancelled tasks are never paused; completing a task closes its open pause.
* Time accounting, per task, from its pause rows:
  * active window = `act_start_date` (fallback first status change to `Working`, then
    `exp_start_date`) → `completed_on` or now;
  * `pause_hours` = sum of pause intervals clipped to the window;
  * `work_hours` = window − pause.
  Stored as hours, shown as working days.
* **Working calendar = company Holiday List.** Calendar: `Project.company` →
  `Company.default_holiday_list` → `Holiday` rows (`holiday_date`, `weekly_off`,
  `is_half_day`). Every work and pause interval is clipped so holiday dates (weekly offs
  included) count 0 h and half-day holidays count half. A pause over a weekend does not
  inflate pause time, and a task idle over New Year is not "working".
  * Helper `task_time.working_hours(start, end, holiday_list)`; holiday dates loaded once per
    request/recompute (cached per list, cleared on `Holiday List` `on_update`).
  * Only the company default list is used — no lookup of other lists. It is kept one year
    ahead. A year with no `Holiday` rows in that list counts as plain calendar days, and the
    board header warns "Holiday list {0} is not configured for {1}" for every such year the
    visible tasks touch.
  * No company default list → calendar time, with the same warning in the header.
  * `Holiday List` `on_update` re-runs the recompute for open tasks of that company (enqueued).
* Subtree totals: work = union of active windows minus union of pauses (not a plain sum —
  parallel children must not double the days).
* Nightly scheduler recompute for open tasks (counters move with the clock); also on every
  pause/resume.

### Bottleneck view

Answers "where does time go":

* Every bar draws its real pause intervals as hatched segments on the timeline, tooltip =
  reason + comment + who.
* Per row (toggle *Time*): `work / pause` days and pause share, colour scale on the share.
* *Bottlenecks* panel (button in filter bar), scope = project / selected branch / range
  (below):
  * tasks ranked by pause hours and by pause share;
  * pause hours grouped by `Task Pause Reason` (bar chart);
  * open pauses right now, longest first, with comment and age;
  * a click jumps to the task.
* Header numbers from the sketch: "Днів в роботі" / "Днів на паузі" for the project, and for
  the selection when one is active.

### Spend

One ledger function `task_spend.get_ledger(tasks)` returns rows
`{task, source, doctype, name, date, amount (company currency), status}`:

| source | rule |
|---|---|
| Purchase Invoice | submitted, `custom_task`, `base_grand_total` |
| Payment Request | counted **only** when it does not reference a Purchase Invoice already in the ledger (advances, direct payments) — otherwise shown as paid/unpaid status of that PI, never added twice |
| Timesheet | `Timesheet Detail.costing_amount` by `task`, submitted |
| Expense Claim | submitted, `task`, `total_sanctioned_amount` |
| Material issue | submitted Stock Entry with `custom_task`, sum of `basic_amount` of issued rows |

`custom_spent` / `custom_spent_total` are denormalised by `doc_events` of those doctypes
(submit/cancel) via the existing `sync_task_and_ancestors` pattern — extend it, don't fork it.
The board reads the denormalised numbers; the drawer reads the ledger.

Aggregations on the page (client-side over loaded nodes, server ledger for the drill-down):

* **Node** — own spend.
* **Branch** — node + descendants (`custom_spent_total`).
* **Visible** — sum of own spend of rows currently shown (filters + collapsed branches respected).
* **Project** — root total.
* **Range** — click node A, Shift+click node B below it: total of every task on the path
  A → B inclusive. Path = tree path when B is a descendant of A; otherwise the `depends_on`
  chain from A to B (shortest). No path → message, no total. The range is highlighted in the
  tree and on the timeline; the footer shows spend, work and pause days for it.

## Server API — `erpnext/projects/page/project_board/project_board.py`

| method | does |
|---|---|
| `get_board(project)` | project header (dates, totals, people) + flat task list via `frappe.get_list` (permission-aware): name, subject, parent_task, lft/rgt, status, dates, DoD counts, pause flag + counters, spend, assignees with `user_image`, depends_on |
| `get_unread(tasks)` | `{task: unread}` for the current user from Document threads (`reference_doctype = Task`); new helper in `employee_chat.py` beside `open_document_thread` |
| `create_task(project, parent_task, subject, exp_start_date, exp_end_date, assignees)` | |
| `update_task(task, values)` | subject, dates, status, assignees |
| `reschedule(task, exp_start_date, exp_end_date)` | drag result; returns stock validation message on refusal |
| `set_dod_item(task, row, done)`, `add_dod_item(task, kind, description)` | |
| `pause_task(task, reason_type, comment)`, `resume_task(task)` | cascade over subtree |
| `get_spend(task, scope, to_task=None)` | ledger rows for node / branch / range A→B |
| `get_bottlenecks(project, task=None, to_task=None)` | ranking, reason groups, open pauses |

Realtime: `frappe.publish_realtime("project_board_update", {project, tasks})` from Task
`on_update` and spend doc events; page refreshes affected rows. Chat unread uses the existing
chat realtime channel.

## Page UI — `erpnext/projects/page/project_board/`

Layout (Jira plan style):

```
[Project ▾] [Search] [Status ▾] [Assignee ▾] [Hide done] | [Spend ☐] [2W 3M 1Y Fit] [+ Task]
 Header: Витрачено 493 299 грн · Днів в роботі 15 · на паузі 5 · Працюють: (●)(●)(●)
┌──────── tree (resizable) ────────┬──────── timeline ─────────────────────────────┐
│ ▾ Розробка нової продукції  [+] │      ██████████████████                         │
│   ▸ Старлінколет  2/3 💬4  ⚠   │         ███████ ◆│today                          │
│     ДЛВ  ✓ (greyed)             │   ░░░░░                                          │
└──────────────────────────────────┴───────────────────────────────────────────────────┘
                                                      Drawer → task detail
```

* **Tree column**: collapse/expand toggle per node (`fa fa-caret-right/down`), state kept in
  `localStorage` per project; "+" icon on hover creates a child; subject, DoD `done/total`,
  unread badge (`fa fa-comment` + count), pause icon, overdue `fa fa-exclamation-triangle`,
  assignee chips. Optional spend column when *Spend* is on.
* **Timeline**: custom DOM renderer (not `frappe-gantt`: it has no tree sync / collapse).
  Day/week/month scales; zoom buttons 2W / 3M / 1Y / Fit. Bars draggable (move) and
  resizable (start / end edges) → `reschedule`; snap to day; revert on refusal with the
  server message. Group bars = span of children; dragging a group shifts **all descendants**
  by the same number of days in one server call (`reschedule` with `shift_subtree=1`, one
  transaction, all-or-nothing). Resizing a group edge is not allowed — the span follows the
  children.
  Dependency arrows from `depends_on`.
* **Today line** across the grid; on load scroll so today is ~⅓ from the left.
* **Holidays** from the company Holiday List shaded as grey columns (tooltip = description).
  Bar labels and the drawer show durations in working days. Dropping a bar so it starts or ends
  on a holiday shows a warning (not blocked).
* **States**: overdue (open, `exp_end_date < today`) → red outline + ⚠ in tree; done and
  ending before today → greyed (opacity), still clickable; paused → hatched bar.
* **Drawer** (click row/bar): subject + status + dates editable; DoD checklist with add
  `Check` / add `Task`; pause / resume with reason and pause history; spend summary +
  `erpnext.DataTable` of ledger rows (links to docs); embedded `ChatView` (same as
  `form_sidebar_chat.js`, `manual_read`); "Open form" link.
* **Spend mode**: column per row (own / branch toggle) and a footer bar
  "Visible: N · Project: N · Branch: N · Range A→B: N"; clicking a number opens the
  ledger for that scope. All amounts in company currency.
* **Pause dialog**: reason (Link `Task Pause Reason`), comment (required); for a group shows
  "N subtasks will be paused too".
* People: `erpnext.entity.user` everywhere; project header lists union of task assignees and
  `Project.users`.
* Entry points: button "Board" on Project form (`doctype_js` file under
  `erpnext/public/js/custom/`), Projects workspace shortcut.
* All strings `__()` + `erpnext/translations/uk.csv`; FA4 icons only.

## Phases

1. **Data + rules**: child DocTypes, custom fields, `task_dod.py` completion engine, pause API,
   `custom_task` on Stock Entry, tests for cascade completion and refusal.
2. **Spend**: ledger + denormalised `custom_spent*`, extend `task_payments` sync, backfill patch
   for existing tasks.
3. **Board read-only**: `get_board`, tree + timeline, collapse, today line, overdue / done /
   paused states, autoscroll, unread badges.
4. **Board editing**: create/edit, drag/resize, drawer with DoD, pause, chat.
5. **Spend + time mode**: columns, footer aggregations, range A→B, ledger drill-down,
   bottleneck panel.
6. Realtime, translations, release note `erpnext/release_notes/vYYYY.MM.DD.md`.

## Decisions

* Range totals: select node A and node B, total over the path between them.
* Dragging a group moves all subtasks.
* Pausing a group pauses the whole subtree; comment is mandatory; work vs pause time tracked
  per task and per subtree for bottleneck analysis.
* Currency: company currency only.
* Work/pause time counts working time only: company default Holiday List (weekly offs,
  holidays, half days) is excluded. Only the default list is used; a year without rows in it
  → warning "not configured" (list is maintained one year ahead).
