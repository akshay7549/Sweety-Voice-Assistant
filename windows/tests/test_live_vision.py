from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Store,parse_command
from max_assistant.conversation import AssistantAgent
from max_assistant.vision import exact_matches,WindowsVision
from max_assistant.credentials import save_key,load_key
from PIL import Image

class LiveVision(unittest.TestCase):
    def test_read_only_capture_uses_exact_window_without_foreground_focus(self):
        vision=WindowsVision('.');image=Image.new('RGB',(100,100),'white');image.putpixel((1,1),(0,0,0))
        target={'hwnd':654,'pid':1,'created':2}
        with patch('max_assistant.perception.validate_window_target',return_value=654),patch('max_assistant.vision.window_rect',return_value=(10,10,110,110)),patch('PIL.ImageGrab.grab',return_value=image) as grab:
            result,_=vision.capture_window(target)
            grab.assert_called_once_with(window=654);self.assertIs(result,image)
        image.close()

    def test_read_only_capture_refuses_changed_or_unapproved_target(self):
        vision=WindowsVision('.');image=Mock()
        with patch('max_assistant.perception.validate_window_target',side_effect=PermissionError('protected')),patch('PIL.ImageGrab.grab') as grab:
            with self.assertRaises(PermissionError):vision.capture_window({'hwnd':654})
            grab.assert_not_called()
        with patch('max_assistant.perception.validate_window_target',side_effect=[654,RuntimeError('changed')]),patch('max_assistant.vision.window_rect',return_value=(10,10,110,110)),patch('PIL.ImageGrab.grab',return_value=image):
            with self.assertRaises(RuntimeError):vision.capture_window({'hwnd':654})
            image.close.assert_called_once()

    def test_live_device_task_requires_approval_even_direct(self):
        with tempfile.TemporaryDirectory() as directory:
            agent=AssistantAgent(Store(Path(directory)),Mock())
            execute=Mock();approve=Mock(return_value=False)
            result=agent.run('write file approval-fixture.txt | hello','gemini-live',execute,approve,lambda:False,lambda _:None)
            self.assertFalse(result['ok']);execute.assert_not_called();approve.assert_called_once()
    def test_credentials_encrypted_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory,patch('max_assistant.credentials.key_path',return_value=Path(directory)/'test.dpapi'):
            value='synthetic-test-value-not-a-real-key';save_key(value)
            self.assertEqual(load_key(),value)
            self.assertNotIn(value.encode(),(Path(directory)/'test.dpapi').read_bytes())
    def test_ocr_duplicate_exact_labels_remain_ambiguous(self):
        word=lambda x:{'text':'Send','x':x,'y':0,'width':20,'height':10}
        self.assertEqual(len(exact_matches({'lines':[{'words':[word(0),word(40)]}]},'send')),2)
        self.assertEqual(exact_matches({'lines':[{'words':[word(0)]}]},'end'),[])
    def test_ocr_click_refuses_changed_pixels_or_window(self):
        vision=WindowsVision('.');actions=Mock(input_target=1)
        vision.capture_target=Mock(return_value=(Image.new('RGB',(100,100),'white'),(0,0,100,100)))
        vision.ocr_image=Mock(return_value={'lines':[{'words':[{'text':'Open','x':0,'y':0,'width':30,'height':20}]}]})
        prepared=vision.prepare_click(actions,'Open')
        vision.capture_target.return_value=(Image.new('RGB',(100,100),'black'),(0,0,100,100))
        with self.assertRaises(RuntimeError):vision.verify_click(actions,prepared)
    def test_bolo_max_is_attention(self):
        self.assertEqual(parse_command('bolo max').kind,parse_command('hey max').kind)

if __name__=='__main__':unittest.main()
