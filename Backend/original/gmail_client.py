"""User-authorized Gmail sending; no inbox access, model tools or auto retries."""
import base64
import json
import re
import secrets
import threading
import time
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path
import urllib.error
import urllib.request

from secure_store import _crypt
from user_paths import user_dir

SEND_SCOPE = 'https://www.googleapis.com/auth/gmail.send'
SCOPES = [SEND_SCOPE, 'openid', 'email']
READ_SCOPE = 'https://www.googleapis.com/auth/gmail.readonly'
DRIVE_SCOPE = 'https://www.googleapis.com/auth/drive.metadata.readonly'
_store_lock = threading.RLock()
_connect_lock = threading.Lock()


class GmailError(Exception):
    """Safe user-facing error; never include HTTP bodies or tokens."""


def _read():
    path = user_dir() / 'gmail-account.bin'
    if not path.exists():
        return {}
    try:
        return json.loads(_crypt(path.read_bytes(), decrypt=True).decode('utf-8'))
    except Exception:
        raise GmailError('Windows could not unlock Gmail settings. Reconnect Gmail.') from None


def _save(data):
    folder = user_dir()
    folder.mkdir(parents=True, exist_ok=True)
    # Only ciphertext is ever written, including the atomic temporary file.
    encrypted = _crypt(json.dumps(data).encode('utf-8'))
    temporary = folder / ('gmail-' + secrets.token_hex(8) + '.tmp')
    try:
        temporary.write_bytes(encrypted)
        temporary.replace(folder / 'gmail-account.bin')
    finally:
        temporary.unlink(missing_ok=True)


def status():
    with _store_lock:
        data = _read()
        granted=set(data.get('permissions',data.get('credentials',{}).get('scopes',[])))
        return {'configured': bool(data.get('client')), 'connected': bool(data.get('credentials')),
                'email': data.get('email', ''),'gmail_search':READ_SCOPE in granted,'drive_search':DRIVE_SCOPE in granted}


def import_client(filename):
    if Path(filename).stat().st_size > 65536:
        raise GmailError('Choose the small Desktop OAuth JSON downloaded from Google Cloud.')
    try:
        client = json.loads(Path(filename).read_text(encoding='utf-8')).get('installed')
    except (OSError, ValueError):
        raise GmailError('Could not read that Google OAuth JSON file.') from None
    if not isinstance(client, dict) or not re.fullmatch(r'[A-Za-z0-9_-]+\.apps\.googleusercontent\.com', str(client.get('client_id',''))):
        raise GmailError('Use a Google Desktop app OAuth client, not a web client or API key.')
    if client.get('auth_uri') != 'https://accounts.google.com/o/oauth2/auth' and client.get('auth_uri') != 'https://accounts.google.com/o/oauth2/v2/auth':
        raise GmailError('The OAuth authorization address is not Google.')
    if client.get('token_uri') != 'https://oauth2.googleapis.com/token':
        raise GmailError('The OAuth token address is not Google.')
    clean = {key: client[key] for key in ('client_id','client_secret','auth_uri','token_uri') if key in client}
    with _store_lock:
        _save({'client':clean,'revision':secrets.token_hex(16)})


def _json_request(url, token, payload=None):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    headers = {'Authorization':'Bearer ' + token}
    data = None
    if payload is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(payload).encode('utf-8')
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.build_opener(NoRedirect).open(request, timeout=10) as response:
        return json.loads(response.read(65536))


def connect(search_gmail=False,search_drive=False):
    """Explicit user action only. Google handles sign-in in the system browser."""
    if not _connect_lock.acquire(blocking=False):
        raise GmailError('A Gmail connection is already in progress.')
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
        with _store_lock:
            data = _read()
        client = data.get('client')
        if not client:
            raise GmailError('First choose your Google Desktop OAuth JSON file.')
        requested=list(SCOPES)
        if search_gmail:
            requested.append(READ_SCOPE)
        if search_drive:
            requested.append(DRIVE_SCOPE)
        flow = InstalledAppFlow.from_client_config({'installed':client}, requested,
                                                  autogenerate_code_verifier=True)
        original_request = flow.oauth2session.request
        def bounded_request(*args, **kwargs):
            kwargs.setdefault('timeout', 10)
            return original_request(*args, **kwargs)
        flow.oauth2session.request = bounded_request
        credentials = flow.run_local_server(host='127.0.0.1', bind_addr='127.0.0.1', port=0,
            timeout_seconds=120, authorization_prompt_message='',
            success_message='Return to VoiceOS. Sign-in is being verified; no email has been sent.',
            access_type='offline', prompt='consent')
        granted=set(credentials.granted_scopes or credentials.scopes or [])
        if any(scope not in granted for scope in requested if scope.startswith('https://')):
            raise GmailError('Sending permission was not granted. Reconnect and approve Gmail sending.')
        identity = _json_request('https://openidconnect.googleapis.com/v1/userinfo', credentials.token)
        if not identity.get('email_verified') or not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+', str(identity.get('email',''))):
            raise GmailError('Google did not return a verified email address. Reconnect Gmail.')
        with _store_lock:
            # Do not resurrect credentials if the user disconnected/replaced the
            # client while the browser consent flow was open.
            current = _read()
            if current.get('client') != client or current.get('revision') != data.get('revision'):
                raise GmailError('Gmail settings changed during sign-in. Connect again.')
            _save({'client':client,'revision':data.get('revision'), 'permissions':list(granted),'credentials':json.loads(credentials.to_json()),'email':identity['email']})
        return identity['email']
    except GmailError:
        raise
    except ImportError:
        raise GmailError('Install requirements-gmail.txt before connecting Gmail.') from None
    except Exception:
        raise GmailError('Gmail sign-in did not finish. Check the OAuth client, test-user access and consent, then try again.') from None
    finally:
        _connect_lock.release()


def disconnect():
    """Forget the account locally; Google access can also be revoked in Account settings."""
    with _store_lock:
        data = _read()
        _save({'client':data.get('client'),'revision':secrets.token_hex(16)})


def _credentials(required_scopes=None):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    with _store_lock:
        data = _read()
        if not data.get('credentials') or not data.get('email'):
            raise GmailError('Connect Gmail first with Ctrl+G. No email was sent.')
        info = data['credentials']
        required_scopes=required_scopes or [SEND_SCOPE]
        granted=set(data.get('permissions',info.get('scopes',[])))
        if any(scope not in granted for scope in required_scopes):
            raise GmailError('That search permission is not connected. Enable it explicitly in Ctrl+G settings.')
        if info.get('token_uri') != 'https://oauth2.googleapis.com/token':
            raise GmailError('Gmail token settings are invalid. Reconnect Gmail.')
        credentials = Credentials.from_authorized_user_info(info, info.get('scopes') or SCOPES)
        if not credentials.valid:
            try:
                request = Request()
                def bounded_request(*args, **kwargs):
                    kwargs['timeout'] = 10
                    return request(*args, **kwargs)
                credentials.refresh(bounded_request)
            except Exception:
                raise GmailError('Gmail authorization expired or could not refresh. Reconnect; nothing was sent.') from None
            data['credentials'] = json.loads(credentials.to_json())
            _save(data)
        return credentials.token, data['email']


def validate_message(recipient, subject, body):
    if not isinstance(recipient,str) or len(recipient)>254 or not re.fullmatch(r'[^\s@<>,;\r\n]+@[^\s@<>,;\r\n]+\.[^\s@<>,;\r\n]+', recipient):
        raise GmailError('Provide one complete recipient email address or a saved contact.')
    if not isinstance(subject,str) or not subject.strip() or len(subject)>200 or any(c in subject for c in '\r\n\x00'):
        raise GmailError('Provide a subject (up to 200 characters, without line breaks).')
    if not isinstance(body,str) or not body.strip() or len(body.encode('utf-8'))>100000 or '\x00' in body:
        raise GmailError('Provide a message body (up to 100 KB).')
    return {'recipient':recipient, 'subject':subject, 'body':body}


class GmailSender:
    """One-use, short-lived approvals bound to exact recipient, text and account.

    Models/executors never receive this object's approval tokens or a send tool.
    """
    def __init__(self):
        self._pending = {}
        self._lock = threading.Lock()

    def prepare(self, recipient, subject, body):
        message = validate_message(recipient,subject,body)
        account = status()
        if not account['connected']:
            raise GmailError('Connect Gmail first with Ctrl+G. No email was sent.')
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._pending.clear()
            self._pending[token] = (time.monotonic()+120, account['email'], dict(message))
        return dict(message, sender=account['email'], approval=token)

    def cancel(self, approval):
        with self._lock:
            self._pending.pop(approval, None)

    def send_approved(self, approval):
        with self._lock:
            pending = self._pending.pop(approval, None)
        if not pending or time.monotonic()>pending[0]:
            raise GmailError('Approval expired or was already used. Review the email again.')
        token, sender = _credentials()
        if sender != pending[1]:
            raise GmailError('The connected account changed. Review the email again.')
        message = validate_message(**pending[2])
        mime = EmailMessage(policy=SMTP)
        mime['From'], mime['To'], mime['Subject'] = sender, message['recipient'], message['subject']
        mime.set_content(message['body'])
        raw = base64.urlsafe_b64encode(mime.as_bytes()).decode('ascii')
        try:
            result = _json_request('https://gmail.googleapis.com/gmail/v1/users/me/messages/send', token, {'raw':raw})
        except urllib.error.HTTPError as error:
            if error.code in (401,403):
                raise GmailError('Google rejected sending permission. Reconnect Gmail and review again.') from None
            raise GmailError('Gmail did not confirm sending. Check Sent in Gmail before trying again; VoiceOS will not retry automatically.') from None
        except Exception:
            raise GmailError('Sending status is unknown. Check Sent in Gmail before trying again; VoiceOS will not retry automatically.') from None
        if not result.get('id'):
            raise GmailError('Gmail did not confirm sending. Check Sent before trying again.')
        return {'ok':True,'detail':'Email sent through Gmail.','message_id':result['id'],'action':'gmail_send'}
