# Cross-app desktop controls (source build)

VoiceOS now supports both focused-field dictation and reviewed Windows desktop actions. This is broader app compatibility, not a promise to automate every application or every task.

## Use it

Activate the app you want to control, then press **Alt+V**.

- In an editable field, ordinary speech is literal dictation. Say **VoiceOS** before a command to leave dictation mode.
- “VoiceOS show controls” lists locally observed, named controls. Activate the target app again before the next shortcut.
- “VoiceOS click Save” reviews a uniquely matching visible control.
- “VoiceOS click control 3” uses a recent numbered observation (40-second limit).
- “VoiceOS focus Search”, “VoiceOS scroll down”, “VoiceOS press tab”, “VoiceOS press control plus s”.
- “VoiceOS click at 300, 200” uses physical pixels relative to the target window's top-left, not the screen.
- “VoiceOS click File then click Save” prepares up to eight steps. Each step requires its own approval and fresh observation. Numbered controls cannot be chained.

Review the app, window, action and target before selecting **Approve this step**. Cancel is the default keyboard focus; Escape cancels. Approval expires after 40 seconds and can be used once. A key or click may send, delete or publish, so do not approve without inspecting the target app. Cancelling a workflow does not undo prior approved steps.

Supported keys: Tab, Shift+Tab, Escape, Enter, Space, Backspace, Delete, arrows, Home, End, Page Up/Down, Ctrl+A/S/Z/Y/F/L/N/O/W/Tab, Alt+Left/Right. Arbitrary or Windows/system key sequences are not supported. Existing Gmail connection and email-specific review remain separate.

## Compatibility and safeguards

Named actions use Windows accessibility controls, not per-app scripts. Buttons, menus, tabs, links, checkboxes and other supported controls must be exposed by the app. Ambiguous names are rejected; use the numbered list instead. Coordinate clicks cover some unnamed controls but require accurate coordinates and review. Hidden/custom canvas controls may still need manual operation. Elevated apps cannot necessarily be controlled from a normal user process.

Dictation now admits writable accessible combo/custom controls as well as edit/document fields and fingerprints fields up to 200,000 characters. It still requires an accessible, verifiably writable field; this is not blind typing into arbitrary canvases. One utterance remains limited to 10,000 printable characters.

Window identity, process lifetime, title, geometry, control identity and focus are checked again before execution. Unexpected focus, password/security/terminal surfaces and held modifiers are rejected. The helper does not elevate privileges, read password values, send screen content to an AI, submit dictation, or automatically retry uncertain actions. Accessibility labels stay local. A successful action acknowledgement means Windows accepted that step, not that the whole task succeeded.

Observation is bounded (220 nodes / roughly 1.6 seconds, subject to provider responsiveness); not every control in a large app will be listed. The helper times out rather than trying another action. Workflows stop when a new app/process appears; start a fresh request for that app.

## Verification, 2026-10-19

- 98 automated regression tests passed, including 13 desktop grammar/controller/assistant tests.
- 44 dictation-native protocol checks and 55 new desktop-native protocol checks passed. OS input boundaries were mocked in these checks; they do not prove live app compatibility.
- Synthetic native review UI passed: Unicode/long content, visible footer, Cancel focus, expired approval disabled, one-shot dispatch, scrollable 100-control list.
- Previous live dictation checks covered Notepad and Chrome, including consecutive insertion and rejecting changed focus. These precede the new desktop layer.
- Live Chrome check on an isolated localhost fixture: Alt+V resolved the named Test action button; expired review executed nothing; a fresh approved click incremented its counter exactly once. Approved scrolling moved the page and the following Tab step received a separate fresh review. Tab navigation's end focus was inconclusive, so it is not counted as passed. The temporary tab and test process were closed; personal documents/accounts were not operated. Voice transcription was synthetic, not microphone audio.
- Word, Slack, Discord, Google Docs, arbitrary canvases and elevated applications remain unverified. No new microphone/transcription latency measurement was performed.
- Source updated; older packaged executables have not been rebuilt.

Run checks from `Backend\original`:

```powershell
python -X utf8 -m unittest test_beta test_latency test_app_actions test_gmail test_workspace test_cross_app test_desktop -q
python -X utf8 verify_input_protocol.py
python -X utf8 verify_desktop_protocol.py
python -X utf8 verify_desktop_ui.py
```

Launch the updated source using `VoiceOS.cmd` in this project root, or `python -X utf8 .\Backend\original\ui_engine_final.py` from this root. Do not use an older EXE to test these changes.
