"""Workspace action boundaries, persistent reminders and mocked read-only providers."""
from datetime import datetime
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock,patch
from urllib.parse import parse_qs,urlsplit

from workspace_actions import LocalFileIndex,ReminderStore,workspace_intent,parse_reminder,linkedin_url,open_cloud_result
import cloud_search
import gmail_client


class WorkspaceTests(unittest.TestCase):
    def test_reference_commands_are_recognized_without_ai(self):
        self.assertEqual(workspace_intent("Search for last year's tax returns")['source'],'Files')
        self.assertEqual(workspace_intent('find email about project update')['source'],'Gmail')
        self.assertEqual(workspace_intent('search drive for project deck')['source'],'Drive')
        self.assertEqual(workspace_intent('search notion for team notes')['source'],'Notion')
        self.assertEqual(workspace_intent("Can you find that person's LinkedIn?")['kind'],'context_linkedin')

    def test_general_web_search_is_not_hijacked(self):
        self.assertIsNone(workspace_intent('search for fuzzy otters'))
        self.assertIsNone(workspace_intent('open youtube'))

    def test_index_uses_filenames_only_and_skips_secret_and_executable_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ('Tax_Return_2025.pdf','ordinary.txt','secret-tax.txt','tax.exe'):
                (root/name).write_text('private content that must not be read')
            (root/'node_modules').mkdir()
            (root/'node_modules'/'tax.pdf').write_text('ignored')
            index=LocalFileIndex([root])
            index._build()
            with patch.object(Path,'read_text',side_effect=AssertionError('must not read file content')):
                found=index.search('tax returns 2025')
            self.assertEqual([row['title'] for row in found['results']],['Tax_Return_2025.pdf'])

    def test_opening_requires_an_allowed_document_inside_a_search_root(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            path=root/'note.txt'
            path.write_text('hello')
            index=LocalFileIndex([root])
            with patch('workspace_actions.os.startfile',create=True) as start:
                index.open({'path':str(path)})
                start.assert_called_once_with(str(path))
                with self.assertRaises(ValueError):
                    index.open({'path':str(root.parent/'outside.txt')})
                executable=root/'tool.exe'
                executable.write_text('not a real executable')
                with self.assertRaises(ValueError):
                    index.open({'path':str(executable)})

    def test_reminder_relative_time_and_body_are_separate(self):
        now=datetime(2026,10,18,19,0)
        item=parse_reminder('remind me in ten minutes to send Maya one deck',now)
        self.assertEqual(item['text'],'send Maya one deck')
        self.assertEqual(item['due'],now.timestamp()+600)
        self.assertEqual(parse_reminder('remind me to take a break in 2 hours',now)['due'],now.timestamp()+7200)

    def test_missing_time_stays_unscheduled(self):
        item=parse_reminder('remind me to send Maya the deck')
        self.assertIsNone(item['due'])
        self.assertEqual(item['text'],'send Maya the deck')

    def test_absolute_time_validation(self):
        now=datetime(2026,10,18,19,0)
        self.assertEqual(datetime.fromtimestamp(parse_reminder('remind me tomorrow at 9 am to email Alex',now)['due']),datetime(2026,10,19,9,0))
        for text in ('remind me at 29:99 to eat','remind me today at 9 am to eat','remind me in 0 minutes to eat'):
            with self.assertRaises(ValueError):
                parse_reminder(text,now)

    def test_reminders_persist_claim_once_and_recover_overdue_on_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'reminders.sqlite'
            store=ReminderStore(path)
            item=store.add('A harmless notification',time.time()-1)
            self.assertEqual(store.claim_due()['id'],item['id'])
            self.assertIsNone(store.claim_due())
            store.close()
            store=ReminderStore(path)
            self.assertEqual(store.claim_due()['id'],item['id'])
            store.complete(item['id'])
            self.assertEqual(store.list(),[])
            store.close()

    def test_snoozing_and_unscheduled_tasks_do_not_fire_early(self):
        with tempfile.TemporaryDirectory() as folder:
            store=ReminderStore(Path(folder)/'reminders.sqlite')
            item=store.add('task')
            self.assertIsNone(store.claim_due())
            store.schedule(item['id'],time.time()+600)
            self.assertIsNone(store.claim_due())
            store.close()

    def test_selected_person_opens_people_search_not_guessed_profile(self):
        self.assertIn('keywords=Alex+Example',linkedin_url('Alex Example'))
        for value in ('','x '*200):
            with self.assertRaises(ValueError):
                linkedin_url(value)

    def test_untrusted_provider_url_cannot_open(self):
        with patch('webbrowser.open') as browser:
            for url in ('file:///C:/Windows/tool.exe','https://evil.example.com','https://mail.google.com@evil.example.com'):
                with self.assertRaises(ValueError):
                    open_cloud_result({'url':url})
            browser.assert_not_called()
            browser.return_value=True
            open_cloud_result({'url':'https://app.notion.com/p/example'})
            self.assertEqual(browser.call_count,1)

    def test_unconnected_provider_does_not_request_data(self):
        with patch.object(gmail_client,'status',return_value={'connected':True,'gmail_search':False}),patch.object(gmail_client,'_json_request') as request:
            result=cloud_search.search('Gmail','project')
            self.assertEqual(result['results'],[])
            self.assertIn('not connected',result['notice'])
            request.assert_not_called()

    def test_drive_search_quotes_and_limits_query(self):
        account={'connected':True,'drive_search':True,'email':'fixture@example.com'}
        with patch.object(gmail_client,'status',return_value=account),patch.object(gmail_client,'_credentials',return_value=('token','fixture@example.com')) as credentials,patch.object(gmail_client,'_json_request',return_value={'files':[{'id':'fixture','name':'Project deck','mimeType':'application/pdf'}]}) as request:
            found=cloud_search.search('Drive',"project' or trashed = true")
            credentials.assert_called_once_with([gmail_client.DRIVE_SCOPE])
            params=parse_qs(urlsplit(request.call_args.args[0]).query)
            self.assertIn("project\\' or trashed = true",params['q'][0])
            self.assertEqual(params['pageSize'],['12'])
            self.assertEqual(found['results'][0]['title'],'Project deck')

    def test_gmail_search_fetches_only_headers_not_message_bodies(self):
        account={'connected':True,'gmail_search':True,'email':'fixture@example.com'}
        def response(url,_token):
            if 'format=metadata' in url:
                return {'payload':{'headers':[{'name':'Subject','value':'Project update'}]}}
            return {'messages':[{'id':'abc123'}]}
        with patch.object(gmail_client,'status',return_value=account),patch.object(gmail_client,'_credentials',return_value=('token','fixture@example.com')),patch.object(gmail_client,'_json_request',side_effect=response) as request:
            found=cloud_search.search('Gmail','project')
            self.assertEqual(found['results'][0]['title'],'Project update')
            self.assertIn('format=metadata',request.call_args_list[-1].args[0])
            self.assertNotIn('format=full',str(request.call_args_list))

    def test_notion_not_configured_does_not_claim_results(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{'VOICEOS_CONFIG_DIR':folder}):
            result=cloud_search.search('Notion','tax')
            self.assertEqual(result['results'],[])
            self.assertIn('not connected',result['notice'])

    def test_context_and_literal_dictation_are_not_forwarded_to_models(self):
        from assistant import VoiceAssistant
        with patch('assistant.load_ai_config',return_value={'tts':False}),patch('focused_input.insert_text',return_value={'ok':True,'detail':'Inserted'}) as insert:
            assistant=VoiceAssistant(tts=False)
            assistant.router=Mock()
            result=assistant.handle('dictate Hello, World!',context={'editable':True})
            self.assertTrue(result['ok'])
            insert.assert_called_once_with({'editable':True},'Hello, World!')
            assistant.router.ask.assert_not_called()

    def test_unsupported_dictation_never_injects_keys_or_changes_clipboard(self):
        from focused_input import insert_text
        with patch('focused_input._run') as run:
            with self.assertRaises(ValueError):
                insert_text({},'Hello')
            run.assert_not_called()


if __name__=='__main__':
    unittest.main()
