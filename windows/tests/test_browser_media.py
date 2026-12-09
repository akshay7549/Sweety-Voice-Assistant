import copy,sys,unittest
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.browser_media import MediaRecovery
from max_assistant.core import parse_command


class FakePage:
    def __init__(self,clock):
        self.url='https://video.example/watch';self.clock=clock;self.frames=[self];self.reloads=0;self.always_fails=False
        self.snapshot={'dirty':False,'error_overlay':False,'media':[{'time':10.,'paused':False,'ready':4,'network':1,'error':0,'protected':False,'source_type':'https','muted':True,'volume':.5}]}
    def evaluate(self,script,*args):return copy.deepcopy(self.snapshot)
    def reload(self,**kwargs):
        self.reloads+=1
        if not self.always_fails:
            self.snapshot['error_overlay']=False
            self.snapshot['media'][0].update(error=0,paused=False)
    def wait_for_timeout(self,ms):
        self.clock[0]+=ms/1000
        if not self.always_fails:self.snapshot['media'][0]['time']+=ms/1000
    def fail(self):self.snapshot['media'][0].update(error=2,paused=True)


class BrowserMedia(unittest.TestCase):
    def setUp(self):
        self.clock=[0.];self.recovery=MediaRecovery(clock=lambda:self.clock[0]);self.page=FakePage(self.clock)
        self.recovery.status(self.page);self.page.fail()
    def test_one_safe_retry_verifies_actual_progress_and_restores_position(self):
        result=self.recovery.repair(self.page,automatic=True)
        self.assertTrue(result['verified']);self.assertEqual(self.page.reloads,1)
        self.assertGreater(self.clock[0],.4)
    def test_no_infinite_refresh_on_persistent_player_error(self):
        self.page.always_fails=True
        self.assertFalse(self.recovery.repair(self.page,automatic=True)['verified'])
        self.assertFalse(self.recovery.repair(self.page,automatic=True)['attempted'])
        self.assertEqual(self.page.reloads,1)
    def test_form_post_protected_and_sensitive_pages_are_untouched(self):
        for mode in ('dirty','post','protected','checkout','captcha','verification'):
            clock=[0.];recovery=MediaRecovery(clock=lambda:clock[0]);page=FakePage(clock);recovery.status(page);page.fail()
            if mode=='dirty':page.snapshot['dirty']=True
            if mode=='post':recovery.unsafe.add(page)
            if mode=='protected':page.snapshot['media'][0]['protected']=True
            if mode=='verification':page.snapshot['verification']=True
            if mode in ('checkout','captcha'):page.url='https://video.example/'+mode
            self.assertFalse(recovery.repair(page)['attempted'],mode)
            self.assertEqual(page.reloads,0,mode)
    def test_new_site_does_not_inherit_playback_from_old_site(self):
        self.page.url='https://other.example/watch'
        self.assertFalse(self.recovery.repair(self.page,automatic=True)['attempted'])
    def test_paused_or_stalled_media_is_not_claimed_as_verified_playback(self):
        clock=[0.];recovery=MediaRecovery(clock=lambda:clock[0]);page=FakePage(clock)
        self.assertFalse(recovery.repair(page)['verified'])
        clock[0]=1
        self.assertFalse(recovery.repair(page)['verified'])
    def test_stop_blocks_recovery_before_reload(self):
        with self.assertRaises(RuntimeError):self.recovery.repair(self.page,lambda:True)
        self.assertEqual(self.page.reloads,0)
    def test_offline_voice_commands_select_verified_media_tools(self):
        self.assertEqual(parse_command('video theek karo').kind,'browser_repair_playback')
        self.assertEqual(parse_command('video status batao').kind,'browser_media_status')


if __name__=='__main__':unittest.main()
