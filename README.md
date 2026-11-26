# YARD testing on Linux and Windows

This repository is where people record hand tests of [YARD](https://github.com/Riso-platform-factory/YARD) on Linux and Windows. These tests check what continuous integration cannot: a person sees the system's own dialogs and notifications and clicks them.

YARD is developed and run by hand on macOS. On Linux and Windows, YARD's runner checks (`tooling/runner-checks/`) build and test it, but nobody has looked at the dialogs and notifications. Each feature below has an issue per system with the cases to run.

## Pending

| Feature | What to run | Linux | Windows |
|---|---|---|---|
| #10 `file-dialogs`: open and save dialogs (`ext.choose_paths`, `ext.choose_new_path`) | `file_dialog_tour` | [#1](../../issues/1) | [#2](../../issues/2) |
| #11 `os-notifications`: notification centre (`ext.show_notification`, `dismiss_notification`, `on_notification_response`) | `notification_tour` | [#1](../../issues/1) | [#2](../../issues/2) |

## How a feature gets here

YARD's workflow (`AGENTS.md`, step 6 of "The steps of one piece of work") adds every new feature as soon as it is committed:

1. The lead runs the application on one system, today macOS.
2. For each other system, the lead opens one issue from the template **Hand test of a feature**, titled `<System>: <slug> (#<n>)`. The issue gives the commit where the feature's test extension is under review, and every case of that extension's README, with what that system should show.
3. The lead adds a row to the table above. The feature's row in YARD's platform roadmap links the issues.
4. A failure found here becomes an issue in YARD, which the workers fix like a review finding.
5. YARD's roadmap says a system was run only when its issue here is closed.

A change that a person does not need to see, because YARD's runner checks already build and test it on every system, gets no issue.

## How to run a feature's cases

A feature's test extension is part of the application only while its part is under review. So run each tour from the commit where it was under review. The part's code at that commit is byte for byte the code now in production.

| Feature | Commit | Variable |
|---|---|---|
| `file-dialogs` | `88c04e5` | `FILE_DIALOG_TOUR` |
| `os-notifications` | `28800b3` | `NOTIFICATION_TOUR` |

Linux (bash):

```sh
git clone https://github.com/Riso-platform-factory/YARD.git && cd YARD
git checkout 28800b3
NOTIFICATION_TOUR=simple cargo run dev
```

Windows (PowerShell):

```powershell
git clone https://github.com/Riso-platform-factory/YARD.git; cd YARD
git checkout 28800b3
$env:NOTIFICATION_TOUR = "simple"; cargo run dev
```

- The system's prerequisites are in the wiki, on [Prerequisites](https://github.com/Riso-platform-factory/YARD/wiki/Prerequisites).
- `cargo run dev` prints the lifecycle trace in the terminal. The diagnostic log is `yard.log`, in the logs folder that the wiki page [Files and Directories](https://github.com/Riso-platform-factory/YARD/wiki/Files-and-Directories) gives.
- Go back with `git checkout main` when you are done.

## How to record a run

In the system's issue:

1. Tick each case that behaved as written.
2. Add a comment with:
   - the system and its version (for example `Ubuntu 24.04, GNOME 46, Wayland` or `Windows 11 24H2`);
   - the commit you ran;
   - for each case: `pass`, or `fail` with what you saw instead.
3. For a failure, attach a screenshot and the trace lines of its group, for example `notification{…}` or `file-dialog{…}`.

A failure becomes an issue in the YARD repository, linked from here. A system's issue is closed when every case is ticked.
