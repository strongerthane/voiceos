# Reference-aligned UI update — 2026-10-20

Compared against the user's supplied VoiceOS recordings (October 18). The Siri-style live audio field remains the signature motion; this is not a static waveform image.

| Surface | Before | Updated source |
| --- | --- | --- |
| Listening | 380×108, two lines of instruction | 360×80 with one listening label and live Siri field |
| Workspace | Blue-grey detached shell at y=44 | Neutral-black attached shell at y=0, square upper shoulders and rounded lower corners |
| Search | 480×470, large tabs and title-only list | 420×400, quieter provider tabs, two-line result rows, scrollable full selected details |
| Reminders | 440×450 manager / 440×230 notice | 420×420 manager / 420×220 notice, themed scrollbars |
| Desktop review | 580×480 separate Windows-framed utility | 460×420 shared borderless shell, action/target before long window title |
| Visible controls | 600×500 framed utility | 460×420 shared shell and Siri header |

Aperture renderer sizes are physical pixels; auxiliary sizes are logical starting dimensions that scale with Windows/Tk DPI and cap to screen bounds. The surface uses alpha and color-keyed corners, not backdrop blur. Full-message Gmail review and account-consent utilities remain unchanged and protected.

Close/Escape on a desktop review cancels the pending controller approval. Default Cancel, one-use approval, expiry, scrolling and separate approval for each workflow step remain intact. No microphone, transcription, AI, TTS, Gmail or desktop execution logic changed in this visual pass.

## Verified

- 98 regression tests passed.
- Synthetic native workspace checks passed at the laptop's current scaling and genuine pre-font-initialization 100% scaling: filename search, selected-result mapping with opening mocked, disabled empty state, long reminders, scheduling, snooze/done and the listening composer.
- Synthetic desktop review checks passed at both scales: normal/long Unicode content, visible footer, Cancel focus, shell-close cancellation, disabled expired approval, one-shot dispatch and scrollable control list.
- 55 isolated desktop protocol checks passed. No personal app actions, email sends or real microphone recordings were used for this UI verification.
- Native captures are under `.impeccable/review/workspace/` and `.impeccable/review/desktop/`; `scale-100/` contains the 100% counterparts. Content is synthetic test data.

Launch `VoiceOS.cmd` in this source checkout to see the changes. Previously packaged executables have not been rebuilt.
