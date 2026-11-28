# Cross-app voice input

This update is in the source app. Older ZIP/executable releases do not contain it.

## Start and dictate

Close other VoiceOS instances, open `VoiceOS.cmd` in this project, and allow a few seconds for the Windows input helper to warm up.

1. Click the actual text field in the app you want to write in.
2. Press **Alt+V**, speak, then pause. Press Alt+V again to finish capture sooner.
3. Keep the same field and selection focused until insertion finishes.
4. Review the text. VoiceOS does not press Enter, Send, Save or Publish for dictation.

When Alt+V starts over a supported editable field, ordinary speech is **literal dictation**, not an assistant command. Even “open YouTube” or “send email…” is inserted as text in this mode. To request an action instead, address the assistant explicitly: **“VoiceOS, open YouTube”**, **“VoiceOS, find files tax returns”**, or **“VoiceOS, remind me in 10 minutes to take a break.”** Without an editable target, the existing assistant command flow remains available.

Useful phrases:

- **“Dictate …”** or **“Insert text …”** explicitly requests literal text insertion.
- Select text first, then say **“Replace selection with …”**.
- **“Cancel dictation”** or **“Never mind”** inserts nothing. To write those words literally, say “dictate never mind.”
- To look up a selected name, say **“VoiceOS, find this person on LinkedIn.”** This opens a people search rather than guessing an identity.

The existing Gmail workflow still requires explicit full-message review and Send approval. Dictating into a mail or chat editor does not authorize sending. Destination apps may independently autosave/sync text you enter.

## How insertion works

VoiceOS captures the focused field once on activation, rather than continuously reading the screen. A warm Windows accessibility helper avoids launching a new process on each utterance. It binds a one-use target token to the foreground window, field identity, text fingerprint and selection. Tokens expire after 90 seconds. Saved target snapshots contain hashes and identity, not full document contents or provider objects.

Empty fields can use their direct value interface; other editors receive one bulk Unicode input batch at their existing caret. There is no per-character animation, clipboard replacement, Ctrl+V operation, model-generated keyboard sequence or automatic submission. Microphone capture and transcription remain the existing sounddevice/SpeechRecognition pipeline. Speech recognition uses Google's online service even when the AI answer tier is local; literal dictation is not sent to an AI model.

The helper rechecks the target before insertion. Changed focus, text, selection, disabled/read-only controls, password fields and recognized terminal/credential surfaces are rejected. If target capture fails, ordinary speech is not silently rerouted to an AI or action executor; explicitly address “VoiceOS” to request an assistant command instead. On partial or uncertain input, inspect the field before retrying—VoiceOS never automatically replays a failed insertion. A result that says input was delivered but asks you to check the field is not a verified read-back.

## Supported scope and limitations

The implemented paths target standard Windows editable controls and browser text inputs, textareas and accessible rich editors, plus combo/custom controls that expose writable accessibility patterns. They are not universal app automation. Custom canvas editors, inaccessible controls and some editors may not expose usable accessibility information. Fields over 200,000 characters are currently rejected; each utterance is limited to 10,000 printable characters. Control characters and paragraph/Tab/Enter injection are not supported in dictation. Separate [reviewed desktop commands](DESKTOP_CONTROL.md) support a bounded navigation-key list. Secure desktops and administrator-only targets remain unsupported; do not run VoiceOS as administrator to bypass a blocked app.

Only one instance can normally own Alt+V. A conflict now produces a status message instead of silently disabling the shortcut. Close the other instance or conflicting app and relaunch. Clicking the notch still starts the normal command workflow, but focused-field dictation should be activated with Alt+V so the intended app is captured before the overlay.

## Verification — 19 October 2026

- **85 regression tests passed**, including literal routing, command-like dictation, explicit selected-name lookup without AI, protected email confirmation, failed-target capture without AI fallback or premature email preparation, failed-input handling and no automatic retry.
- **44 Windows protocol checks passed** using the production worker functions with synthetic field providers. These cover caret-end selection, consecutive-utterance spacing, punctuation, replacement, focus/text/selection changes, expiry, one-use tokens, held modifiers, partial input and the native x64 Unicode INPUT structure. They do not control an open app.
- Earlier live checks exercised the real Alt+V shortcut with synthetic transcriptions: Notepad insertion; Chrome local-page single-line input, textarea and rich editor insertion; CJK/accented Unicode; and selected-text replacement. The dummy password and read-only controls were rejected, and the page's submission-key counter stayed at zero.
- In those earlier live checks, Notepad insertion was verified at 74 ms after transcription; rich-editor replacement at 267 ms. These are individual samples, not microphone-to-action benchmarks or a guaranteed SLA. Some Chromium value updates settled asynchronously and were correctly reported as unverified delivery at that time.
- Final live check on the current source passed in Chrome: an empty input received “First sentence.” through its value interface, then natural dictation appended “Second sentence.” through bulk Unicode input. The exact combined text was visually checked; both actions returned verified read-back (415 ms and 396 ms after fixture transcription, respectively).
- The final focus-change check used a release gate: Alt+V captured an empty textarea, focus moved to the separate rich editor, then the fixture utterance was released. VoiceOS returned “The field, text or selection changed. Nothing was inserted.” Both fields remained empty. An earlier ungated attempt inserted before the tool moved focus; that was a timing miss in the test, not evidence of guard failure. The gated result is recorded under case ID `final-focus-20261019`.
- The isolated test process was stopped and its temporary browser tab closed. No Word, Outlook, Slack, Discord, Google Docs or clean second-laptop verification has been performed. No live account was connected and no real message was sent. Real microphone-to-action latency remains unmeasured.

Run checks from `Backend\original`:

```powershell
python -X utf8 -m unittest test_beta test_latency test_app_actions test_gmail test_workspace test_cross_app -q
python -X utf8 verify_input_protocol.py
```

`verify_cross_app_live.py` is a separate, explicit test session. It replaces microphone transcription with fixture text, binds Alt+V and serves only a localhost synthetic test page. Do not leave it running for everyday use. Its temporary test controls and results live in ignored `.impeccable/review/cross-app`; the normal launcher does not enable this mode.
