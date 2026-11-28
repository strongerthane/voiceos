import copy
import unittest
from unittest.mock import Mock,patch
from desktop_control import DesktopController,desktop_intent


def observation(snapshot='first',controls=None,pid=100):
    return {'ok':True,'snapshot':snapshot,'app':'Fixture','title':'Local test','pid':pid,'foreground':42,'rect':[10,20,800,600],
            'controls':controls or [{'id':'1','name':'Save','role':'Button'},{'id':'2','name':'Next','role':'Button'}]}


class DesktopTests(unittest.TestCase):
    def make(self,results=None):
        transport=Mock()
        transport.request.side_effect=results or [observation(),{'ok':True,'detail':'Executed.'}]
        now=[10.]
        return DesktopController(transport,lambda:now[0]),transport,now

    def test_parse_supported_steps(self):
        for text,action in [('click Save','click'),('focus Search','focus'),('click at 20, 30','point'),('scroll down','scroll'),('press control plus s','key')]:
            with self.subTest(text=text): self.assertEqual(desktop_intent(text)['steps'][0]['action'],action)
        self.assertEqual(desktop_intent('show controls')['kind'],'observe')
        self.assertEqual(desktop_intent('cancel desktop task')['kind'],'cancel')

    def test_reject_arbitrary_shortcuts_and_large_or_numbered_chains(self):
        for text in ('press windows+r','press alt+f4','press ctrl+alt+delete','click Save then click control 2',' then '.join(['click Save']*9)):
            with self.subTest(text=text),self.assertRaises(ValueError): desktop_intent(text)
        self.assertIsNone(desktop_intent('explain how this works'))

    def test_prepare_observes_but_never_executes(self):
        controller,transport,_=self.make()
        result=controller.prepare(desktop_intent('click Save')['steps'],{'foreground':42})
        self.assertEqual(result['ui_action'],'desktop-review')
        self.assertIn('Save',result['review']['target'])
        self.assertEqual(transport.request.call_count,1)
        self.assertEqual(transport.request.call_args.args[0],'desktop_observe')

    def test_review_copy_cannot_retarget_approved_record(self):
        controller,transport,_=self.make()
        result=controller.prepare(desktop_intent('click Save')['steps'])
        result['review']['target']='Delete account'
        controller.approve(result['review']['approval'])
        self.assertEqual(transport.request.call_args.args[1]['target'],'1')

    def test_all_mutations_require_one_use_approval(self):
        for text in ('click Save','focus Save','click at 10,20','press enter','press delete','scroll down'):
            with self.subTest(text=text):
                controller,transport,_=self.make()
                preview=controller.prepare(desktop_intent(text)['steps'])
                self.assertEqual(transport.request.call_count,1)
                controller.approve(preview['review']['approval'])
                self.assertEqual(transport.request.call_count,2)
                with self.assertRaises(ValueError): controller.approve(preview['review']['approval'])
                self.assertEqual(transport.request.call_count,2)

    def test_expired_cancelled_and_superseded_reviews_do_not_act(self):
        controller,transport,now=self.make([observation(),observation('second')])
        first=controller.prepare(desktop_intent('click Save')['steps'])['review']['approval']
        second=controller.prepare(desktop_intent('click Next')['steps'])['review']['approval']
        with self.assertRaises(ValueError): controller.approve(first)
        now[0]+=41
        with self.assertRaises(ValueError): controller.approve(second)
        self.assertTrue(all(call.args[0]=='desktop_observe' for call in transport.request.call_args_list))
        controller,transport,_=self.make()
        token=controller.prepare(desktop_intent('click Save')['steps'])['review']['approval']
        controller.cancel(token)
        with self.assertRaises(ValueError): controller.approve(token)
        self.assertEqual(transport.request.call_count,1)

    def test_ambiguous_control_is_not_picked_arbitrarily(self):
        controller,transport,_=self.make([observation(controls=[{'id':'1','name':'Save','role':'Button'},{'id':'2','name':'Save','role':'Button'}])])
        with self.assertRaisesRegex(ValueError,'unique'): controller.prepare(desktop_intent('click Save')['steps'])
        self.assertEqual(transport.request.call_count,1)

    def test_numbered_control_uses_only_matching_recent_observation(self):
        controller,transport,now=self.make()
        controller.observe({'foreground':42})
        preview=controller.prepare(desktop_intent('click control 2')['steps'],{'foreground':42})
        self.assertIn('Next',preview['review']['target'])
        self.assertEqual(transport.request.call_count,1)
        with self.assertRaisesRegex(ValueError,'Activate'): controller.prepare(desktop_intent('click control 2')['steps'],{'foreground':99})
        now[0]+=41
        with self.assertRaisesRegex(ValueError,'expired'): controller.prepare(desktop_intent('click control 2')['steps'])

    def test_each_workflow_step_observes_fresh_and_requires_review(self):
        controller,transport,_=self.make([observation(),{'ok':True},observation('second',[{'id':'8','name':'Next','role':'Button'}]),{'ok':True}])
        first=controller.prepare(desktop_intent('click Save then click Next')['steps'])
        second=controller.approve(first['review']['approval'])
        self.assertEqual(second['review']['remaining'],0)
        self.assertEqual([call.args[0] for call in transport.request.call_args_list],['desktop_observe','desktop_act','desktop_observe'])
        controller.approve(second['review']['approval'])
        self.assertEqual(transport.request.call_args.args[1]['snapshot'],'second')
        self.assertEqual(transport.request.call_args.args[1]['target'],'8')

    def test_different_app_stops_workflow_and_reports_completed_first_step(self):
        controller,transport,_=self.make([observation(),{'ok':True},observation('other',pid=999)])
        first=controller.prepare(desktop_intent('click Save then click Next')['steps'])
        result=controller.approve(first['review']['approval'])
        self.assertFalse(result['ok'])
        self.assertTrue(result['completed_step'])
        self.assertIn('approved step executed',result['detail'])

    def test_uncertain_action_is_not_retried(self):
        controller,transport,_=self.make([observation(),{'ok':False,'error':'Uncertain outcome'}])
        token=controller.prepare(desktop_intent('click Save')['steps'])['review']['approval']
        with self.assertRaisesRegex(ValueError,'Uncertain'): controller.approve(token)
        with self.assertRaises(ValueError): controller.approve(token)
        self.assertEqual(transport.request.call_count,2)

    def test_coordinates_must_be_inside_the_reviewed_window(self):
        controller,transport,_=self.make()
        # Window-relative (non-screen-pointer) coords outside rect are rejected.
        with self.assertRaisesRegex(ValueError,'outside'): controller.prepare([{'action':'point','x':900,'y':20}],{'foreground':42})
        self.assertEqual(transport.request.call_count,1)
        # Screen pointer mode accepts absolute screen coordinates.
        controller,transport,_=self.make()
        result=controller.prepare(desktop_intent('click at 900, 20')['steps'])
        self.assertTrue(result['review']['screen_pointer'])
        self.assertEqual(result['review']['target'],'Screen coordinate (900, 20)')
        self.assertEqual(transport.request.call_count,1)

    def test_desktop_actions_are_literal_in_dictation_but_explicit_when_addressed(self):
        from assistant import VoiceAssistant
        with patch('assistant.load_ai_config',return_value={'tts':False}): assistant=VoiceAssistant(tts=False)
        assistant._desktop=Mock()
        assistant.router=Mock()
        assistant._desktop.prepare.return_value={'ok':True,'ui_action':'desktop-review'}
        context={'source':'shortcut','editable':True,'token':'fixture','runtime':[1]}
        with patch('focused_input.insert_text',return_value={'ok':True}) as insert:
            assistant.handle('click Send',context=context)
            insert.assert_called_once()
            assistant._desktop.prepare.assert_not_called()
            assistant.handle('VoiceOS click Send',context=context)
        assistant._desktop.prepare.assert_called_once()
        assistant.router.ask.assert_not_called()


if __name__=='__main__': unittest.main()
