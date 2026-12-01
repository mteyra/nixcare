# Changelog

Full notes for each version are on the [releases page](https://github.com/mteyra/nixcare/releases).

## Unreleased

- Summaries over a day or more on a busy laptop no longer fail with HTTP 503: the summary reader keeps SQLite's temporary sort tables in memory (`PRAGMA temp_store=MEMORY`). Under the service's `ProtectSystem=strict` every directory SQLite would write them to is read-only, so a sort too big for memory failed with "disk I/O error". The 503 now carries SQLite's own message.
- Screen time over long windows is fast again: each browser window is now intersected only with the tab intervals that can overlap it. Walking every tab interval for every window was quadratic, so a day and a half of busy browsing (about 14,000 windows, 17,000 tab events) took 8 s in a test, a large part of the collector's 20 s budget on a slower laptop. Now about 0.25 s, with the same results (tests compare both).
- When the 20 s budget is what stopped a summary, the 503 now says so ("The summary took longer than 20 s; request fewer hours") instead of blaming the database.
- Screen-time labels: `laptop-report --json` now also has `labels` (one flat list where every active second has exactly one label: sites from the new `track.siteLabels` option, `Claude Code` / `<terminal>-shell` for terminals, otherwise the app name) and `hourly` (active seconds per local clock hour).
- The tracking collector and `laptop-report` now live in their own Python files (`modules/laptop_telemetry.py`, `modules/laptop_report.py`) instead of inside `track.nix`, so the tests run the real code and linters check it. Settings reach them as command-line options. No behavior changes.
- Removed unused imports and variables flagged by linting. No behavior changes.
- README: status badges, clearer note on `nix profile install` for older Nix, changelog link.

## [0.2.1](https://github.com/mteyra/nixcare/releases/tag/v0.2.1) — 2026-11-14

Accurate reports and quieter maintenance: correct report windows and activity attribution, and scheduled heavy work now waits when CPU, memory or I/O is busy, retrying every 15 minutes.

## [0.2.0](https://github.com/mteyra/nixcare/releases/tag/v0.2.0) — 2026-11-14

First usable release: a portable `nixcare` CLI for Linux and macOS, opt-in scheduled care through NixOS and Home Manager, isolated update builds that never activate on their own, and conservative cleanup with protected rollback generations.
