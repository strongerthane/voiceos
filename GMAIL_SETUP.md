# Connect Gmail to VoiceOS

Gmail sending is implemented in the **source app**. It is not connected yet: this laptop currently has no Google Desktop OAuth client or Gmail authorization saved. No real message has been sent or live account tested. Existing portable executables have not been rebuilt.

## One-time Google setup

Use a Google Cloud project you own. Do not paste your Gmail password, refresh token or OAuth JSON into chat or commit them to Git.

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create/select your project.
2. Enable the **Gmail API** for that project.
3. Configure the Google Auth Platform consent screen (branding, audience and contact details). For personal testing, keep the app in Testing and add your own Gmail address as a test user. Follow any organization/account restrictions; do not bypass them.
4. Configure the requested access: `https://www.googleapis.com/auth/gmail.send`, `openid`, and `email`. These let VoiceOS send messages and display the connected sender address; they do not grant inbox reading. Google classifies Gmail sending as sensitive access, so broad public distribution needs the applicable verification process.
5. Create an OAuth client with application type **Desktop app**, then download its JSON. This is an OAuth client, not an API key, service account or Web application client. Keep the downloaded file outside your repository. Do not change its Google authorization/token endpoints.

Google's official [Desktop OAuth instructions](https://developers.google.com/identity/protocols/oauth2/native-app) and [Gmail scope reference](https://developers.google.com/workspace/gmail/api/auth/scopes) explain the requirements. Test-mode authorizations with Gmail scopes can expire after seven days; reconnect when Google requires it. See [refresh-token expiration](https://developers.google.com/identity/protocols/oauth2#expiration).

## Connect in VoiceOS

Close the old running VoiceOS with Esc and reopen `VoiceOS.cmd` from this project. Press **Ctrl+G**, or say **“connect Gmail”**. Choose your Desktop OAuth JSON, then click **Sign in with Google**. Complete Google's consent in your normal browser. Confirm the account shown back in VoiceOS is the one you intend to use.

The Google OAuth library was installed for the current source Python. On another source installation, run this from `Backend\original` first:

```powershell
python -m pip install -r requirements-gmail.txt
```

OAuth state and PKCE are handled by Google's library. The callback listener binds only to IPv4 loopback on an ephemeral port and times out after two minutes. VoiceOS never asks for your Gmail password.

Tokens and client details are encrypted with Windows user-bound DPAPI in `%LOCALAPPDATA%\VoiceOS\gmail-account.bin` (or the configured VoiceOS user-data directory), not plaintext project settings. Disconnect locally forgets saved tokens; it does not revoke Google's grant. Revoke VoiceOS separately in your Google Account's third-party access settings if desired. A sign-in still in progress cannot restore tokens after local disconnect.

## Send versus draft

For example (replace the example address; no test mail is sent automatically):

> Send email to person@example.com about Meeting tomorrow saying Hello, are you free at noon?

The compact bar shows **Send with Gmail → Review email**. Open the full-message review, verify **From, To, subject and entire body**, then explicitly click **Send with Gmail**. Cancel does not send. The recipient must be a full address or a contact you deliberately saved in `voiceos_contacts.json`; VoiceOS does not guess addresses from inbox data or scan unrelated personal projects.

Each approval binds an immutable exact message and sender, expires after two minutes and can be used once. A new preview invalidates the previous one. AI responses and the generic task executor cannot send; they do not receive approval tokens. No model is involved in the direct-send path.

“Draft email …”, “Compose email …” and “Write email …” retain the mail-client draft workflow. “Send email …” is distinct: it cannot silently downgrade to opening a draft while claiming success.

If a network failure leaves sending status uncertain, **check Sent in Gmail before making a new attempt**. VoiceOS consumes the approval before contacting Google and never retries the send request automatically, avoiding silent duplicate sends. Receiving a Gmail message ID means Google accepted the send, not that delivery was guaranteed or the recipient read it. Sending uses the [Gmail messages.send API](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send).

Sending supports one recipient and plain text, not attachments, replies/thread context, bulk campaigns or scheduling. The optional workspace search described below can read message headers after separate consent. Other desktop capabilities remain limited to their implemented adapters; this does not make VoiceOS an unrestricted universal computer operator.

## Optional workspace search

The connection screen now includes two unchecked options: **Enable Gmail search — read mailbox access** and **Enable Drive search — read file metadata**. Check only the access you want, then sign in again and approve Google's additional consent. Basic sending alone still does not grant inbox reading. Drive search also requires the Drive API enabled in your Google Cloud project.

Gmail search requests `https://www.googleapis.com/auth/gmail.readonly`; Drive search requests `https://www.googleapis.com/auth/drive.metadata.readonly`. Gmail search returns headers (subject, sender, date); it does not load message bodies. These are meaningful account permissions, not automatic background access. Real search requires account setup and has not been tested against your live account. See [VOICE_WORKSPACE.md](VOICE_WORKSPACE.md) for shortcuts and current limitations.

## Verification — 18 October 2026

- 49 regression tests passed across beta settings, latency, app actions and Gmail.
- Gmail tests cover encrypted persistence, PKCE/state construction, narrow scopes, endpoint/client validation, consent/disconnect races, exact-message approval binding, invalid recipients/header injection, expired/cancelled/reused approvals, changed accounts, MIME Unicode, permission errors and uncertain sends with no retry.
- Native Windows UI synthetic test passed: unconfigured connection screen, full-message preview, visible actions at current Windows scaling, no default Return-to-send binding, cancellation and duplicate-event suppression. It never opened Google sign-in or sent real mail. Captures are in ignored `artifacts/gmail-ui`; all shown addresses are fixtures.
- Existing assistant dry-run self-test passed. Impeccable detector reported no findings for the three UI files it scanned; the native screens were visually inspected. The connection/review preserves the incumbent charcoal/Segoe UI system, scales to the current display, and reserves footer actions before the scrollable message area.
- Not verified: a real OAuth grant, refresh of a real user's token, live Gmail send/delivery, click-to-delivery latency, public OAuth verification or a rebuilt portable package. Those require the user's Desktop client setup and an explicitly approved real test recipient/message.

Run tests from `Backend\original`:

```powershell
python -X utf8 -m unittest test_beta test_latency test_app_actions test_gmail -q
python -X utf8 verify_gmail_ui.py
```

The UI test uses synthetic accounts and mocked sending, never a live Gmail token. Future Windows builds include the pinned OAuth dependencies and refuse recognized Gmail account/client files in package outputs. Review Google verification and privacy requirements before distributing a Gmail-enabled public release.
