import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant import updates


class Response(io.BytesIO):
    url='https://release-assets.githubusercontent.com/fixture'


class Updates(unittest.TestCase):
    def release(self,data=b'fixture installer'):
        return {'tag_name':'v1.0.2','assets':[{'name':'Sweety-Setup-Lite.exe',
            'browser_download_url':f'https://github.com/{updates.REPOSITORY}/releases/download/v1.0.2/Sweety-Setup-Lite.exe',
            'size':len(data),'digest':'sha256:'+hashlib.sha256(data).hexdigest()}]}

    def test_only_newer_stable_release_and_exact_official_asset(self):
        self.assertTrue(updates.release_offer(self.release(),'1.0.1')['update_available'])
        self.assertFalse(updates.release_offer(self.release(),'1.0.2')['update_available'])
        for name,value in [('draft',True),('prerelease',True),('tag_name','v1.0.3-beta')]:
            with self.subTest(name=name),self.assertRaises(ValueError):updates.release_offer(dict(self.release(),**{name:value}),'1.0.1')
        release=self.release();release['assets'][0]['browser_download_url']='https://evil.invalid/Sweety-Setup-Lite.exe'
        with self.assertRaises(ValueError):updates.release_offer(release,'1.0.1')

    def test_download_verified_never_executes_or_overwrites(self):
        data=b'fixture installer';offer=updates.release_offer(self.release(data),'1.0.1')
        with tempfile.TemporaryDirectory() as folder,patch.object(updates.urllib.request,'urlopen',return_value=Response(data)):
            result=updates.download(offer,folder)
            self.assertTrue(result['sha256_verified']);self.assertFalse(result['started'])
            self.assertEqual(Path(result['file']).read_bytes(),data)
            with self.assertRaises(ValueError):updates.download(offer,folder)

    def test_mismatch_and_cancel_discard_incomplete_installer(self):
        offer=updates.release_offer(self.release(),'1.0.1')
        for data,cancelled,error in [(b'corrupt',lambda:False,ValueError),(b'fixture installer',lambda:True,RuntimeError)]:
            with tempfile.TemporaryDirectory() as folder,patch.object(updates.urllib.request,'urlopen',return_value=Response(data)):
                with self.assertRaises(error):updates.download(offer,folder,cancelled=cancelled)
                self.assertEqual(list(Path(folder).iterdir()),[])
    def test_startup_check_cache_expires_and_does_not_repeat_network_requests(self):
        offer=updates.release_offer(self.release(),'1.0.1')
        with tempfile.TemporaryDirectory() as folder,patch.object(updates,'check',return_value=offer) as check,patch.object(updates.time,'time',return_value=100000) as clock:
            self.assertEqual(updates.check_cached('1.0.1',folder),offer)
            self.assertEqual(updates.check_cached('1.0.1',folder),offer)
            check.assert_called_once_with('1.0.1')
            clock.return_value+=86401
            updates.check_cached('1.0.1',folder)
            self.assertEqual(check.call_count,2)


if __name__=='__main__':unittest.main()
