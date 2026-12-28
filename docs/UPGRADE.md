# Upgrading Stint and recovering sessions

[Home](../README.md) · [Operating guide](GUIDE.md) · [Application overview](OVERVIEW.md#section-20) · [Release checks](ROADMAP.md)

## Restore one removed session

1. Open **Import telemetry → Removed sessions**. This works when the recording list is empty. You can also choose **Removed** above the session list.
2. Check the filename, circuit, car, usable lap count and import time. With four or more sessions, you can filter by recording, car or track.
3. Choose **Restore**. The original session ID, saved analysis, manual exclusions, decisions and answers return together. A comparison that used this run can find it again. Reopen the comparison to check whether its inputs still match.

Stint moves the saved analysis back into the active list. It leaves the original IBT in place. A changed archive requires **Refresh** before retrying. A damaged archive or an existing active file with the same ID blocks restoration. Preserve both copies in that case.

If the original IBT is missing, you can still read the saved notes and results. Use **Attach original recording** in the Telemetry map panel with the exact original. If a retained file fails its integrity check, restore a verified backup in a separate folder. Never replace it with a similarly named recording.

## Back up before an upgrade

Save the brief, condition notes, verdict and any map edits. Finish or cancel investigations. Close the Stint server with **Ctrl+C** and let the terminal return. If you use OneDrive, make sure the source files are available locally. The backup reads every file and may download online-only items.

The [backup utility](../workspace_backup.py) uses Python 3.11 or newer and the standard library. Each backup is a new folder containing a private copy of `data/` and a file inventory with SHA-256 checksums. Allow enough free space for the full folder. Choose a location outside the project, preferably on a separate drive.

**Windows PowerShell** · Run these commands from the newly extracted Stint folder. Set `$oldData` to the previous installation's data directory.

```powershell
$oldData = "C:\Stint-old\data"
$backup = Join-Path $env:USERPROFILE ("Stint backups\before-upgrade-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
python -B workspace_backup.py create "$backup" --source "$oldData"
python -B workspace_backup.py verify "$backup"
```

If the utility is already in your current installation, omit `--source` and its path to copy that installation's `data/`. The same three commands, `create`, `verify` and `restore`, work with local paths on macOS and Linux.

A complete backup includes retained recordings, saved and removed sessions, live journals, reference materials, answers, profiles and local settings. It excludes external telemetry folders, unsaved browser drafts, display preferences in browser storage and sign-in state held outside `data/`. **Backups are unencrypted.** Keep them private and out of source control.

Verification rereads every copied file. It detects missing, extra or changed contents relative to the inventory. It cannot establish that the original inputs were healthy before the copy. The utility refuses linked files or folders, a copy inside its own source and any existing destination. If a file changes during the copy, stop any writers and try again with a new destination.

## Open a verified copy in the new version

1. Keep the old installation and backup intact. Download and extract [the current project](https://github.com/pothamsettivarun/race-engineering-workspace/archive/refs/heads/main.zip) into a new folder. Leave the new server stopped.
2. From the new project folder in the same PowerShell session, restore into a **new** data directory.

```powershell
python -B workspace_backup.py restore "$backup" ".\data"
```

3. Confirm the verified file count. Review any `data/remote-settings.json` before starting. A restore preserves the old remote-access configuration, including the enabled setting and allowed users. For a local-only copy, disable remote access in the old installation before making the backup.
4. Start **Start Stint.cmd**. Open **Import telemetry** to confirm the build number. If Stint reports an older server, close that server and start the new one. Refresh any previously open tabs.
5. Open a familiar recording. Compare the best lap, exclusions and saved notes. Check a known baseline, an older answer and a journal entry. Zoom a chart to confirm that native samples are available. Only use **Preview new analysis** if you want to inspect newer lap rules. Saving an analysis copy keeps the earlier result.
6. Confirm local analysis works before enabling optional AI or remote access. Recheck the current engineer and the control permissions before any simulator test.

If the new installation already has a `data/` directory, restore into another fresh installation. The utility never merges folders. To roll back, close the new server and open the preserved old installation. Back up any newer work separately first.

## Recover live race history

Open **Live → History** and select a saved session. Look for uncovered intervals and check the last confirmed plan and observed stop against your log.

- **Incomplete journal** means one or more event rows could not be read. Healthy events remain available. A new event starts on its own line even when a crash interrupted the previous write. Preserve the original journal, including its partial row.
- **Unreadable session** identifies a damaged checkpoint by the first eight characters of its ID. Preserve the matching `.json` checkpoint and `.jsonl` journal in `data/live-sessions/`. Inspect an earlier verified backup in a separate installation.
- **A new session after a restart** can indicate a new or rewound session, or saved decisions that could not be validated. Verify the current car, fuel, remaining stops and actual black-box selections before giving an engineer control. Pit authorization never survives a restart.

## When a session is missing

- **The recording list is empty.** Check that you started the right installation. Open Removed sessions. A Git checkout has no private data until you restore or import it.
- **The session list shows a notice.** Stint can read a healthy compressed run when its index is missing, unreadable or outdated. Listing the run leaves the files unchanged. The next normal save rebuilds its index.
- **The saved run is unreadable.** Preserve the original folder, recover a known-good backup separately and check the affected session ID. A fresh IBT import creates a different session and cannot recreate lost notes.
- **Backup verification fails.** Keep the failed copy separate. Check the source, available storage and synchronization status. Verify an earlier backup before using it for recovery.
