"""Verify the approved multi-size icon is embedded in a real Windows PE file."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import pefile


def verify(executable, icon):
    raw=icon.read_bytes()
    reserved,kind,count=struct.unpack_from('<HHH',raw)
    if (reserved,kind)!=(0,1):raise ValueError('Not a Windows icon')
    expected=set();sizes=[]
    for index in range(count):
        width,height,_,_,_,_,length,offset=struct.unpack_from('<BBBBHHII',raw,6+index*16)
        sizes.append([width or 256,height or 256])
        expected.add(hashlib.sha256(raw[offset:offset+length]).hexdigest())
    actual=set()
    # Setup carries gigabytes of appended payload; inspect only its PE resources.
    with executable.open('rb') as stream:
        header=stream.read(8*1024*1024)
    pe=pefile.PE(data=header,fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE']])
    try:
        for entry in pe.DIRECTORY_ENTRY_RESOURCE.entries:
            if entry.id!=3:continue
            for image in entry.directory.entries:
                for language in image.directory.entries:
                    data=language.data.struct
                    actual.add(hashlib.sha256(pe.get_data(data.OffsetToData,data.Size)).hexdigest())
    finally:pe.close()
    if not expected.issubset(actual):raise RuntimeError('Executable does not embed every approved icon size')
    return {'exe':executable.name,'approved_icon_frames':count,'sizes':sizes,'embedded_frames_match':True}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe',type=Path)
    parser.add_argument('--icon',type=Path,default=Path(__file__).resolve().parents[1]/'windows/assets/sweety.ico')
    args=parser.parse_args()
    print(json.dumps(verify(args.exe,args.icon),indent=2))
