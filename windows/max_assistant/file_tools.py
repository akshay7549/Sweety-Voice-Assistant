"""Workspace-scoped file/document tools. Preview destructive changes before applying."""
from collections import defaultdict
from contextlib import closing
import ast,hashlib,json,os,re,shutil,sqlite3,stat,tempfile,uuid,zipfile
from pathlib import Path,PurePosixPath

def inside(root,value,must_exist=True):
    root=Path(root).resolve();candidate=Path(value)
    if not candidate.is_absolute():candidate=root/candidate
    if any(p in ('..','.git') for p in candidate.parts):raise ValueError('Unsafe/protected path')
    walk=candidate.absolute()
    while walk!=walk.parent:
        if walk.is_symlink() or walk.is_junction():raise ValueError('Links/junctions are not followed')
        walk=walk.parent
    result=candidate.resolve()
    if not result.is_relative_to(root):raise ValueError('Choose this file\'s parent as Workspace first')
    if must_exist and not result.exists():raise ValueError('Path missing')
    return result

def search_files(root,query='*'):
    root=Path(root);out=[]
    for base,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=[d for d in dirs if d not in ('.git','.venv','node_modules') and not (Path(base)/d).is_symlink() and not (Path(base)/d).is_junction()]
        import fnmatch
        for name in files:
            if fnmatch.fnmatch(name.casefold(),query.casefold()) or query.casefold() in name.casefold():out.append(str(Path(base)/name))
            if len(out)>=1000:return out
    return out

def duplicates(root,cancelled=lambda:False):
    by_size=defaultdict(list);groups=defaultdict(list)
    for path in search_files(root):
        p=inside(root,path)
        if p.is_file():by_size[p.stat().st_size].append(p)
    for size,paths in by_size.items():
        if len(paths)<2:continue
        for p in paths:
            if cancelled():raise RuntimeError('Cancelled')
            digest=hashlib.sha256()
            with p.open('rb') as stream:
                while block:=stream.read(1024*1024):
                    if cancelled():raise RuntimeError('Cancelled')
                    digest.update(block)
            groups[(size,digest.hexdigest())].append(str(p))
    return [paths for paths in groups.values() if len(paths)>1]

def organize_plan(root,folder):
    folder=inside(root,folder);types={'.png':'Images','.jpg':'Images','.jpeg':'Images','.webp':'Images','.pdf':'Documents','.docx':'Documents','.txt':'Documents','.xlsx':'Sheets','.csv':'Sheets','.mp3':'Audio','.wav':'Audio','.mp4':'Video','.zip':'Archives'}
    return [(str(p),str(folder/types.get(p.suffix.lower(),'Other')/p.name)) for p in folder.iterdir() if p.is_file() and not p.is_symlink() and not p.name.startswith('.')]

def rename_plan(root,folder,prefix):
    if not re.fullmatch(r'[\w -]{1,50}',prefix):raise ValueError('Use a simple filename prefix')
    folder=inside(root,folder)
    return [(str(p),str(folder/f'{prefix}-{i:03}{p.suffix}')) for i,p in enumerate(sorted(p for p in folder.iterdir() if p.is_file() and not p.is_symlink() and not p.name.startswith('.')),1)]

def move_fingerprint(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('Only regular files can be moved.')
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

def validate_moves(root,plan):
    validated=[];destinations=set()
    for a,b in plan:
        a=inside(root,a);b=inside(root,b,False)
        if a==b:continue
        if b.exists() or str(b).casefold() in destinations:raise ValueError('Target exists/duplicates; no files moved')
        destinations.add(str(b).casefold());validated.append((a,b))
    return validated

def apply_moves(root,plan,*,check=None):
    validated=validate_moves(root,plan)
    moved=[]
    created=[]
    try:
        for a,b in validated:
            if check is not None:
                check(a,b)
            if b.exists():
                raise ValueError('Destination already exists.')
            missing = []
            parent = b.parent
            while not parent.exists():
                missing.append(parent)
                parent = parent.parent
            for parent in reversed(missing):
                parent.mkdir()
                created.append(parent)
            a.rename(b)
            moved.append((a,b))
    except Exception:
        for a,b in reversed(moved):
            if b.exists() and not a.exists():b.rename(a)
        for folder in reversed(created):
            if folder.exists() and not any(folder.iterdir()):
                folder.rmdir()
        raise
    return f'{len(moved)} files moved/renamed.'

def zip_folder(root,source,destination):
    source=inside(root,source);destination=inside(root,destination,False)
    if destination.exists() or destination.is_relative_to(source):raise ValueError('ZIP must be new and outside source folder')
    temporary=destination.with_name(destination.name+'.tmp')
    try:
        with zipfile.ZipFile(temporary,'x',zipfile.ZIP_DEFLATED) as z:
            for name in search_files(source):
                p=inside(source,name);z.write(p,p.relative_to(source))
        temporary.rename(destination)
    finally:
        if temporary.exists():temporary.unlink()
    return str(destination)

def extract_zip(root,source,destination):
    source=inside(root,source);destination=inside(root,destination,False)
    if destination.exists():raise ValueError('Choose a NEW output folder')
    with zipfile.ZipFile(source) as z:
        infos=z.infolist()
        if len(infos)>10000 or sum(i.file_size for i in infos)>2*1024**3:raise ValueError('Archive exceeds 2GB/10,000-entry limit')
        seen=set()
        for i in infos:
            p=PurePosixPath(i.filename)
            if not p.parts or p.is_absolute() or any(x in ('..','') or ':' in x or '\\' in x or x.rstrip(' .')!=x for x in p.parts) or stat.S_ISLNK(i.external_attr>>16):raise ValueError('Unsafe ZIP path')
            name=i.filename.rstrip('/').casefold()
            if name in seen:raise ValueError('Duplicate ZIP entry')
            seen.add(name)
        with tempfile.TemporaryDirectory(prefix='.el-unzip-',dir=destination.parent) as temp:
            folder=Path(temp)/'files';folder.mkdir();z.extractall(folder);folder.rename(destination)
    return str(destination)

def document_text(path):
    path=Path(path)
    if path.stat().st_size>30*1024**2:raise ValueError('Document limit: 30MB')
    if path.suffix.lower()=='.pdf':
        from pypdf import PdfReader
        reader=PdfReader(path)
        if len(reader.pages)>500:raise ValueError('Document limit: 500 pages')
        return '\n'.join((page.extract_text() or '')[:30000] for page in reader.pages)[:1000000]
    if path.suffix.lower()=='.docx':
        from docx import Document
        d=Document(path);return '\n'.join(p.text for p in d.paragraphs)[:1000000]
    return path.read_text(encoding='utf-8',errors='replace')[:1000000]

def document_search(path,query,cache):
    path=Path(path).resolve();stamp=str(path.stat().st_mtime_ns)+':'+str(path.stat().st_size)
    with closing(sqlite3.connect(cache)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS chunks(path TEXT, stamp TEXT, n INT, text TEXT, PRIMARY KEY(path,n))')
        old=db.execute('SELECT stamp FROM chunks WHERE path=? LIMIT 1',(str(path),)).fetchone()
        if not old or old[0]!=stamp:
            text=document_text(path);db.execute('DELETE FROM chunks WHERE path=?',(str(path),))
            db.executemany('INSERT INTO chunks VALUES(?,?,?,?)',[(str(path),stamp,i,text[i*1500:i*1500+1800]) for i in range((len(text)+1499)//1500)])
        words=set(re.findall(r'\w+',query.casefold()));rows=db.execute('SELECT n,text FROM chunks WHERE path=?',(str(path),)).fetchall()
    ranked=sorted(rows,key=lambda row:sum(row[1].casefold().count(w) for w in words),reverse=True)
    return [{'chunk':n+1,'text':text} for n,text in ranked[:8] if not words or any(w in text.casefold() for w in words)]

def pdf_merge(paths,destination):
    from pypdf import PdfWriter
    destination=Path(destination)
    if destination.exists():raise ValueError('Output exists')
    writer=PdfWriter()
    try:
        for path in paths:writer.append(str(path))
        with destination.open('xb') as f:writer.write(f)
    finally:writer.close()
    return str(destination)

def pdf_split(source,destination):
    from pypdf import PdfReader,PdfWriter
    out=Path(destination)
    if out.exists():raise ValueError('Choose a NEW folder')
    reader=PdfReader(source)
    if len(reader.pages)>500:raise ValueError('Maximum 500 pages')
    out.mkdir()
    for i,page in enumerate(reader.pages,1):
        writer=PdfWriter();writer.add_page(page)
        with (out/f'page-{i:03}.pdf').open('xb') as f:writer.write(f)
        writer.close()
    return str(out)

def excel_edit(source,destination,operation,data):
    import openpyxl
    out=Path(destination)
    if out.exists() or Path(source).suffix.lower()!='.xlsx':raise ValueError('Use .xlsx input and a NEW output file')
    book=openpyxl.load_workbook(source,keep_links=False);sheet=book.active
    if sheet.max_row>100000:raise ValueError('Workbook limit: 100,000 rows')
    if operation=='append':
        rows=json.loads(data)
        if not isinstance(rows,list) or len(rows)>1000 or any(not isinstance(r,list) or len(r)>100 for r in rows):raise ValueError('Use JSON rows, e.g. [["Item",10],["Other",20]]')
        for row in rows:sheet.append([("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v) for v in row])
    elif operation=='sum':
        column=data.strip().upper()
        if not re.fullmatch('[A-Z]{1,3}',column):raise ValueError('Enter column letters e.g. B')
        sheet[f'{column}{sheet.max_row+1}']=f'=SUM({column}1:{column}{sheet.max_row})'
    elif operation=='bold':
        from openpyxl.styles import Font
        if not re.fullmatch(r'[A-Z]{1,3}\d+:[A-Z]{1,3}\d+',data.upper()):raise ValueError('Enter cell range, e.g. A1:D1')
        for row in sheet[data.upper()]:
            for cell in row:cell.font=Font(name=cell.font.name,size=cell.font.sz,bold=True)
    elif operation=='sort':
        col=int(data)-1
        if not 0<=col<sheet.max_column:raise ValueError('Enter 1-based column number')
        rows=list(sheet.iter_rows(min_row=2,values_only=True));rows.sort(key=lambda r:(r[col] is None,0 if isinstance(r[col],(int,float)) else 1,r[col] if isinstance(r[col],(int,float)) else str(r[col]).casefold()))
        for rownum,row in enumerate(rows,2):
            for colnum,val in enumerate(row,1):sheet.cell(rownum,colnum,val)
    else:raise ValueError('Unsupported Excel action')
    book.save(out);book.close();return str(out)+' (formulas recalculate when opened in Excel)'

def image_convert(source,destination):
    from PIL import Image
    if Path(destination).exists():raise ValueError('Output exists')
    with Image.open(source) as im:
        if im.width*im.height>40000000:raise ValueError('Image too large')
        if Path(destination).suffix.lower() in ('.jpg','.jpeg'):im=im.convert('RGB')
        im.save(destination)
    return str(destination)
def search_user_files(query, stopped):
    import fnmatch
    import os
    import time

    query = query.strip().casefold()
    if not query or len(query) > 240 or any(c in query for c in '/\\:'):
        raise ValueError('Give a filename or wildcard such as *.pdf.')
    roots = [Path.home()]
    if os.name == 'nt':
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for index in range(26):
            root = Path(f'{chr(65 + index)}:/')
            if mask & (1 << index) and ctypes.windll.kernel32.GetDriveTypeW(str(root)) == 3:
                roots.append(root)
    wildcard = any(c in query for c in '*?[')
    found = []
    visited = set()
    deadline = time.monotonic() + 12
    for root in roots:
        for base, dirs, files in os.walk(root, followlinks=False):
            if stopped() or time.monotonic() >= deadline or len(found) >= 100:
                return {'matches': sorted(found), 'partial': True}
            folder = Path(base)
            if folder in visited:
                dirs.clear()
                continue
            visited.add(folder)
            dirs[:] = [name for name in dirs if name.casefold() not in (
                'windows', 'program files', 'program files (x86)', 'programdata',
                '$recycle.bin', 'system volume information', 'appdata')
                and not (folder / name).is_symlink() and not (folder / name).is_junction()]
            for name in files:
                normalized = name.casefold()
                match = fnmatch.fnmatchcase(normalized, query) if wildcard else query in normalized
                if match and not (folder / name).is_symlink():
                    found.append(str(folder / name))
                    if len(found) >= 100:
                        return {'matches': sorted(found), 'partial': True}
    return {'matches': sorted(found), 'partial': False}

