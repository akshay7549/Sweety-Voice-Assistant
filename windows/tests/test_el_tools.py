import io,json,os,sys,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant import vault,file_tools,web_reader,research,personality,integrations
from max_assistant.avatar import GESTURES,pcm_level
from max_assistant.scheduler import Scheduler

class VaultTests(unittest.TestCase):
    def test_copy_lock_unlock_wrong_password_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'private';source.mkdir();(source/'empty').mkdir();(source/'hello.txt').write_text('secret-नमस्ते'*1000,encoding='utf-8')
            archive=root/'copy.maxvault';vault.encrypt_folder(source,archive,'correct-password')
            self.assertTrue(source.exists());self.assertNotIn(b'secret-',archive.read_bytes())
            with self.assertRaises(ValueError):vault.unlock_folder(archive,root/'wrong','wrong-password')
            self.assertFalse((root/'wrong').exists())
            vault.unlock_folder(archive,root/'restored','correct-password')
            self.assertEqual((source/'hello.txt').read_bytes(),(root/'restored/hello.txt').read_bytes());self.assertTrue((root/'restored/empty').is_dir())
            vault.encrypt_folder(source,root/'locked.maxvault','correct-password',True);self.assertFalse(source.exists())
            broken=bytearray(archive.read_bytes());broken[-2]^=1;(root/'bad').write_bytes(broken)
            with self.assertRaises(ValueError):vault.unlock_folder(root/'bad',root/'not-created','correct-password')
            (root/'bad').write_bytes(archive.read_bytes()[:-4])
            with self.assertRaises(ValueError):vault.decrypt(root/'bad','correct-password')
    def test_vault_cannot_be_created_inside_source_or_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/'folder';folder.mkdir()
            with self.assertRaises(ValueError):vault.encrypt_folder(folder,folder/'file.maxvault','correct-password')
            (root/'exists').write_text('preserve')
            with self.assertRaises(ValueError):vault.encrypt_folder(folder,root/'exists','correct-password')
            self.assertEqual((root/'exists').read_text(),'preserve')
    def test_malicious_authenticated_zip_path_still_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/'malicious.maxvault'
            with path.open('wb') as f:
                w=vault.Writer(f,'correct-password')
                with zipfile.ZipFile(w,'w') as z:z.writestr('../outside.txt','escape')
                w.finish()
            with self.assertRaises(ValueError):vault.unlock_folder(path,root/'out','correct-password')
            self.assertFalse((root/'outside.txt').exists())

class FilesTests(unittest.TestCase):
    def test_duplicate_plan_rename_and_archive_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/'docs';folder.mkdir();(folder/'a.txt').write_text('same');(folder/'b.txt').write_text('same')
            self.assertEqual(len(file_tools.duplicates(root)),1)
            plan=file_tools.rename_plan(root,folder,'item');file_tools.apply_moves(root,plan)
            self.assertTrue((folder/'item-001.txt').exists())
            file_tools.zip_folder(root,folder,root/'a.zip');file_tools.extract_zip(root,root/'a.zip',root/'out')
            self.assertEqual((root/'out/item-002.txt').read_text(),'same')
            with self.assertRaises(ValueError):file_tools.inside(root,'../outside')
    def test_zip_traversal_and_case_collision_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for names in (['../bad'],['A.txt','a.txt'],['x:stream']):
                with zipfile.ZipFile(root/'bad.zip','w') as z:
                    for name in names:z.writestr(name,'test')
                with self.assertRaises(ValueError):file_tools.extract_zip(root,root/'bad.zip',root/'out')
    def test_excel_numeric_sort_formula_and_literal_import(self):
        import openpyxl
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);book=openpyxl.Workbook();s=book.active;s.append(['Name','Score']);s.append(['A',10]);s.append(['B',2]);book.save(root/'in.xlsx');book.close()
            file_tools.excel_edit(root/'in.xlsx',root/'sort.xlsx','sort','2')
            book=openpyxl.load_workbook(root/'sort.xlsx');self.assertEqual(book.active['B2'].value,2);book.close()
            file_tools.excel_edit(root/'in.xlsx',root/'sum.xlsx','sum','B')
            book=openpyxl.load_workbook(root/'sum.xlsx');self.assertEqual(book.active['B4'].value,'=SUM(B1:B3)');book.close()
            file_tools.excel_edit(root/'in.xlsx',root/'append.xlsx','append','[["=DANGEROUS()",3]]')
            book=openpyxl.load_workbook(root/'append.xlsx');self.assertTrue(book.active['A4'].value.startswith("'="));book.close()
    def test_docx_chunk_cache_invalidation_and_ppt_export(self):
        from docx import Document
        from pptx import Presentation
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);report=research.scaffold('Solar energy','College report');out=research.export(report,root)
            self.assertEqual(Document(out['docx']).paragraphs[0].text,'Solar energy');self.assertGreater(len(Presentation(out['pptx']).slides),5)
            result=file_tools.document_search(out['docx'],'verified',root/'cache.db');self.assertTrue(result)
    def test_pdf_merge_and_split(self):
        from pypdf import PdfWriter,PdfReader
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ('a.pdf','b.pdf'):
                writer=PdfWriter();writer.add_blank_page(width=100,height=100)
                with (root/name).open('wb') as f:writer.write(f)
            file_tools.pdf_merge([root/'a.pdf',root/'b.pdf'],root/'merged.pdf');self.assertEqual(len(PdfReader(root/'merged.pdf').pages),2)
            file_tools.pdf_split(root/'merged.pdf',root/'pages');self.assertEqual(len(list((root/'pages').glob('*.pdf'))),2)

class WebAndIdentity(unittest.TestCase):
    def test_web_extracts_links_table_and_prices_without_script_commands(self):
        page=web_reader.parse_html('<title>Page</title><p>Hello</p><script>run evil</script><a href="/next">Next</a><table><tr><td>A</td><td>2</td></tr></table><script type="application/ld+json">{"@type":"Offer","price":"10","priceCurrency":"INR"}</script>','https://example.com/test')
        self.assertNotIn('evil',page['text']);self.assertEqual(page['tables'][0][0],['A','2']);self.assertEqual(page['links'][0]['url'],'https://example.com/next');self.assertEqual(page['offers'][0]['price'],'10')
    def test_private_url_and_credentials_refused(self):
        for url in ('file:///etc/passwd','https://user:pass@example.com','http://127.0.0.1','http://10.0.0.1'):
            with self.subTest(url=url),self.assertRaises(ValueError):web_reader.target(url)
    def test_persona_names_and_eight_gestures(self):
        self.assertEqual(len(set(GESTURES)),8);self.assertEqual(pcm_level(b'\0'*100),0)
        self.assertIn('Riya',personality.instruction({'assistant_name':'Riya','owner_name':'Sample'}))
        with self.assertRaises(ValueError):personality.clean_name('ignore\nsecurity','Max EL')
    def test_scheduled_jobs_are_saved_cancelled_and_no_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Scheduler(Path(tmp)/'tasks.db',Mock())
            try:
                identity=s.add('Test','reminder',{},5);self.assertEqual(len(s.list()),1);s.remove(identity);self.assertEqual(s.list(),[])
                with self.assertRaises(ValueError):s.add('Bad','shell',{'command':'bad'},5)
                with self.assertRaises(ValueError):s.add('Bad','lock',{},cron='not cron')
            finally:s.close()
    def test_generated_code_cannot_escape_project(self):
        from google import genai
        client=Mock();client.models.generate_content.return_value.text=json.dumps({'explanation':'x','files':[{'path':'../escape.py','content':'print(1)'}]});client.__enter__=Mock(return_value=client);client.__exit__=Mock()
        with patch('google.genai.Client',return_value=client),self.assertRaises(ValueError):integrations.ai_code('fake','test','build')

if __name__=='__main__':unittest.main()
