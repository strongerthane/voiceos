"""Compact preview regression: full responses may contain many lines."""
import os
import unittest
from unittest.mock import patch
from aperture_renderer import ApertureRenderer

@unittest.skipUnless(os.name=='nt','Uses the installed Windows Segoe UI font')
class RendererRegressionTests(unittest.TestCase):
    def test_multiline_messages_render_in_result_and_error_states(self):
        renderer=ApertureRenderer()
        message='First line\nSecond line — café 你好\r\nThird\tline'
        for state in ['complete','error','thinking','executing','listening','confirm']:
            with self.subTest(state=state):
                frame=renderer.render(380,262,state,message=message,request=message,
                                      recipient=message,subject=message,body=message)
                self.assertEqual(frame.size,(380,262))

    def test_compact_text_is_single_line_and_bounded_without_mutating_source(self):
        from PIL import Image,ImageDraw
        renderer=ApertureRenderer()
        image=Image.new('RGBA',(1080,288))
        raw='Heading\n'+('Long line — café 你好\n'*10000)
        measured=[]
        original=ImageDraw.ImageDraw.textlength
        def measure(pen,text,*args,**kwargs):
            self.assertTrue('\n' not in text,'measurement must be single-line')
            self.assertTrue('\r' not in text,'measurement must not contain carriage returns')
            self.assertLessEqual(len(text),4097)
            measured.append(text)
            return original(pen,text,*args,**kwargs)
        with patch.object(ImageDraw.ImageDraw,'textlength',measure):
            renderer._text(image,(24,75),raw,max_width=312)
        self.assertLess(len(measured),20)
        self.assertTrue(raw.startswith('Heading\nLong line'))
        self.assertEqual(raw.count('\n'),10001)

if __name__=='__main__': unittest.main()
