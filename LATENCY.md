# VoiceOS latency update — 18 October 2026

Scope: source launched by `VoiceOS.cmd` in this worktree. Existing packaged executables were not rebuilt. UI layout, rendering, confirmation flow and deterministic actions are unchanged.

## Changes

- Speech endpoint silence reduced from 800 ms to 450 ms, saving 350 ms of configured post-speech wait (actual capture is quantized to audio blocks). Calibration and speech threshold are unchanged. To accommodate slower speech, set `speech_pause_seconds` to 0.8 in the existing per-user ai_config.json; accepted range 0.2–1.5 seconds.
- Desktop assistant sends spoken responses through a serialized background worker. Results can appear as soon as execution finishes instead of waiting for an entire spoken response. CLI speech remains synchronous. Only two acknowledgements may queue; if full, an old queued acknowledgement is replaced, not the currently playing response.
- Automatic hard questions with a configured API no longer probe Ollama before contacting the API. Failed API requests check local availability before attempting local generation. Commands/local/cloud mode boundaries are preserved.
- Ollama health results cached for five seconds when up and one second when down, with a 350 ms socket timeout. Failed generation invalidates that cache. HTTP localhost uses the equivalent IPv4 loopback address to avoid Windows DNS/IPv6 fallback; remote/HTTPS URLs are untouched.
- Local requests retain the model for ten minutes, disable optional thinking output and default to 512 generated tokens. Hosted responses also default to 512 tokens. These caps may truncate long answers; `response_tokens` in configuration accepts 64–4096.
- Local generation defaults to a 30-second socket timeout and hosted generation to 45 seconds, replacing 90/120. Configurable via `local_timeout_seconds` and `api_timeout_seconds`, bounded to 2–180 seconds. These are network operation timeouts, not strict end-to-end deadlines. Speech recognition now has an eight-second operation timeout unless a supplied recognizer has an explicit timeout.

No models were downloaded, providers switched, keys copied or credentials changed. This launch path currently uses Windows System.Speech; this update did not add or remove ElevenLabs integration elsewhere.

## Verification

- `python -X utf8 -m unittest test_beta test_latency -v`: 20 tests, including existing settings/microphone/provider tests and new latency tests. Synthetic audio preserves both words across a 256 ms pause while ending sooner than the 800 ms setting.
- Existing `python -X utf8 assistant.py` dry-run self-test passed. No real apps, emails or shell tasks were launched by that self-test.
- Real microphone test: nine input-device entries; captured 4,800 frames at 16 kHz (0.3 seconds), in memory only. The approximately 1,477 ms process-inclusive test duration includes imports, enumeration, stream startup and capture; it is not end-to-end assistant latency.
- Real local llama3.2:3b response completed in approximately 2,586 ms in one short test. This is not a stable benchmark or before/after generation comparison.
- Before IPv4 normalization, one health lookup measured 575 ms; a repeated cached lookup measured 0.005 ms. Hardware, cold starts and OS scheduling affect timings.
- Active overlay started and closed normally in a brief smoke check; initialization measured 484 ms in that run, with background speech enabled.

Not verified: end-to-end timing on a real spoken user command, live Google transcription accuracy, cloud inference (this launcher's cloud provider is unconfigured), an audible TTS quality check, or refreshed portable packages. No claim that every command is now instant.

Restart the source app through `VoiceOS.cmd` to load the changes. A process that was already running still has the previous code.

Ollama request fields follow the [official chat API](https://docs.ollama.com/api/chat).

## Follow-up: action dispatch and no simulated typing

The user clarified that the delay is after clicking Open draft or performing document actions, not normal app opening.

- Email drafts now use Windows' registered mail handler directly (`os.startfile(mailto)`) rather than browser discovery. The existing confirmation remains; email is never sent automatically. This bypasses VoiceOS overhead, not the mail application's own startup time.
- Write/create document commands save plain text directly and pass the completed file to the requested editor. Clipboard changes, focus activation, SendKeys and fixed 1.5/2-second sleeps have been removed. This is not a native DOCX/XLSX generator, and does not modify an unsaved editor buffer.
- New document filenames include a unique suffix and use exclusive creation. Existing files are not silently overwritten. On editor-launch failure, the saved content remains and the action reports failure with its location. Updating a specific existing file is not implemented by this change; it needs an explicit target and safe replacement semantics rather than guessing.
- Known website aliases/explicit URLs resolve before fuzzy application discovery. Discovery is now shared across lookups, thread-protected and cached for five minutes. Parsing a compound command no longer creates a documents folder.
- App launches use Windows shell dispatch directly, not interpolated command-shell text. Dry-run compound actions cannot write or launch anything.
- Action results include `action_ms` measured through action recording, separate from audio capture, transcription, UI rendering and application startup. No sensitive content is included in that timing field.

Final verification: 32 tests across `test_beta`, `test_latency` and `test_app_actions` passed. Direct Unicode file writes, unique filenames, failed-open preservation, direct mailto dispatch, no discovery for known sites and no side effects in dry-run mode are covered. Mail dispatch was mocked: no real email draft was opened or sent during tests. The requested editor's real document-opening time and end-to-end click-to-draft time have not been measured. Restart the running source app to load this follow-up; no existing process was forcibly stopped and no packaged executable was rebuilt.
