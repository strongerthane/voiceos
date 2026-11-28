"""UI dispatch tests without starting the microphone, accounts or windows."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch
from command_center import matching_commands
from floating_ui import VoiceOSUI

class UsabilityTests(unittest.TestCase):
    def test_feature_filter_accepts_names_descriptions_and_shortcuts(self):
        self.assertEqual(len(matching_commands('')),5)
        self.assertEqual(matching_commands('EMAIL')[0][3],'_show_gmail_connection')
        self.assertEqual(matching_commands('files')[0][3],'_show_search')
        self.assertEqual(matching_commands('Ctrl+R')[0][3],'_show_reminders')
        self.assertEqual(matching_commands('不存在'),[])

    def test_command_center_never_interrupts_protected_or_busy_work(self):
        with patch('command_center.command_center') as show:
            for state in ['confirm','desktop_review','executing','listening','thinking']:
                ui=SimpleNamespace(ui_state=state)
                VoiceOSUI._show_commands(ui)
            show.assert_not_called()
            VoiceOSUI._show_commands(SimpleNamespace(ui_state='idle'))
            show.assert_called_once()

    def test_response_details_never_interrupts_protected_work(self):
        with patch('command_center.response_details') as show:
            for state in ['confirm','desktop_review','executing','listening','thinking']:
                VoiceOSUI._show_last_response(SimpleNamespace(ui_state=state))
            show.assert_not_called()

    def test_errors_remain_readable_and_full_message_is_retained(self):
        ui=SimpleNamespace(_set_state=Mock(),_schedule_collapse=Mock())
        text='Long error — café 你好 '+('context '*100)
        VoiceOSUI.show_status_card(ui,text,'error')
        self.assertEqual(ui._last_result,{'message':text,'kind':'error'})
        ui._schedule_collapse.assert_called_once_with(7000)

    def test_success_stays_brief(self):
        ui=SimpleNamespace(_set_state=Mock(),_schedule_collapse=Mock())
        VoiceOSUI.show_status_card(ui,'Done','success')
        ui._schedule_collapse.assert_called_once_with(2500)

    def test_actual_worker_retains_complete_multiline_unicode_response(self):
        detail='Full response — café 你好\n\n'+('Recovery details. '*150)
        ui=SimpleNamespace(root=SimpleNamespace(after=lambda _,callback:callback()),
                           assistant=SimpleNamespace(handle=Mock(return_value={'ok':True,'detail':detail})),
                           _context_snapshot={},_set_state=Mock(),_show_command_result=Mock())
        VoiceOSUI._command_worker(ui,'fixture only')
        ui._show_command_result.assert_called_once_with(True,detail)

    def test_typing_cannot_replace_protected_review(self):
        for state in ['confirm','desktop_review','executing','listening']:
            ui=SimpleNamespace(ui_state=state,_set_state=Mock())
            self.assertEqual(VoiceOSUI._show_text_command(ui),'break')
            ui._set_state.assert_not_called()

    def test_right_click_opens_commands_but_drag_does_not(self):
        ui=SimpleNamespace(_right_start=(100,100),_show_commands=Mock())
        VoiceOSUI._right_release(ui,SimpleNamespace(x_root=101,y_root=101))
        ui._show_commands.assert_called_once()
        ui._show_commands.reset_mock()
        VoiceOSUI._right_release(ui,SimpleNamespace(x_root=150,y_root=120))
        ui._show_commands.assert_not_called()

if __name__=='__main__': unittest.main()
