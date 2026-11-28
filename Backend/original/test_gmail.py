"""No live sending/sign-in; exercise approval, privacy and protocol boundaries."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from email import message_from_bytes, policy
from unittest.mock import Mock, patch
from urllib.error import URLError, HTTPError
from urllib.parse import parse_qs, urlsplit

import gmail_client as gmail

ACCOUNT = {'configured':True,'connected':True,'email':'sender@example.com'}
CLIENT = {'client_id':'synthetic.apps.googleusercontent.com','client_secret':'synthetic-secret',
          'auth_uri':'https://accounts.google.com/o/oauth2/auth','token_uri':'https://oauth2.googleapis.com/token'}


class GmailTests(unittest.TestCase):
    def setUp(self):
        self.sender = gmail.GmailSender()

    def prepare(self):
        with patch.object(gmail,'status',return_value=ACCOUNT):
            return self.sender.prepare('recipient@example.com','Résumé & Hi','Hello, World!\nこんにちは')

    def test_missing_connection_never_produces_approval(self):
        with patch.object(gmail,'status',return_value={'connected':False}):
            with self.assertRaisesRegex(gmail.GmailError,'Connect Gmail'):
                self.sender.prepare('to@example.com','Subject','Body')

    def test_invalid_or_multiple_recipients_rejected(self):
        for address in ('bob','a@example.com,b@example.com','a@example.com\r\nBcc: x@example.com',''):
            with self.assertRaises(gmail.GmailError):
                gmail.validate_message(address,'Subject','Body')

    def test_blank_or_header_injecting_content_rejected(self):
        for subject,body in [('', 'Body'),('Good\r\nBcc: x@example.com','Body'),('Good',''),('Good','x'*100001)]:
            with self.assertRaises(gmail.GmailError):
                gmail.validate_message('to@example.com',subject,body)

    def test_approval_binds_exact_preview_and_is_single_use(self):
        preview = self.prepare()
        # Mutating a caller's display dictionary cannot change the stored mail.
        preview['recipient'] = 'changed@example.com'
        with patch.object(gmail,'_credentials',return_value=('synthetic-token','sender@example.com')), patch.object(gmail,'_json_request',return_value={'id':'test-message'}) as request:
            result = self.sender.send_approved(preview['approval'])
            self.assertTrue(result['ok'])
            raw = request.call_args.args[2]['raw']
            message = message_from_bytes(base64.urlsafe_b64decode(raw),policy=policy.default)
            self.assertEqual(message['To'],'recipient@example.com')
            self.assertEqual(message['From'],'sender@example.com')
            self.assertEqual(message['Subject'],'Résumé & Hi')
            self.assertIn('こんにちは',message.get_content())
            with self.assertRaises(gmail.GmailError):
                self.sender.send_approved(preview['approval'])
            self.assertEqual(request.call_count,1)

    def test_unknown_token_and_cancel_cannot_send(self):
        preview = self.prepare()
        self.sender.cancel(preview['approval'])
        with patch.object(gmail,'_credentials') as credentials:
            for token in (preview['approval'],'forged'):
                with self.assertRaises(gmail.GmailError):
                    self.sender.send_approved(token)
            credentials.assert_not_called()

    def test_expired_approval_cannot_send(self):
        with patch.object(gmail.time,'monotonic',return_value=10):
            preview=self.prepare()
        with patch.object(gmail.time,'monotonic',return_value=131), patch.object(gmail,'_credentials') as credentials:
            with self.assertRaises(gmail.GmailError):
                self.sender.send_approved(preview['approval'])
            credentials.assert_not_called()

    def test_changed_account_requires_new_review(self):
        preview=self.prepare()
        with patch.object(gmail,'_credentials',return_value=('token','different@example.com')), patch.object(gmail,'_json_request') as request:
            with self.assertRaises(gmail.GmailError):
                self.sender.send_approved(preview['approval'])
            request.assert_not_called()

    def test_unknown_send_status_never_retries_and_consumes_approval(self):
        preview=self.prepare()
        with patch.object(gmail,'_credentials',return_value=('token','sender@example.com')), patch.object(gmail,'_json_request',side_effect=URLError('synthetic')) as request:
            with self.assertRaisesRegex(gmail.GmailError,'Check Sent'):
                self.sender.send_approved(preview['approval'])
            with self.assertRaises(gmail.GmailError):
                self.sender.send_approved(preview['approval'])
            self.assertEqual(request.call_count,1)

    def test_permission_denied_has_no_success_or_retry(self):
        preview=self.prepare()
        with patch.object(gmail,'_credentials',return_value=('token','sender@example.com')), patch.object(gmail,'_json_request',side_effect=HTTPError('https://gmail.googleapis.com',403,'denied',None,None)):
            with self.assertRaisesRegex(gmail.GmailError,'permission'):
                self.sender.send_approved(preview['approval'])

    def test_latest_preview_invalidates_previous(self):
        first,second=self.prepare(),self.prepare()
        with self.assertRaises(gmail.GmailError):
            self.sender.send_approved(first['approval'])
        self.sender.cancel(second['approval'])

    @unittest.skipUnless(sys.platform=='win32','DPAPI')
    def test_persistent_store_contains_only_ciphertext(self):
        with tempfile.TemporaryDirectory(prefix='VoiceOS-Gmail-test-') as folder, patch.dict(os.environ,{'VOICEOS_CONFIG_DIR':folder}):
            data={'client':CLIENT,'credentials':{'refresh_token':'synthetic-refresh-token'},'email':'sender@example.com'}
            gmail._save(data)
            blob=(Path(folder)/'gmail-account.bin').read_bytes()
            self.assertNotIn(b'synthetic-refresh-token',blob)
            self.assertNotIn(b'synthetic-secret',blob)
            self.assertEqual(gmail._read(),data)
            self.assertEqual(len(list(Path(folder).iterdir())),1)

    def test_client_import_rejects_web_and_foreign_token_hosts(self):
        with tempfile.TemporaryDirectory(prefix='VoiceOS-Gmail-client-') as folder:
            file=Path(folder)/'test.json'
            for data in ({'web':CLIENT},{'installed':dict(CLIENT,token_uri='https://example.com/token')}):
                file.write_text(json.dumps(data))
                with patch.object(gmail,'_save') as save:
                    with self.assertRaises(gmail.GmailError):
                        gmail.import_client(file)
                    save.assert_not_called()

    def test_google_library_generates_state_and_pkce(self):
        from google_auth_oauthlib.flow import InstalledAppFlow
        flow=InstalledAppFlow.from_client_config({'installed':CLIENT},gmail.SCOPES,autogenerate_code_verifier=True)
        flow.redirect_uri='http://127.0.0.1:12345/'
        url,state=flow.authorization_url()
        query=parse_qs(urlsplit(url).query)
        self.assertEqual(query['state'],[state])
        self.assertGreater(len(state),20)
        self.assertEqual(query['code_challenge_method'],['S256'])
        self.assertTrue(query['code_challenge'][0])
        self.assertNotIn('https://www.googleapis.com/auth/gmail.readonly',query['scope'][0])

    def test_connect_uses_loopback_and_persists_verified_account(self):
        credentials=Mock(granted_scopes=gmail.SCOPES,token='synthetic-token')
        credentials.to_json.return_value='{"refresh_token":"synthetic-refresh"}'
        flow=Mock()
        flow.run_local_server.return_value=credentials
        flow.oauth2session.request=Mock()
        data={'client':CLIENT,'revision':'same'}
        with patch('google_auth_oauthlib.flow.InstalledAppFlow.from_client_config',return_value=flow) as create, patch.object(gmail,'_read',return_value=data), patch.object(gmail,'_save') as save, patch.object(gmail,'_json_request',return_value={'email_verified':True,'email':'sender@example.com'}):
            self.assertEqual(gmail.connect(),'sender@example.com')
            self.assertTrue(create.call_args.kwargs['autogenerate_code_verifier'])
            self.assertEqual(flow.run_local_server.call_args.kwargs['bind_addr'],'127.0.0.1')
            self.assertEqual(flow.run_local_server.call_args.kwargs['port'],0)
            self.assertEqual(save.call_args.args[0]['email'],'sender@example.com')

    def test_disconnect_during_consent_cannot_restore_tokens(self):
        credentials=Mock(granted_scopes=gmail.SCOPES,token='token')
        flow=Mock()
        flow.run_local_server.return_value=credentials
        with patch('google_auth_oauthlib.flow.InstalledAppFlow.from_client_config',return_value=flow), patch.object(gmail,'_read',side_effect=[{'client':CLIENT,'revision':'before'},{'client':CLIENT,'revision':'after'}]), patch.object(gmail,'_save') as save, patch.object(gmail,'_json_request',return_value={'email_verified':True,'email':'sender@example.com'}):
            with self.assertRaisesRegex(gmail.GmailError,'settings changed'):
                gmail.connect()
            save.assert_not_called()

    def test_send_intent_preserves_case_and_draft_is_distinct(self):
        from task_actions import IntentParser
        parser=IntentParser(sites={'x':'https://example.com'},apps={'notepad':'notepad'},contacts={})
        intent=parser.parse('Send an email to Alex@example.com about Meeting Tomorrow saying Hello, Alex!')
        self.assertTrue(intent['send_requested'])
        self.assertEqual(intent['subject'],'Meeting Tomorrow')
        self.assertEqual(intent['body'],'Hello, Alex!')
        self.assertFalse(parser.parse('Draft email to Alex@example.com about Test saying Hi')['send_requested'])

    def test_executor_cannot_send_or_silently_open_draft_for_send_intent(self):
        from task_actions import TaskExecutor
        executor=TaskExecutor()
        with patch.object(executor,'_record'),patch('task_actions.os.startfile',create=True) as start,patch('task_actions.webbrowser.open') as browser:
            result=executor.execute({'action':'email','send_requested':True,'address':'recipient@example.com'})
            self.assertFalse(result['ok'])
            self.assertEqual(result['verification'],'NEEDS_CONFIRMATION')
            start.assert_not_called()
            browser.assert_not_called()


if __name__=='__main__':
    unittest.main()
