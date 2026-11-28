import unittest
from unittest.mock import Mock,patch

from focused_input import capture_context,insert_text

CONTEXT={'editable':True,'runtime':[1,2],'token':'fixture','source':'shortcut'}


class CrossAppTests(unittest.TestCase):
    def test_requires_target_from_capture_before_any_input(self):
        for context in ({},{'editable':True},{'editable':True,'runtime':[1]}):
            with self.subTest(context=context),patch('focused_input._run') as run:
                with self.assertRaises(ValueError): insert_text(context,'Hello')
                run.assert_not_called()

    def test_rejects_control_keys_and_oversized_input(self):
        for text in ('','\n','hello\tthere','one\rtwo','a\x1bb','x'*10001):
            with self.subTest(text=text[:20]),patch('focused_input._run') as run:
                with self.assertRaises(ValueError): insert_text(CONTEXT,text)
                run.assert_not_called()

    def test_unicode_is_literal_data_not_executable_source(self):
        text='café — 你好 😃 $(Get-Process); "literal"'
        with patch('focused_input._run',return_value={'ok':True,'verified':True,'method':'unicode-batch'}) as run:
            result=insert_text(CONTEXT,text)
            run.assert_called_once_with('insert',{'context':CONTEXT,'text':text})
            self.assertTrue(result['verified'])
            self.assertIn('Nothing was submitted',result['detail'])

    def test_unverified_delivery_is_not_claimed_verified(self):
        with patch('focused_input._run',return_value={'ok':True,'verified':False,'method':'unicode-batch'}):
            result=insert_text(CONTEXT,'Hi')
            self.assertFalse(result['verified'])
            self.assertIn('Check the field',result['detail'])

    def test_failure_is_not_retried(self):
        with patch('focused_input._run',return_value={'ok':False,'error':'Focus changed'}) as run:
            with self.assertRaisesRegex(ValueError,'Focus changed'): insert_text(CONTEXT,'Hello')
            self.assertEqual(run.call_count,1)

    def test_capture_failure_keeps_reason_and_no_editability(self):
        with patch('focused_input._run',return_value={'ok':False,'error':'Password fields are blocked.'}):
            result=capture_context(123)
            self.assertFalse(result['editable'])
            self.assertIn('Password',result['reason'])

    def assistant(self):
        from assistant import VoiceAssistant
        with patch('assistant.load_ai_config',return_value={'tts':False}):
            assistant=VoiceAssistant(tts=False)
        assistant.router=Mock()
        return assistant

    def test_natural_dictation_over_field_never_calls_ai(self):
        assistant=self.assistant()
        with patch('focused_input.insert_text',return_value={'ok':True}) as insert:
            assistant.handle('Hello Maya, the deck is ready.',context=CONTEXT)
            insert.assert_called_once_with(CONTEXT,'Hello Maya, the deck is ready.')
            assistant.router.ask.assert_not_called()

    def test_explicit_dictation_and_replacement_never_parse_text_as_commands(self):
        assistant=self.assistant()
        for phrase in ('dictate open YouTube','insert text send email to a@example.com saying Hi','replace selection with open Notepad'):
            with self.subTest(phrase=phrase),patch('focused_input.insert_text',return_value={'ok':True}) as insert:
                assistant.handle(phrase,context=dict(CONTEXT,selection='selected'))
                insert.assert_called_once()
                assistant.router.ask.assert_not_called()

    def test_command_like_dictation_is_never_executed(self):
        assistant=self.assistant()
        assistant.executor=Mock()
        for text in ('open YouTube','run command echo hello','send email to a@example.com saying Hi','find files tax returns'):
            with self.subTest(text=text),patch('focused_input.insert_text',return_value={'ok':True}) as insert:
                assistant.handle(text,context=CONTEXT)
                insert.assert_called_once_with(CONTEXT,text)
        assistant.executor.execute.assert_not_called()
        assistant.router.ask.assert_not_called()

    def test_explicit_voiceos_prefix_can_run_an_action_in_a_field(self):
        assistant=self.assistant()
        assistant.executor=Mock()
        assistant.executor.execute.return_value={'ok':True,'detail':'Opened YouTube'}
        with patch('focused_input.insert_text') as insert:
            result=assistant.handle('VoiceOS open YouTube',context=CONTEXT)
            self.assertTrue(result['ok'])
            insert.assert_not_called()
        assistant.executor.execute.assert_called_once()

    def test_selected_context_lookup_uses_explicit_name_without_ai(self):
        assistant=self.assistant()
        assistant.executor=Mock()
        context=dict(CONTEXT,selection='Alex Example')
        with patch('webbrowser.open',return_value=True) as open_url,patch('focused_input.insert_text') as insert:
            result=assistant.handle('VoiceOS find this person on LinkedIn',context=context)
            self.assertTrue(result['ok'])
            open_url.assert_called_once_with('https://www.linkedin.com/search/results/people/?keywords=Alex+Example')
            insert.assert_not_called()
        assistant.router.ask.assert_not_called()
        assistant.executor.execute.assert_not_called()

    def test_replacement_needs_selection(self):
        assistant=self.assistant()
        with patch('focused_input.insert_text') as insert:
            result=assistant.handle('replace selection with new words',context=CONTEXT)
            self.assertFalse(result['ok'])
            insert.assert_not_called()

    def test_cancel_inserts_nothing(self):
        assistant=self.assistant()
        with patch('focused_input.insert_text') as insert:
            result=assistant.handle('cancel dictation',context=CONTEXT)
            self.assertTrue(result['ok'])
            insert.assert_not_called()

    def test_failed_target_capture_never_falls_through_to_ai_or_actions(self):
        assistant=self.assistant()
        assistant.executor=Mock()
        context={'source':'shortcut','capture_failed':True,'editable':False,'reason':'Field unavailable.'}
        for text in ('A private draft sentence','open YouTube','run command echo hello'):
            with self.subTest(text=text):
                result=assistant.handle(text,context=context)
                self.assertFalse(result['ok'])
        assistant.router.ask.assert_not_called()
        assistant.executor.execute.assert_not_called()

    def test_ui_does_not_turn_dictated_email_sentence_into_send_review(self):
        from floating_ui import VoiceOSUI
        ui=VoiceOSUI.__new__(VoiceOSUI)
        ui._context_snapshot=dict(CONTEXT)
        ui.ui_state='idle'
        ui.assistant=Mock()
        ui._log_transcript=Mock()
        ui._execute_command=Mock()
        ui._set_state=Mock()
        text='send email to a@example.com about Hello saying Hi'
        ui.handle_command(text)
        ui.assistant.prepare_email.assert_not_called()
        ui._set_state.assert_not_called()
        ui._execute_command.assert_called_once_with(text)

    def test_ui_explicit_voiceos_email_still_requires_review(self):
        from floating_ui import VoiceOSUI
        ui=VoiceOSUI.__new__(VoiceOSUI)
        ui._context_snapshot=dict(CONTEXT)
        ui.ui_state='idle'
        ui.assistant=Mock()
        ui.assistant.prepare_email.return_value={'approval':'fixture'}
        ui._log_transcript=Mock()
        ui._execute_command=Mock()
        ui._set_state=Mock()
        text='VoiceOS send email to a@example.com about Hello saying Hi'
        ui.handle_command(text)
        ui.assistant.prepare_email.assert_called_once_with(text[8:])
        ui._set_state.assert_called_once_with('confirm','Review the action before continuing')
        ui._execute_command.assert_not_called()

    def test_ui_failed_target_cannot_prepare_email_before_safe_routing(self):
        from floating_ui import VoiceOSUI
        ui=VoiceOSUI.__new__(VoiceOSUI)
        ui._context_snapshot={'source':'shortcut','editable':False,'capture_failed':True}
        ui.ui_state='idle'
        ui.assistant=Mock()
        ui._log_transcript=Mock()
        ui._execute_command=Mock()
        ui._set_state=Mock()
        text='send email to a@example.com saying Hi'
        ui.handle_command(text)
        ui.assistant.prepare_email.assert_not_called()
        ui._set_state.assert_not_called()
        ui._execute_command.assert_called_once_with(text)


class InputTransportTests(unittest.TestCase):
    def test_timeout_does_not_restart_or_retry_insertion(self):
        import queue
        from input_worker import InputBridge
        worker=InputBridge()
        process=Mock()
        worker._process=process
        worker._messages=Mock()
        worker._messages.get.side_effect=queue.Empty
        with patch.object(worker,'_start') as start,patch.object(worker,'close') as close:
            result=worker.request('insert',{'text':'fixture'})
        self.assertFalse(result['ok'])
        self.assertIn('Check the field',result['error'])
        start.assert_called_once()
        close.assert_called_once()
        process.stdin.write.assert_called_once()

    def test_broken_pipe_reports_uncertain_without_replaying_text(self):
        from input_worker import InputBridge
        worker=InputBridge()
        process=Mock()
        process.stdin.write.side_effect=BrokenPipeError
        worker._process=process
        with patch.object(worker,'_start'),patch.object(worker,'close'):
            result=worker.request('insert',{'text':'fixture'})
        self.assertFalse(result['ok'])
        process.stdin.write.assert_called_once()


if __name__=='__main__': unittest.main()
