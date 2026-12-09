"""Password-encrypted directory archives. Hiding is separate and is not encryption."""
import ctypes,io,os,stat,struct,tempfile,zipfile
from pathlib import Path,PurePosixPath
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC=b'MAXELV1\n';CHUNK=1024*1024;MAX_BYTES=2*1024**3
def derive(password,salt):
    if not isinstance(password,str) or len(password)<10:raise ValueError('Vault password kam se kam 10 characters ka rakho.')
    if len(password)>1024:raise ValueError('Password too long')
    return AESGCM(Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(password.encode('utf-8')))
class Writer(io.RawIOBase):
    def __init__(self,file,password):
        self.file=file;self.header=MAGIC+os.urandom(16)+os.urandom(4);file.write(self.header)
        self.aes=derive(password,self.header[8:24]);self.buffer=bytearray();self.index=0;self.position=0
    def writable(self):return True
    def seekable(self):return False
    def tell(self):return self.position
    def record(self,data):
        index=self.index.to_bytes(8,'big');self.index+=1
        cipher=self.aes.encrypt(self.header[24:]+index,data,self.header+index)
        self.file.write(struct.pack('>I',len(cipher)));self.file.write(cipher)
    def write(self,data):
        self.position+=len(data);self.buffer.extend(data)
        while len(self.buffer)>=CHUNK:self.record(bytes(self.buffer[:CHUNK]));del self.buffer[:CHUNK]
        return len(data)
    def finish(self):
        if self.buffer:self.record(bytes(self.buffer));self.buffer.clear()
        self.record(b'');self.file.flush();os.fsync(self.file.fileno())

def decrypt(archive,password):
    output=tempfile.TemporaryFile()
    try:
        with Path(archive).open('rb') as file:
            header=file.read(28)
            if len(header)!=28 or not header.startswith(MAGIC):raise ValueError('Not a Sweety vault')
            aes=derive(password,header[8:24]);index=0;total=0
            while True:
                length=file.read(4)
                if len(length)!=4:raise ValueError('Vault incomplete/corrupted')
                size=struct.unpack('>I',length)[0]
                if not 16<=size<=CHUNK+16:raise ValueError('Invalid vault record')
                cipher=file.read(size)
                if len(cipher)!=size:raise ValueError('Vault incomplete')
                counter=index.to_bytes(8,'big');index+=1
                try:data=aes.decrypt(header[24:]+counter,cipher,header+counter)
                except Exception:raise ValueError('Password galat hai ya vault corrupt hai.') from None
                if not data:
                    if file.read(1):raise ValueError('Unexpected trailing vault data')
                    break
                total+=len(data)
                if total>MAX_BYTES:raise ValueError('Vault size limit exceeded (2GB)')
                output.write(data)
        output.seek(0);return output
    except BaseException:output.close();raise

def files_in(source):
    source=Path(source)
    if source.is_symlink() or source.is_junction():raise ValueError('Links/junctions cannot be locked')
    files=[];dirs=[];total=0
    for base,folders,names in os.walk(source,followlinks=False):
        for name in folders+names:
            path=Path(base)/name
            if path.is_symlink() or path.is_junction():raise ValueError('Links/junctions cannot be locked')
            if path.is_dir():dirs.append(path);continue
            info=path.stat();total+=info.st_size;files.append((path,info.st_size,info.st_mtime_ns))
            if total>MAX_BYTES-CHUNK or len(files)>10000:raise ValueError('Vault limit: 2GB / 10,000 files')
    return files,dirs

def encrypt_folder(source,destination,password,remove_original=False,*,before_publish=lambda: None):
    source=Path(source).absolute();destination=Path(destination).absolute()
    if not source.is_dir() or source.is_symlink() or source.is_junction():raise ValueError('Choose a normal folder')
    if source==Path(source.anchor) or source==Path.home() or any(p.casefold() in ('windows','program files','program files (x86)','.git') for p in source.parts):raise ValueError('Protected system/profile folder')
    if destination.resolve().is_relative_to(source.resolve()):raise ValueError('Vault file must be outside the source folder')
    if destination.exists():raise ValueError('Destination already exists')
    files,dirs=files_in(source);destination.parent.mkdir(parents=True,exist_ok=True)
    temporary=destination.with_name(destination.name+'.'+os.urandom(6).hex()+'.tmp')
    try:
        with temporary.open('xb') as file:
            writer=Writer(file,password)
            with zipfile.ZipFile(writer,'w',compression=zipfile.ZIP_DEFLATED,allowZip64=True) as zipped:
                for folder in dirs:zipped.writestr(folder.relative_to(source).as_posix()+'/',b'')
                for path,_,_ in files:zipped.write(path,path.relative_to(source).as_posix())
            writer.finish()
        with decrypt(temporary,password) as plain,zipfile.ZipFile(plain) as zipped:
            if zipped.testzip():raise ValueError('Vault verification failed; originals retained')
        for path,size,stamp in files:
            current=path.stat()
            if path.is_symlink() or current.st_size!=size or current.st_mtime_ns!=stamp:raise ValueError('Source changed; originals retained. Close editing apps and retry.')
        if destination.exists():raise ValueError('Destination appeared while encrypting')
        before_publish()
        temporary.rename(destination)
        if remove_original:
            current_files,current_dirs=files_in(source)
            if {(str(p),s,t) for p,s,t in current_files}!={(str(p),s,t) for p,s,t in files} or set(current_dirs)!=set(dirs):raise ValueError('Source changed. Verified vault saved; originals retained.')
            for path,_,_ in files:path.unlink()
            for path in sorted(dirs,key=lambda p:len(p.parts),reverse=True):path.rmdir()
            source.rmdir()
        return str(destination)
    finally:
        if temporary.exists():temporary.unlink()

def unlock_folder(archive,destination,password,*,before_publish=lambda: None):
    destination=Path(destination).absolute()
    if destination.exists():raise ValueError('Restore to a NEW folder; existing files are never overwritten')
    destination.parent.mkdir(parents=True,exist_ok=True)
    with decrypt(archive,password) as plain,zipfile.ZipFile(plain) as zipped:
        infos=zipped.infolist()
        if len(infos)>20000 or sum(i.file_size for i in infos)>MAX_BYTES:raise ValueError('Vault contents exceed limits')
        seen=set()
        for item in infos:
            name=item.filename;p=PurePosixPath(name)
            if p.is_absolute() or not p.parts or any(x in ('..','') or ':' in x or '\\' in x or x.rstrip(' .')!=x for x in p.parts) or stat.S_ISLNK(item.external_attr>>16):raise ValueError('Unsafe archive entry')
            key=name.rstrip('/').casefold()
            if key in seen:raise ValueError('Duplicate archive entry')
            seen.add(key)
        with tempfile.TemporaryDirectory(prefix='.max-el-restore-',dir=destination.parent) as stage:
            root=Path(stage)/'contents';root.mkdir()
            zipped.extractall(root)
            before_publish()
            root.rename(destination)
    return str(destination)

def set_hidden(path,hidden):
    path=Path(path).absolute()
    if not path.exists():raise ValueError('File/folder missing')
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GetFileAttributesW.argtypes=[ctypes.c_wchar_p];kernel.GetFileAttributesW.restype=ctypes.c_uint32
    kernel.SetFileAttributesW.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32]
    attrs=kernel.GetFileAttributesW(str(path))
    if attrs==0xffffffff or not kernel.SetFileAttributesW(str(path),attrs|2 if hidden else attrs&~2):raise ctypes.WinError(ctypes.get_last_error())
    return 'Hidden attribute updated. This does not encrypt the file.'
