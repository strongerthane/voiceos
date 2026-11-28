"""Deterministic latency regressions; no real actions, keys or model calls."""
import inspect
import json
import threading
import time
import unittest
from unittest.mock import Mock, patch

import ai_router
import voice_io


class LatencyTests(unittest.TestCase):
    def test_localhost_avoids_name_resolution_but_remote_urls_stay_unchanged(self):
        self.assertEqual(ai_router.OllamaClient({'ollama_url':'http://localhost:11434'}).url, 'http://127.0.0.1:11434')
        self.assertEqual(ai_router.OllamaClient({'ollama_url':'http://my-server:11434'}).url, 'http://my-server:11434')

    def test_hard_cloud_request_skips_local_probe(self):
        local, remote = Mock(), Mock()
        local.cfg = {'ai_mode': 'automatic'}
        remote.is_configured = True
        remote.generate.return_value = 'Explanation'
        result = ai_router.HybridRouter(local, remote).ask('Explain how this works?')
        self.assertEqual(result['source'], 'api')
        local.is_available.assert_not_called()
        self.assertIsNone(result['decision']['ollama_up'])

    def test_local_health_is_cached_then_expires(self):
        client = ai_router.OllamaClient({'ollama_url': 'http://127.0.0.1:11434'})
        response = Mock(status=200)
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch.object(ai_router.time, 'monotonic', return_value=10) as clock, patch.object(ai_router.urllib.request, 'urlopen', return_value=response) as http:
            self.assertTrue(client.is_available())
            self.assertTrue(client.is_available())
            self.assertEqual(http.call_count, 1)
            self.assertEqual(http.call_args.kwargs['timeout'], 0.35)
            clock.return_value = 16
            self.assertTrue(client.is_available())
            self.assertEqual(http.call_count, 2)

    def test_cloud_failure_does_not_generate_against_dead_local(self):
        local, remote, parser = Mock(), Mock(), Mock()
        local.cfg = {'ai_mode': 'automatic'}
        local.is_available.return_value = False
        remote.is_configured = True
        remote.generate.side_effect = TimeoutError('synthetic failure')
        parser.answer.return_value = 'Offline'
        result = ai_router.HybridRouter(local, remote, parser).ask('Explain why?')
        self.assertEqual(result['source'], 'offline')
        local.generate.assert_not_called()

    def test_local_request_limits_tokens_and_retains_warm_model(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b'{"message":{"content":"Hello"}}'
        with patch.object(ai_router.urllib.request, 'urlopen', return_value=response) as http:
            self.assertEqual(ai_router.OllamaClient({'ollama_model': 'test'}).generate('Hi'), 'Hello')
            payload = json.loads(http.call_args.args[0].data)
            self.assertEqual(payload['keep_alive'], '10m')
            self.assertEqual(payload['options']['num_predict'], 512)
            self.assertFalse(payload['think'])
            self.assertEqual(http.call_args.kwargs['timeout'], 30)

    def test_cloud_request_has_bounded_generation_and_timeout(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b'{"choices":[{"message":{"content":"Hello"}}]}'
        with patch.object(ai_router.urllib.request, 'urlopen', return_value=response) as http:
            client = ai_router.OpenAICompatClient({'api_base_url':'https://example.invalid/v1','api_model':'test','api_key':'synthetic'})
            self.assertEqual(client.generate('Hi'), 'Hello')
            self.assertEqual(json.loads(http.call_args.args[0].data)['max_tokens'], 512)
            self.assertEqual(http.call_args.kwargs['timeout'], 45)

    def test_invalid_numeric_settings_cannot_create_unbounded_requests(self):
        for value in ('broken', float('inf'), float('nan'), None):
            self.assertEqual(ai_router._bounded_number({'x':value}, 'x', 30, 2, 180), 30)

    def test_endpoint_default_is_450ms_and_passes_to_capture(self):
        self.assertEqual(inspect.signature(voice_io._record_utterance).parameters['silence_duration'].default, 0.45)
        with patch('ai_router.load_ai_config', return_value={}), patch.object(voice_io, '_record_utterance', return_value=object()) as capture, patch.object(voice_io, 'transcribe_audio', return_value='hello'):
            self.assertEqual(voice_io.listen(), 'hello')
            self.assertEqual(capture.call_args.kwargs['silence_duration'], 0.45)

    def test_slower_speech_can_restore_a_longer_pause(self):
        with patch('ai_router.load_ai_config', return_value={'speech_pause_seconds':0.8}), patch.object(voice_io, '_record_utterance', return_value=object()) as capture, patch.object(voice_io, 'transcribe_audio', return_value='hello'):
            voice_io.listen()
            self.assertEqual(capture.call_args.kwargs['silence_duration'], 0.8)

    def test_endpoint_stops_sooner_without_cutting_a_short_internal_pause(self):
        import numpy as np
        import queue
        import sounddevice
        def capture(pause):
            clock = [0.0]
            class AudioQueue:
                def __init__(self):
                    self.items = queue.SimpleQueue()
                def put(self, item):
                    self.items.put(item)
                def get(self, timeout=None):
                    clock[0] += 1024 / 16000
                    return self.items.get_nowait()
            def stream(**kwargs):
                value = Mock()
                def enter():
                    # Quiet calibration, two words separated by 256ms, then silence.
                    for level in [30]*8 + [2000]*8 + [30]*4 + [2000]*8 + [30]*20:
                        block = np.full((1024, 1), level, dtype=np.int16)
                        kwargs['callback'](block, 1024, None, None)
                    return value
                value.__enter__ = Mock(side_effect=enter)
                value.__exit__ = Mock(return_value=False)
                return value
            with patch.object(voice_io.queue, 'Queue', AudioQueue), patch.object(voice_io.time, 'monotonic', side_effect=lambda:clock[0]), patch.object(sounddevice, 'InputStream', side_effect=stream):
                return voice_io._record_utterance(6, 10, silence_duration=pause)
        fast, old = capture(0.45), capture(0.8)
        fast_samples = np.frombuffer(fast.frame_data, dtype=np.int16)
        self.assertEqual(np.count_nonzero(fast_samples == 2000), 16*1024)
        self.assertLess(len(fast.frame_data), len(old.frame_data))
        saved = (len(old.frame_data)-len(fast.frame_data)) / 2 / 16000
        self.assertGreaterEqual(saved, 0.25)
        self.assertLessEqual(saved, 0.45)

    def test_transcription_sets_timeout_but_preserves_explicit_one(self):
        recognizer = Mock(operation_timeout=None)
        recognizer.recognize_google.return_value = 'hello'
        voice_io.transcribe_audio(object(), recognizer)
        self.assertEqual(recognizer.operation_timeout, 8)
        recognizer.operation_timeout = 3
        voice_io.transcribe_audio(object(), recognizer)
        self.assertEqual(recognizer.operation_timeout, 3)

    def test_ui_result_does_not_wait_for_spoken_playback(self):
        from assistant import VoiceAssistant
        started, release = threading.Event(), threading.Event()
        def slow_speech(_text):
            started.set()
            release.wait(3)
        with patch('assistant.load_ai_config', return_value={'tts':True}), patch.object(VoiceAssistant, '_say_now', side_effect=slow_speech):
            assistant = VoiceAssistant(background_speech=True)
            assistant.parser = Mock()
            assistant.parser.parse.return_value = {'action':'open_url', 'target':'test'}
            assistant.executor = Mock()
            assistant.executor.execute.return_value = {'ok':True, 'intent':{'action':'open_url','target':'test'}}
            before = time.perf_counter()
            try:
                result = assistant.handle('open test')
                elapsed = time.perf_counter() - before
                self.assertTrue(result['ok'])
                self.assertLess(elapsed, 0.5)
                self.assertTrue(started.wait(1))
                self.assertFalse(release.is_set())
            finally:
                release.set()
                assistant._speech_queue.join()

    def test_cli_still_waits_for_speech(self):
        from assistant import VoiceAssistant
        with patch('assistant.load_ai_config', return_value={'tts':True}), patch.object(VoiceAssistant, '_say_now') as speak:
            assistant = VoiceAssistant()
            assistant._speak('hello')
            speak.assert_called_once_with('hello')
            self.assertIsNone(assistant._speech_queue)

    def test_known_website_skips_all_fuzzy_discovery(self):
        from task_actions import IntentParser
        parser = IntentParser(sites={'youtube':'https://www.youtube.com'}, apps={'notepad':'notepad'}, contacts={})
        with patch('app_discovery.get_app_path', side_effect=AssertionError('must not scan')) as lookup:
            self.assertEqual(parser.parse('open youtube')['action'], 'open_url')
            self.assertEqual(parser.parse('open example.com')['action'], 'open_url')
            lookup.assert_not_called()

    def test_compound_parse_does_not_initialize_a_file_writer(self):
        from task_actions import IntentParser
        parser = IntentParser(sites={'example':'https://example.com'}, apps={'notepad':'notepad'}, contacts={})
        with patch('app_actions.AppActions.__init__', side_effect=AssertionError('no disk access')):
            self.assertEqual(parser.parse('open notepad and write Hello')['content'], 'Hello')

    def test_discovery_scans_once_until_cache_expires(self):
        from app_discovery import WindowsAppDiscovery
        discovery = WindowsAppDiscovery()
        with patch.object(discovery, '_scan_registry', return_value={'example':'example.exe'}) as scan, patch.object(discovery, '_scan_program_files', return_value={}), patch.object(discovery, '_scan_desktop', return_value={}), patch.object(discovery, '_scan_system_apps', return_value={}), patch('app_discovery.time.monotonic', return_value=10) as clock:
            self.assertEqual(discovery.discover_all()['example'], 'example.exe')
            discovery.discover_all()
            self.assertEqual(scan.call_count, 1)
            clock.return_value = 311
            discovery.discover_all()
            self.assertEqual(scan.call_count, 2)

    def test_email_draft_uses_mail_handler_not_browser_or_typing(self):
        from task_actions import TaskExecutor
        executor = TaskExecutor()
        with patch.object(executor, '_record'), patch('task_actions.os.name', 'nt'), patch('task_actions.os.startfile', create=True) as startfile, patch('task_actions.webbrowser.open') as browser:
            result = executor.execute({'action':'email','address':'test@example.com','target':'test','subject':'Hello World','body':'Résumé & hi'})
            self.assertTrue(result['ok'])
            link = startfile.call_args.args[0]
            self.assertTrue(link.startswith('mailto:test@example.com?'))
            self.assertIn('subject=Hello+World', link)
            self.assertIn('body=R%C3%A9sum%C3%A9+%26+hi', link)
            browser.assert_not_called()
            self.assertIn('action_ms', result)

    def test_compound_dry_run_cannot_write_or_open_anything(self):
        from task_actions import TaskExecutor
        executor = TaskExecutor(dry_run=True)
        with patch.object(executor, '_record'), patch.object(executor, '_handle_app_action') as run:
            result = executor.execute({'action':'app_action','app':'notepad','action_type':'write','content':'hello'})
            self.assertTrue(result['ok'])
            run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
