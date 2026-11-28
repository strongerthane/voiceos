# VoiceOS voice workspace

## Start the updated source app

Close the previous VoiceOS instance with Escape, then run from PowerShell:

```powershell
cd "C:\Users\molag\copilot-worktrees\VoiceOS\strongerthane-ideal-happiness"
.\VoiceOS.cmd
```

This launches the source version. Previously packaged executables have not been rebuilt.

## Use it

- **Alt+V** starts listening globally; press it again to finish the current recording. This is not the hardware Alt key by itself. Another application can reserve this shortcut.
- Click the idle top-edge strip to speak. The Siri-style field reacts to microphone levels; the expanded composer shows listening, transcription, task and result states.
- **Ctrl+F** while VoiceOS has focus opens search. Say “find files tax returns”, “search Gmail for Maya”, “search Drive for launch deck” or “search Notion for project notes”. Select a result before opening it.
- **Ctrl+R** opens all reminders. Say “remind me in 10 minutes to send Maya the deck”. The notification offers Snooze and Done. A reminder without a time needs scheduling; reminders notify only while VoiceOS is running. Overdue items return after restart. Times use the laptop's local clock.
- **Ctrl+G** opens Google connection settings. **Escape** closes the focused VoiceOS surface.
- Select a person's name, press Alt+V, and say “VoiceOS, find this person on LinkedIn.” This opens a people search, not a guessed profile. Selection capture depends on the application's Windows accessibility support.
- **Alt+V over an editable field now defaults to literal dictation.** Say “VoiceOS …” to request an assistant action from inside an editor instead. “Dictate …”, “Replace selection with …” and cancellation are also supported. See [CROSS_APP.md](CROSS_APP.md) for the complete behavior and verification boundaries. Dictation never presses Send or Enter.

## Connect services deliberately

Local search indexes permitted filenames in Documents, Desktop and Downloads (including configured OneDrive equivalents), not their contents or the entire drive. It excludes hidden/dependency folders and obvious secret filenames. Indexing is bounded; the first search may return partial results while it warms up.

Google sending and search require your own Desktop OAuth client and explicit Google consent. See [GMAIL_SETUP.md](GMAIL_SETUP.md). Optional Gmail search requests mailbox read access; Drive search requests file metadata access. Choose only permissions you want. Gmail search displays message headers, not bodies; Drive search uses names and metadata. These permissions do not grant a universal computer-control capability.

For Notion, create a read-only internal integration, share only the pages you want searchable, and save its token using **Connections** with the Notion tab selected. Search matches accessible page titles. Saving a token does not prove it is valid; a real search verifies access.

Google credentials and Notion tokens are encrypted for the current Windows user. Never paste them into chat or commit them to Git. Search results are not forwarded to an AI model. Each outgoing Gmail message still needs full-message review and an explicit send approval.

## Verification — 19 October 2026

66 regression tests passed. A native Windows synthetic-data check verified file results, visible controls, long reminder text and scrolling, scheduling, notification Snooze/Done, and the live listening composer. No real mail was sent, no provider account was authorized, and no private search result was opened by those tests.

Cross-app update: 85 regression tests and 44 production-worker protocol checks passed. Live synthetic-utterance tests exercised actual Alt+V in Notepad and Chrome's local test page, including rich text, Unicode and selection replacement. Final Chrome checks verified consecutive dictation and rejection after focus changes. See [the detailed verification ledger](CROSS_APP.md#verification--19-october-2026) for coverage and remaining limitations.

Not verified: live Gmail/Drive/Notion access, every application, real microphone-to-action latency, or rebuilt portable packages. Source functionality remains limited to implemented adapters.

From `Backend\original`, run:

```powershell
python -X utf8 -m unittest test_beta test_latency test_app_actions test_gmail test_workspace -q
python -X utf8 verify_workspace_ui.py
```

The native check uses temporary data and closes its own windows. It does not stop an existing VoiceOS process.
