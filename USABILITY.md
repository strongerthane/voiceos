# Usability update — 2026-10-20

The latest source keeps the approved neutral-black shell and live Siri waveform while making existing features easier to reach and failures easier to recover from.

## New ways to get around

- Right-click the VoiceOS bar (without dragging) for **Commands**. Right-button dragging still moves the bar.
- **F1** or **Ctrl+K** opens Commands while VoiceOS is focused. Filter by feature name, description or shortcut; choose with arrows and Enter, or Open feature.
- Commands opens the existing Files/cloud-search, Reminders, typed-request, Gmail connection and Last response interfaces. It does not execute arbitrary commands or bypass account consent.
- **F2**, Last response in Commands, or clicking a completed/error bar shows the complete most recent response in a read-only scrollable panel. Nothing is automatically retried.
- The last response is stored in volatile memory by this feature, not a new on-disk history. Error notices stay seven seconds; successful notices stay brief. The compact renderer may shorten text, but the command worker retains the full multiline response for inspection.
- Commands and response inspection are blocked during listening, thinking, execution and protected reviews.

Alt+V remains the global voice shortcut. F1/Ctrl+K/F2 are local VoiceOS shortcuts, not system-wide registrations.

### Multiline-rendering correction

The compact renderer now normalizes only its display copy to a single line before measuring text. Its measurement input is bounded to 4,096 source characters and width fitting uses binary search. Full multiline content remains unchanged for F2. This fixes the reported Pillow `can't measure length of multiline text` callback failure; it does not replace the response with a shortened stored value. The updated suite has 108 passing tests, and a native fixture exercises actual command completion, continuing animation and full-response readback without microphone or account activity.

## Search improvements

- Changing providers clears the old provider's results.
- Starting a search clears stale selection/results and blocks opening until fresh results arrive.
- Duplicate submissions are blocked while a request is pending.
- Down moves from query to results; Ctrl+L selects the query; Ctrl+Enter opens an explicitly selected result once.
- Blank queries explain what to enter. Malformed result lists and non-text status metadata recover visibly, restore controls and allow another search.
- Disabled search fields keep the dark palette instead of flashing white.

## Verification

106 regression tests passed, including the actual command worker preserving a long multiline Unicode response. Synthetic native UI checks passed at the laptop's current scale and genuine 100% scale: filtering and correct feature dispatch, disabled empty launcher, full response readback, provider reset, one pending search, stale-open rejection, one-shot Ctrl+Enter, malformed metadata recovery and a subsequent successful search.

No real microphone, cloud query, account connection, email send or external-app mutation was performed for this update. Captures use synthetic content under `.impeccable/review/usability/`. Launch the source checkout's `VoiceOS.cmd`; older packaged EXEs have not been rebuilt.
