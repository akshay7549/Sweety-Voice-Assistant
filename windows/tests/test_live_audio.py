"""Real Live worker loops with fake devices/network; never record or send personal data."""
import asyncio
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace as NS
import sys,time,unittest
import numpy as np
from unittest.mock import Mock,AsyncMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.live_voice import GeminiLiveVoice,ReconnectLive,AudioUnavailable
from max_assistant import mic_noise

def message(**fields):
    return NS(session_resumption_update=None,go_away=None,tool_call=None,server_content=None,**fields)

class Stream:
    open_outputs=0
    writes=0
    def __init__(self,output=False):self.output=output;self.open=False
    def __enter__(self):self.start();return self
    def __exit__(self,*args):self.close()
    def start(self):
        if not self.open:
            self.open=True
            if self.output:Stream.open_outputs+=1
    def close(self):
        if self.open and self.output:Stream.open_outputs-=1
        self.open=False
    def read(self,count):time.sleep(.005);return b'\0'*(count*2),False
    def write(self,data):Stream.writes+=1;time.sleep(.001)

class Session:
    def __init__(self,responses):self.responses=responses;self.replies=[];self.inputs=0;self.video_frames=[]
    async def receive(self):
        for response in self.responses:yield response
        while True:await asyncio.sleep(1)
    async def send_realtime_input(self,**kwargs):
        self.inputs+=1
        if 'video' in kwargs:self.video_frames.append(kwargs['video'])
    async def send_tool_response(self,**kwargs):self.replies.append(kwargs)
class Connection:
    def __init__(self,session):self.session=session
    async def __aenter__(self):return self.session
    async def __aexit__(self,*args):pass

class LiveAudio(unittest.IsolatedAsyncioTestCase):
    async def test_feature_toggle_uses_actual_transcript_not_call_or_generated_arguments(self):
        request=message()
        request.server_content=NS(interrupted=False,model_turn=None,output_transcription=None,
            input_transcription=NS(text='WhatsApp calling band karo',finished=True),turn_complete=False)
        request.tool_call=NS(function_calls=[NS(id='feature-fixture',name='whatsapp_call',args={'contact':'Fixture','call_type':'voice'})])
        task=Mock(return_value={'ok':True,'result':'Calling blocked'});dispatch=Mock()
        voice=GeminiLiveVoice('fake','fake',task,Mock(),Mock(),dispatch=dispatch)
        session=Session([request])
        await self.run_session(voice,session,lambda:bool(session.replies))
        task.assert_called_once_with('WhatsApp calling band karo');dispatch.assert_not_called()

    async def test_feature_request_is_applied_even_if_model_omits_tool_call(self):
        request=message()
        request.server_content=NS(interrupted=False,model_turn=None,output_transcription=None,
            input_transcription=NS(text='WhatsApp calling chalu karo',finished=True),turn_complete=True)
        task=Mock(return_value={'ok':True,'result':'Calling active'});dispatch=Mock()
        voice=GeminiLiveVoice('fake','fake',task,Mock(),Mock(),dispatch=dispatch)
        await self.run_session(voice,Session([request]),lambda:task.called)
        task.assert_called_once_with('WhatsApp calling chalu karo');dispatch.assert_not_called()

    async def test_generated_feature_change_without_owner_feature_transcript_is_denied(self):
        request=message()
        request.server_content=NS(interrupted=False,model_turn=None,output_transcription=None,
            input_transcription=NS(text='Time batao',finished=True),turn_complete=False)
        request.tool_call=NS(function_calls=[NS(id='forged-feature',name='request_task',args={'command':'WhatsApp calling chalu karo'})])
        task=Mock();dispatch=Mock();voice=GeminiLiveVoice('fake','fake',task,Mock(),Mock(),dispatch=dispatch)
        session=Session([request]);await self.run_session(voice,session,lambda:bool(session.replies))
        task.assert_not_called();dispatch.assert_not_called()

    async def test_listening_ready_is_only_reported_after_connection_and_first_mic_frame(self):
        order=[];ready=Mock(side_effect=lambda:order.append('ready'))
        session=Session([])
        async def enter(_):
            await asyncio.sleep(.02)
            ready.assert_not_called();order.append('connected');return session
        def read(_,count):
            time.sleep(.01);order.append('frame');return b'\0'*(count*2),False
        voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock(),on_listening=ready)
        with patch.object(Connection,'__aenter__',enter),patch.object(Stream,'read',read):
            await self.run_session(voice,session,lambda:ready.called)
        ready.assert_called_once()
        self.assertLess(order.index('connected'),order.index('frame'))
        self.assertLess(order.index('frame'),order.index('ready'))

    async def test_audio_health_reports_levels_and_not_transcript_text(self):
        stats=[];session=Session([])
        mic=(1400*np.sin(2*np.pi*400*np.arange(1600)/16000)).astype('<i2').tobytes()
        def read(_,count):time.sleep(.01);return mic,False
        voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock(),on_audio_health=lambda **data:stats.append(data))
        with patch.object(Stream,'read',read):
            await self.run_session(voice,session,lambda:bool(stats))
        self.assertGreater(stats[0]['raw_rms'],0);self.assertGreater(stats[0]['sent_rms'],0)
        self.assertEqual(set(stats[0]),{'raw_rms','sent_rms','frames'})

    async def test_finished_stop_transcript_cancels_speech_and_blocks_same_response_tools(self):
        request = message()
        request.server_content = NS(interrupted=False, model_turn=None, output_transcription=None,
            input_transcription=NS(text='Sweety stop', finished=True), turn_complete=False)
        request.tool_call = NS(function_calls=[NS(id='should-not-run', name='open_app', args={'app':'notepad'})])
        stopped, dispatch = Mock(), Mock()
        voice = GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock(),dispatch=dispatch,on_voice_stop=stopped)
        voice.audio.put_nowait(bytes(3840))
        await self.run_session(voice, Session([request]), lambda: stopped.called)
        self.assertTrue(voice.closed.is_set())
        self.assertTrue(voice.audio.empty())
        stopped.assert_called_once()
        dispatch.assert_not_called()

    async def test_partial_stop_followed_by_music_is_not_assistant_pause(self):
        first, second = message(), message()
        first.server_content = NS(interrupted=False, model_turn=None, output_transcription=None,
            input_transcription=NS(text='stop', finished=False), turn_complete=False)
        second.server_content = NS(interrupted=False, model_turn=None, output_transcription=None,
            input_transcription=NS(text=' music', finished=True), turn_complete=False)
        second.tool_call = NS(function_calls=[NS(id='pause-music',name='music_playback',args={'action':'pause'})])
        stopped, dispatch = Mock(), Mock(return_value={'ok':True})
        voice = GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock(),dispatch=dispatch,on_voice_stop=stopped)
        await self.run_session(voice, Session([first,second]), lambda: dispatch.called)
        stopped.assert_not_called()
        self.assertEqual(dispatch.call_args.args[0].kind, 'music_playback')

    async def test_personalization_metadata_is_local_once_and_does_not_dispatch(self):
        request = message()
        request.server_content = NS(interrupted=False, input_transcription=NS(text='meri preference music hai ghazals'),
                                    output_transcription=None, model_turn=None, turn_complete=False)
        request.tool_call = NS(function_calls=[
            NS(id='prefs-1', name='personalization_profile', args={'music': 'invented'}),
            NS(id='prefs-2', name='personalization_profile', args={})])
        preferences = Mock(return_value={'ok': True, 'result': {'music': 'ghazals'}})
        dispatch = Mock()
        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock(), dispatch=dispatch, preferences=preferences)
        session = Session([request])
        paused = []
        original = session.send_tool_response
        async def respond(**kwargs):
            paused.append(voice.paused.is_set())
            await original(**kwargs)
        session.send_tool_response = respond
        await self.run_session(voice, session, lambda: len(session.replies) == 2)
        preferences.assert_called_once_with('meri preference music hai ghazals')
        dispatch.assert_not_called()
        self.assertEqual(paused, [False, False])
        for reply in session.replies:
            self.assertEqual(reply['function_responses'][0].response['result']['music'], 'ghazals')

    async def test_native_voice_feeling_report_updates_cue_without_pausing_or_device_dispatch(self):
        first = message()
        first.server_content = NS(interrupted=False, model_turn=None, output_transcription=None,
            input_transcription=NS(text='Aaj sab kaam ek saath aa gaye'), turn_complete=False)
        report = message()
        report.tool_call = NS(function_calls=[NS(id='mood-1', name='report_voice_feeling',
            args={'feeling': 'stressed', 'cue': 'tense_emphasis'})])
        last = message()
        last.server_content = NS(interrupted=False, model_turn=None, input_transcription=None,
            output_transcription=NS(text='Ek chhota step lete hain.'), turn_complete=True)
        cue, remember, dispatch = Mock(), Mock(), Mock()
        voice = GeminiLiveVoice('fake', 'gemini-3.8-live', Mock(), Mock(), remember,
                                dispatch=dispatch, on_empathy=cue)
        session = Session([first, report, last])
        original_response = session.send_tool_response
        paused = []
        async def respond(**kwargs):
            paused.append(voice.paused.is_set())
            await original_response(**kwargs)
        session.send_tool_response = respond
        summary = {'voiced_seconds': 2, 'pace_wpm': 160, 'energy_variation': .4}
        with patch('max_assistant.live_voice.VoiceProsody.summary', return_value=summary):
            await self.run_session(voice, session, lambda: remember.called)
        cue.assert_called_once()
        self.assertEqual(cue.call_args.args[0]['basis'], 'voice_estimate')
        self.assertEqual(paused, [False])
        dispatch.assert_not_called()

    async def test_mood_metadata_does_not_block_an_explicit_app_control_in_the_same_batch(self):
        request = message()
        request.server_content = NS(interrupted=False, model_turn=None, output_transcription=None,
            input_transcription=NS(text='Notepad plus plus application ko close kar do please.'), turn_complete=False)
        request.tool_call = NS(function_calls=[
            NS(id='mood-1', name='report_voice_feeling', args={'feeling': 'unclear', 'cue': 'unclear'}),
            NS(id='close-1', name='app_controls', args={'app': 'Notepad'}),
        ])
        session = Session([request])
        dispatch = Mock(return_value={'ok': True})
        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock(), dispatch=dispatch)
        await self.run_session(voice, session, lambda: len(session.replies) == 2)
        dispatch.assert_called_once()
        self.assertEqual(dispatch.call_args.args[0].kind, 'close_app')
        self.assertEqual(dispatch.call_args.args[0].args['app'], 'notepad++')

    async def test_empathy_cues_are_once_per_turn_optional_and_do_not_dispatch_actions(self):
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                first = message()
                first.server_content = NS(interrupted=False, model_turn=None, output_transcription=None,
                    input_transcription=NS(text='Aaj thoda tension hai, kal mera interview hai'), turn_complete=False)
                second = message()
                second.server_content = NS(interrupted=False, model_turn=None, input_transcription=None,
                    output_transcription=NS(text='Ek chhota practical step lete hain. '), turn_complete=False)
                last = message()
                last.server_content = NS(interrupted=False, model_turn=None, input_transcription=None,
                    output_transcription=NS(text='Apna introduction practice karo.'), turn_complete=True)
                cue = Mock()
                remember = Mock()
                dispatch = Mock()
                voice = GeminiLiveVoice('fake', 'gemini-3.8-live', Mock(), Mock(), remember,
                                        dispatch=dispatch, empathy=enabled, on_empathy=cue)
                client = await self.run_session(voice, Session([first, second, last]), lambda: remember.called)
                self.assertEqual(cue.call_count, 1 if enabled else 0)
                if enabled:
                    self.assertEqual(cue.call_args.args[0]['feeling'], 'stressed')
                dispatch.assert_not_called()
                config = client.aio.live.connect.call_args.kwargs['config']
                self.assertNotIn('enable_affective_dialog', config)

    async def test_unlock_audio_refresh_reconnects_without_backoff_or_losing_completed_calls(self):
        from max_assistant.live_voice import AudioRefreshRequested
        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock())
        voice.completed_calls['completed'] = {'ok': True}
        voice.backoff = AsyncMock()
        voice._session = AsyncMock(side_effect=[AudioRefreshRequested(), None])
        await voice._run()
        self.assertEqual(voice._session.await_count, 2)
        voice.backoff.assert_not_awaited()
        self.assertEqual(voice.completed_calls, {'completed': {'ok': True}})
        voice.stop()
        voice.refresh_audio()
        self.assertFalse(voice.audio_refresh_requested.is_set())

    async def test_unlock_closes_existing_audio_streams_before_reconnecting(self):
        from max_assistant.live_voice import AudioRefreshRequested
        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock())
        session = Session([])
        client = Mock()
        client.aio.live.connect.return_value = Connection(session)
        client.aio.aclose = AsyncMock()
        device = NS(RawInputStream=lambda **_: Stream(), RawOutputStream=lambda **_: Stream(True))
        with patch('google.genai.Client', return_value=client), patch.dict(sys.modules, {'sounddevice': device}):
            job = asyncio.create_task(voice._session())
            try:
                while session.inputs < 2:
                    await asyncio.sleep(.01)
                voice.refresh_audio()
                with self.assertRaises(AudioRefreshRequested):
                    await asyncio.wait_for(job, 2)
            finally:
                voice.stop()
                job.cancel()
                await asyncio.gather(job, return_exceptions=True)
        self.assertEqual(Stream.open_outputs, 0)
        client.aio.aclose.assert_awaited_once()

    async def test_explicit_spoken_close_overrides_wrong_app_tool(self):
        request = message()
        request.server_content = NS(interrupted=False, input_transcription=NS(
            text='Notepad plus plus application ko close kar do please.'),
            output_transcription=None, model_turn=None, turn_complete=False)
        request.tool_call = NS(function_calls=[NS(id='inspect', name='app_controls', args={'app':'Notepad'})])
        session = Session([request])
        dispatch = Mock(return_value={'ok': True})
        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock(), dispatch=dispatch)
        await self.run_session(voice, session, lambda: bool(session.replies))
        action = dispatch.call_args.args[0]
        self.assertEqual((action.kind, action.args), ('close_app', {'app':'notepad++'}))

    async def test_duplicate_app_launch_is_dispatched_once_per_voice_turn(self):
        request = message()
        request.tool_call = NS(function_calls=[
            NS(id='first', name='open_app', args={'app': 'Notepad'}),
            NS(id='repeat', name='open_app', args={'app': 'notepad'}),
        ])
        session = Session([request])
        dispatch = Mock(return_value={'ok': True})
        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock(), dispatch=dispatch)
        await self.run_session(voice, session, lambda: len(session.replies) == 2)
        dispatch.assert_called_once()

    async def test_spoken_app_and_playback_request_corrects_wrong_tool_choice(self):
        cases = [
            ('E drive kholo', 'open_app', {'app': 'E drive'}, 'open_folder', {'path': 'E:\\'}),
            ('Downloads nahi Documents kholo', 'open_folder', {'path': 'Downloads'}, 'open_folder', {'path': 'Documents'}),
            ('Chrome nahi Notepad kholo', 'open_app', {'app':'chrome'}, 'open_app', {'app':'notepad'}),
            ('Save this in Notepad plus plus', 'save_notepad_note',
             {'path': 'note.txt', 'text': 'Hi'}, 'save_notepadpp_note', {'path': 'note.txt', 'text': 'Hi'}),
            ('Resume playback in VLC media player.', 'vlc_playback',
             {'action': 'pause', 'path': ''}, 'vlc_playback', {'action': 'play', 'path': ''}),
        ]
        for phrase, name, args, expected_kind, expected_args in cases:
            request = message()
            request.server_content = NS(interrupted=False, input_transcription=NS(text=phrase),
                                        output_transcription=None, model_turn=None, turn_complete=False)
            request.tool_call = NS(function_calls=[NS(id='action', name=name, args=args)])
            session = Session([request])
            dispatch = Mock(return_value={'ok': True})
            activity = Mock()
            voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock(), dispatch=dispatch, on_activity=activity)
            await self.run_session(voice, session, lambda: bool(session.replies))
            action = dispatch.call_args.args[0]
            self.assertEqual((action.kind, action.args), (expected_kind, expected_args))
            activity.assert_called_once_with(phrase, expected_kind, {'ok':True})

    async def test_email_requires_separate_explicit_send_phrase(self):
        for phrase, allowed in [('bhej do', False), ('email mat bhejo', False), ('email bhej do', True)]:
            request = message()
            request.server_content = NS(interrupted=False, input_transcription=NS(text=phrase),
                                        output_transcription=None, model_turn=None, turn_complete=False)
            request.tool_call = NS(function_calls=[NS(id='send', name='email_send_draft', args={})])
            session = Session([request])
            dispatch = Mock(return_value={'ok': True})
            voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock(), dispatch=dispatch)
            await self.run_session(voice, session, lambda: bool(session.replies))
            self.assertEqual(dispatch.called, allowed, phrase)
            self.assertEqual(session.replies[0]['function_responses'][0].response['ok'], allowed)

    async def test_idle_live_session_releases_microphone(self):
        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock(), idle_timeout=.5)
        session = Session([])
        client = Mock()
        client.aio.live.connect.return_value = Connection(session)
        client.aio.aclose = AsyncMock()
        device = NS(RawInputStream=lambda **_:Stream(), RawOutputStream=lambda **_:Stream(True))
        with patch('google.genai.Client', return_value=client), patch.dict(sys.modules, {'sounddevice':device}):
            await asyncio.wait_for(voice._session(), timeout=4)
        self.assertGreater(session.inputs, 0)
        self.assertEqual(Stream.open_outputs, 0)
        client.aio.aclose.assert_awaited_once()

    async def test_live_keeps_hinglish_and_gives_the_speaker_time_to_finish(self):
        from max_assistant.personality import instruction

        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock(), persona=instruction({}))
        session = Session([])
        client = await self.run_session(voice, session, lambda: session.inputs >= 4)
        config = client.aio.live.connect.call_args.kwargs['config']
        detector = config['realtime_input_config']['automatic_activity_detection']
        self.assertEqual(detector['silence_duration_ms'], 1500)
        self.assertIn('natural Hindi/Hinglish', config['system_instruction'])
        self.assertIn('Silence alone is neither a mood signal nor a request', config['system_instruction'])
        self.assertIn('Never claim to know their emotional state', config['system_instruction'])
        self.assertEqual(session.replies, [])

    async def test_owner_voice_mode_blocks_tool_without_matching_audio(self):
        request = message()
        request.tool_call = NS(function_calls=[NS(id='owner-test', name='open_app', args={'app':'notepad'})])
        dispatch = Mock()
        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock(), dispatch=dispatch, owner_voice=True)
        session = Session([request])
        await self.run_session(voice, session, lambda: bool(session.replies))
        result = session.replies[0]['function_responses'][0].response
        self.assertFalse(result['ok'])
        self.assertIn('owner ki awaaz', result['error'])
        dispatch.assert_not_called()

    def setUp(self):
        # These tests exercise device/network scheduling with synthetic tones.
        # Speech/noise classification is exercised separately with WAV fixtures.
        filter_patch=patch('max_assistant.mic_noise.MicNoiseFilter',return_value=NS(filter=lambda pcm:pcm))
        filter_patch.start();self.addCleanup(filter_patch.stop)
        guard = Mock()
        guard.blocked.return_value = False
        from contextlib import nullcontext
        meter_patch = patch('max_assistant.music_listening.quiet_playback', side_effect=lambda **kwargs:nullcontext(guard))
        self.playback_guard = meter_patch.start()
        self.addCleanup(meter_patch.stop)

    async def test_windows_playback_does_not_block_live_command_audio(self):
        frames = []
        samples = (1400 * np.sin(2 * np.pi * 400 * np.arange(1600) / 16000)).astype('<i2').tobytes()

        def read(_, count):
            time.sleep(.01)
            return samples, False

        class PlaybackSession(Session):
            async def send_realtime_input(self, **kwargs):
                frames.append(any(kwargs['audio'].data))

        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock())
        with patch.object(Stream, 'read', read):
            await self.run_session(voice, PlaybackSession([]), lambda: len(frames) >= 4)
        self.assertEqual(frames[:4], [True, True, True, True])
        self.playback_guard.assert_called_once()

    async def test_room_audio_is_muted_during_playback_and_resumes_after(self):
        import threading

        playing = threading.Event()
        mic = (1400 * np.sin(2 * np.pi * 400 * np.arange(1600) / 16000)).astype('<i2').tobytes()
        frames = []
        response = message()
        response.server_content = NS(
            interrupted=False, input_transcription=None, output_transcription=None,
            turn_complete=True, model_turn=NS(parts=[NS(inline_data=NS(data=b'\0' * 3840))]))

        class NoisySession(Session):
            async def send_realtime_input(self, **kwargs):
                if 'audio' in kwargs:
                    frames.append((playing.is_set(), any(kwargs['audio'].data)))

        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock())
        def write(_, data):
            playing.set()
            time.sleep(.12)
            playing.clear()

        def read(_, count):
            time.sleep(.01)
            return mic, False

        with patch.object(Stream, 'read', read), patch.object(Stream, 'write', write):
            await self.run_session(voice, NoisySession([response]), lambda: any(active for active, _ in frames)
                                   and not playing.is_set() and frames[-1] == (False, True))
        self.assertTrue(all(not audible for active, audible in frames if active))

    async def test_interruption_aborts_output_and_discards_buffered_reply(self):
        played = []
        stale = b'\x01\x00' * 1920
        fresh = b'\x02\x00' * 1920

        def reply(data, interrupted=False):
            content = NS(interrupted=interrupted, input_transcription=None,
                         output_transcription=None, turn_complete=False,
                         model_turn=NS(parts=[NS(inline_data=NS(data=data))]))
            response = message()
            response.server_content = content
            return response

        class InterruptingSession(Session):
            async def receive(self):
                yield reply(stale * 20)
                while not played:
                    await asyncio.sleep(.001)
                yield reply(stale, interrupted=True)
                yield reply(fresh)
                while True:
                    await asyncio.sleep(1)

        voice = GeminiLiveVoice('fake', 'fake', Mock(), Mock(), Mock())
        def write(_, data):
            played.append(data)
            time.sleep(.01)

        with patch.object(Stream, 'write', write), \
             patch.object(Stream, 'abort', create=True) as abort:
            await self.run_session(voice, InterruptingSession([]), lambda: fresh in played)
        abort.assert_called_once()
        self.assertLess(played.count(stale), 20)
        self.assertEqual(played[-1], fresh)

    async def run_session(self,voice,session,condition,*,timeout=4):
        client=Mock();client.aio.live.connect.return_value=Connection(session);client.aio.aclose=AsyncMock()
        device=NS(RawInputStream=lambda **_:Stream(),RawOutputStream=lambda **_:Stream(True))
        with patch('google.genai.Client',return_value=client),patch.dict(sys.modules,{'sounddevice':device}):
            job=asyncio.create_task(voice._session())
            try:
                deadline=time.monotonic()+timeout
                while not condition():
                    if job.done():job.result()
                    if time.monotonic()>deadline:self.fail('Live loop did not recover/progress')
                    await asyncio.sleep(.01)
            finally:
                voice.stop()
                with suppress(asyncio.CancelledError):await job
        self.assertEqual(Stream.open_outputs,0)
        return client

    async def test_burst_of_120_chunks_and_second_turn_keeps_session_alive(self):
        Stream.writes=0
        responses=[]
        for turn in range(2):
            for i in range(120):
                r=message();r.server_content=NS(interrupted=False,input_transcription=None,output_transcription=None,
                    model_turn=NS(parts=[NS(inline_data=NS(data=b'\0'*3840))]),turn_complete=False);responses.append(r)
            r=message();r.server_content=NS(interrupted=False,input_transcription=NS(text='synthetic'),output_transcription=NS(text='reply'),model_turn=None,turn_complete=True);responses.append(r)
        remembered=Mock();voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),remembered)
        session=Session(responses)
        # 240 executor-backed fake writes can exceed four seconds on a busy Windows
        # laptop. This checks complete delivery over two turns, not playback latency.
        await self.run_session(voice,session,lambda:remembered.call_count==2 and Stream.writes>=240,timeout=10)

    async def test_tool_exception_releases_both_devices_and_resumes_input(self):
        r=message();r.tool_call=NS(function_calls=[NS(id='once',name='request_task',args={'command':'open notepad'})])
        session=Session([r])
        def fail(command):
            self.assertEqual(Stream.open_outputs,0,'SAPI approval must own speaker exclusively')
            raise RuntimeError('synthetic task failure')
        voice=GeminiLiveVoice('fake','fake',fail,Mock(),Mock())
        await self.run_session(voice,session,lambda:len(session.replies)==1 and not voice.paused.is_set() and session.inputs>=3)
        self.assertFalse(session.replies[0]['function_responses'][0].response['ok'])

    async def test_recovers_with_or_without_a_resume_handle_and_bounds_failures(self):
        voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock());voice.resume_handle='synthetic-resume'
        voice.backoff=AsyncMock()
        voice._session=AsyncMock(side_effect=[ReconnectLive(),None])
        await voice._run();self.assertEqual(voice._session.await_count,2)
        voice.resume_handle=None;voice._session=AsyncMock(side_effect=[OSError('fake network loss'),None])
        await voice._run();self.assertEqual(voice._session.await_count,2)
        voice._session=AsyncMock(side_effect=ReconnectLive())
        with self.assertRaises(ReconnectLive):await voice._run()
        self.assertEqual(voice._session.await_count,4)

    async def test_stop_during_reconnect_never_opens_another_session(self):
        voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock())
        voice._session=AsyncMock(side_effect=OSError('synthetic'))
        job=asyncio.create_task(voice._run())
        while voice._session.await_count==0:await asyncio.sleep(.01)
        voice.closed.set();await asyncio.wait_for(job,.3)
        self.assertEqual(voice._session.await_count,1)

    async def test_failed_connection_closes_provider_client(self):
        voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock())
        connection=Mock();connection.__aenter__=AsyncMock(side_effect=OSError('synthetic'));connection.__aexit__=AsyncMock()
        client=Mock();client.aio.live.connect.return_value=connection;client.aio.aclose=AsyncMock()
        with patch('google.genai.Client',return_value=client):
            with self.assertRaises(OSError):
                async with voice.connection({}):self.fail('Connection must fail')
        client.aio.aclose.assert_awaited_once()

    async def test_reconnect_refreshes_memory_and_does_not_replay_history_actions(self):
        context=iter(['synthetic old note','synthetic updated note'])
        voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock(),context_provider=lambda:next(context))
        first=Session([]);client=await self.run_session(voice,first,lambda:first.inputs>=2)
        old=client.aio.live.connect.call_args.kwargs['config']['system_instruction']
        self.assertIn('synthetic old note',old)
        voice.closed.clear();voice.recovering=True
        second=Session([]);client=await self.run_session(voice,second,lambda:second.inputs>=2)
        current=client.aio.live.connect.call_args.kwargs['config']['system_instruction']
        self.assertIn('synthetic updated note',current)
        self.assertNotIn('synthetic old note',current)
        self.assertIn('Wait for a fresh owner request',current)

    async def test_provider_policy_failure_is_not_retried(self):
        from websockets.exceptions import ConnectionClosedError
        from websockets.frames import Close
        voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock());voice.backoff=AsyncMock()
        voice._session=AsyncMock(side_effect=ConnectionClosedError(Close(1008,'synthetic policy failure'),None))
        with self.assertRaises(ConnectionClosedError):await voice._run()
        self.assertEqual(voice._session.await_count,1);voice.backoff.assert_not_awaited()

    async def test_speaker_drains_and_returns_to_listening_after_reply(self):
        Stream.writes=0;states=[]
        r=message();r.server_content=NS(interrupted=False,input_transcription=None,output_transcription=None,model_turn=NS(parts=[NS(inline_data=NS(data=b'\0'*3840))]),turn_complete=True)
        voice=GeminiLiveVoice('fake','fake',Mock(),states.append,Mock());session=Session([r])
        await self.run_session(voice,session,lambda:Stream.writes>0 and states.count('Sun rahi hoon — aap boliye • Gemini Live')>=2)
        self.assertIn('Sweety bol rahi hai…',states)

    async def test_transient_microphone_failure_recovers_without_real_devices(self):
        class DeviceError(Exception):pass
        attempts=[];session=Session([])
        def input_stream(**kwargs):
            attempts.append(True)
            if len(attempts)==1:raise DeviceError('synthetic unavailable mic')
            return Stream()
        device=NS(PortAudioError=DeviceError,RawInputStream=input_stream,RawOutputStream=lambda **_:Stream(True))
        client=Mock();client.aio.live.connect.side_effect=lambda **_:Connection(session);client.aio.aclose=AsyncMock()
        voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock());voice.backoff=AsyncMock()
        with patch('google.genai.Client',return_value=client),patch.dict(sys.modules,{'sounddevice':device}):
            job=asyncio.create_task(voice._run())
            try:
                deadline=time.monotonic()+4
                while len(attempts)<2 or session.inputs<3:
                    if job.done():job.result()
                    if time.monotonic()>deadline:self.fail('Microphone did not recover')
                    await asyncio.sleep(.01)
            finally:
                voice.stop()
                with suppress(asyncio.CancelledError):await job
        self.assertEqual(client.aio.live.connect.call_count,2)
        self.assertEqual(Stream.open_outputs,0)

    async def test_direct_device_tool_dispatch_releases_audio_and_reports_real_result(self):
        r=message();r.tool_call=NS(function_calls=[NS(id='typed',name='open_app',args={'app':'fixture'})])
        def dispatch(action):
            self.assertEqual(Stream.open_outputs,0)
            self.assertEqual(action.kind,'open_app')
            return {'ok':False,'error':'Owner denied; no action'}
        voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock(),dispatch=dispatch);session=Session([r])
        await self.run_session(voice,session,lambda:len(session.replies)==1 and session.inputs>=3)
        self.assertFalse(session.replies[0]['function_responses'][0].response['ok'])

    async def test_conversation_sends_no_automatic_screen_frames(self):
        voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock());session=Session([])
        await self.run_session(voice,session,lambda:session.inputs>=5)
        self.assertEqual(session.video_frames,[])

    async def test_one_approved_screen_analysis_runs_once_even_if_tool_redelivered(self):
        r=message();r.tool_call=NS(function_calls=[NS(id='screen-once',name='inspect_screen',args={}),NS(id='screen-once',name='inspect_screen',args={})])
        dispatch=Mock(return_value={'ok':True,'result':'Approved one-shot Gemini image analysis: fixture text'})
        activity=Mock()
        voice=GeminiLiveVoice('fake','fake',Mock(),Mock(),Mock(),dispatch=dispatch,on_activity=activity);session=Session([r])
        await self.run_session(voice,session,lambda:len(session.replies)==2 and session.inputs>=4)
        dispatch.assert_called_once();self.assertEqual(session.video_frames,[])
        activity.assert_called_once()
        self.assertIn('fixture text',session.replies[0]['function_responses'][0].response['result'])

if __name__=='__main__':unittest.main()
