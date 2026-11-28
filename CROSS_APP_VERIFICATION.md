# Cross-app completion audit — 19 October 2026

Scope: broad supported Windows text-entry and selected-context flows, not unrestricted human-equivalent operation or universal application coverage. Approved visual renderer and microphone/TTS/provider integrations are retained.

| Requirement | Current evidence | Result |
| --- | --- | --- |
| One global activation from another app | Actual Alt+V exercised in Notepad and Chrome using the normal `VoiceShortcut` and UI queue; completed target snapshot published before dispatch | Verified |
| Broader native/browser input | Notepad real value-pattern insertion; Chrome local input, textarea, rich editor, accented/CJK bulk Unicode, and replacement observed live | Verified for those surfaces; other apps not claimed |
| Consecutive utterances/caret/spacing | Current-source Chrome empty input plus a second utterance; exact “First sentence. Second sentence.” observed; both results verified | Verified |
| Bind target and reject changes | Current-source gated live same-window focus change rejected; production-worker checks also exercise text, selection, runtime and foreground changes immediately before mutation | Verified |
| Unsupported/protected fields | Dummy password and read-only controls rejected live; provider checks fail closed; recognized terminals/credential surfaces denied in code | Verified for tested controls; no secure/elevated-app takeover attempted |
| Literal text cannot become assistant actions | Unit tests cover command-like dictation, failed capture with no AI fallback, and UI preventing premature Gmail preparation | Verified |
| Explicit selected-context lookup | Integration test sends the supplied selected name to the exact LinkedIn people-search URL; AI routing and text insertion remain unused | Verified with mocked browser opening; no real lookup performed |
| Consequential-action review retained | Existing Gmail regression suite plus current UI tests: explicit “VoiceOS send email…” reaches confirmation; literal draft sentences do not execute | Verified with mocks; no real send attempted |
| No clipboard replacement or automatic submission | Bulk literal Unicode events use zero virtual-key codes; control characters rejected; page's Enter counter stayed at zero in live tests | Verified within tested input paths |
| Safe failure/no replay | One-use 90-second tokens, partial delivery and timeout/broken-pipe tests; no automatic mutation retry | Verified |
| Privacy | Captured target snapshots store hashes/identity, not document values/provider objects; text travels to helper via stdin, not process arguments; literal dictation bypasses AI routing | Verified in code and tests. Existing Google online STT remains unchanged |
| Performance | Final helper warm ping 2 ms; current Chrome field actions 415/396 ms after fixture transcription; initial warmup 1.8 s in one sample | Measured examples, not an end-to-end SLA |
| Backend/approved UI preservation | 85 regression tests pass; diagnostic renderer, audio conversion/transcription fixture, dry-run actions and helper startup pass; no renderer redesign in this work | Verified |
| Reproducibility/instructions | `CROSS_APP.md`, `VOICE_WORKSPACE.md`, README source-update section, normal `VoiceOS.cmd`; diagnostics include helper startup | Complete |

## Commands run

From `Backend\original`:

```powershell
python -X utf8 -m unittest test_beta test_latency test_app_actions test_gmail test_workspace test_cross_app -q
python -X utf8 verify_input_protocol.py
python -X utf8 beta_main.py --diagnose --report ..\..\.impeccable\review\cross-app\diagnostics.json
```

Results: 85 regression tests, 44 Windows protocol checks, all diagnostic checks passed; 9 microphone inputs detected. Diagnostics did not record or upload audio.

Live check runner: `verify_cross_app_live.py`. The normal Alt+V capture/UI/assistant/insertion paths ran with synthetic transcription. Raw local results are in ignored `.impeccable/review/cross-app/history.jsonl`, final gated result in `latest.json`, protocol result in `protocol-check.json`, and non-recording diagnostics in `diagnostics.json`. Screens were inspected through the Windows computer-use tool. Tests never used real provider account actions.

## Remaining boundaries

- This does not guarantee every Windows app/control, support custom canvas editors, bypass accessibility restrictions/UIPI, or operate security/terminal prompts.
- Fields over 20,000 characters and utterances over 10,000 printable characters are rejected. Literal Enter/Tab/control-key injection is not implemented.
- Real spoken microphone-to-action timing, Word/Outlook/Slack/Discord/Google Docs, live cloud account behavior and a second clean laptop were not tested.
- Source app only: older executables were not rebuilt. PyInstaller is not available in the current source Python. No package build, Git push, public release or account mutation was performed.
- The earlier test interruption was honored. The user then approved a deferred end-of-task live check, which completed; the isolated runner was stopped and its local browser tab closed.
