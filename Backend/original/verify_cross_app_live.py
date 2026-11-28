"""User-visible, isolated cross-app test session. Alt+V uses a fixture utterance.

Run this instead of the regular app while checking Notepad and the local page.
No real microphone, AI call, account connection or message submission is used.
"""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import json
import os
import tempfile
import threading
import time
from unittest.mock import patch

from assistant import VoiceAssistant
from floating_ui import VoiceOSUI

OUTPUT=Path(__file__).resolve().parents[2]/'.impeccable/review/cross-app'
PAGE='''<!doctype html><meta charset="utf-8"><title>VoiceOS local input check</title>
<style>body{font:18px Segoe UI;background:#f4f5f8;color:#17202e;max-width:780px;margin:32px auto}label{display:block;margin:20px 0 6px}input,textarea,[contenteditable]{font:20px Segoe UI;box-sizing:border-box;width:100%;padding:14px;border:1px solid #9aa6b8;background:white}textarea,[contenteditable]{min-height:110px}small{color:#506078}</style>
<h1>VoiceOS local input check</h1><p>Synthetic test fields only. Nothing is submitted or sent to a service.</p>
<button id="action" onclick="this.textContent='Test action';document.querySelector('#clicks').textContent='Approved clicks: '+(++clicks)">Test action</button>
<p id="clicks">Approved clicks: 0</p><p id="scroll">Scroll position: 0</p><p id="focus">Focused: none</p>
<label for="plain">Single-line input</label><input id="plain" aria-label="Single-line input">
<label for="multi">Multiline editor</label><textarea id="multi" aria-label="Multiline editor"></textarea>
<label for="rich">Rich editor</label><div id="rich" contenteditable="true" role="textbox" aria-label="Rich editor"></div>
<label for="readonly">Read-only control</label><input id="readonly" readonly value="This fixture must stay unchanged">
<label for="password">Dummy protected control</label><input id="password" type="password" aria-label="Dummy protected control">
<p id="events">Submit keys: 0</p><small>Alt+V triggers the fixture utterance in the separate VoiceOS test process.</small>
<div style="height:1000px">Synthetic scroll area</div>
<script>let n=0,clicks=0;document.addEventListener('keydown',e=>{if(e.key==='Enter'){document.querySelector('#events').textContent='Submit keys: '+(++n)}});document.addEventListener('focusin',e=>{document.querySelector('#focus').textContent='Focused: '+(e.target.id||e.target.tagName)});window.addEventListener('scroll',()=>document.querySelector('#scroll').textContent='Scroll position: '+Math.round(scrollY));</script>'''


def main():
    OUTPUT.mkdir(parents=True,exist_ok=True)
    control=OUTPUT/'case.json'
    if not control.exists():
        control.write_text(json.dumps({'text':'dictate VoiceOS test — café 123','delay':0.2}),encoding='utf-8')
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body=PAGE.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self,*args):
            pass
    server=ThreadingHTTPServer(('127.0.0.1',8767),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    with tempfile.TemporaryDirectory(prefix='VoiceOS-live-test-') as folder,patch.dict(os.environ,{'VOICEOS_CONFIG_DIR':folder}),patch('assistant.load_ai_config',return_value={'tts':False}):
        class RecordingAssistant(VoiceAssistant):
            def handle(self,text,*,context=None):
                start=time.perf_counter()
                result=super().handle(text,context=context)
                record={'text':text,'app':(context or {}).get('app'), 'kind':(context or {}).get('kind'),
                        'editable':(context or {}).get('editable'),'capture_reason':(context or {}).get('reason'),
                        'result':result,'action_ms':round((time.perf_counter()-start)*1000,1)}
                record['case_id']=json.loads(control.read_text(encoding='utf-8')).get('case_id','ungated')
                (OUTPUT/'latest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
                with (OUTPUT/'history.jsonl').open('a',encoding='utf-8') as stream:
                    stream.write(json.dumps(record,ensure_ascii=False)+'\n')
                return result
        assistant=RecordingAssistant(tts=False)
        def no_ai(*args,**kwargs):
            raise AssertionError('A fixture dictation must never call an AI model.')
        assistant.router.ask=no_ai
        ui=VoiceOSUI({'window_title':'VoiceOS cross-app test'})
        def fixture_utterance():
            case=json.loads(control.read_text(encoding='utf-8'))
            if case.get('wait_for_release'):
                deadline=time.monotonic()+60
                release=OUTPUT/'release.txt'
                while not ui._closing and time.monotonic()<deadline:
                    if release.exists() and release.read_text(encoding='utf-8').strip()==case.get('case_id'):
                        break
                    time.sleep(.05)
                else:
                    ui.root.after(0,lambda:ui.show_status_card('Fixture release timed out. Nothing inserted.','error'))
                    return
            time.sleep(min(5,max(0,float(case.get('delay',.2)))))
            ui.root.after(0,lambda:ui.handle_command(case['text']))
        ui._mic_worker=fixture_utterance
        ui.attach_assistant(assistant)
        ui.root.after(1800000,ui.root.destroy)
        print('Cross-app test ready: http://127.0.0.1:8767/ · Alt+V uses .impeccable/review/cross-app/case.json',flush=True)
        ui.root.mainloop()
        if assistant._reminders:
            assistant._reminders.close()
    server.shutdown()


if __name__=='__main__':
    main()
