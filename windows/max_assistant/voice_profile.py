"""Experimental local speaker similarity; never a vault password or Windows login replacement."""
import json,wave
from pathlib import Path
import numpy as np
from .credentials import _crypt,profile_directory

def embedding(path):
    with wave.open(str(path),'rb') as f:
        if f.getsampwidth()!=2 or f.getnchannels()!=1 or f.getframerate()!=16000:raise ValueError('Use mono 16-bit PCM / 16kHz WAV')
        return embedding_pcm(f.readframes(16000*15))

def embedding_pcm(pcm):
    data=np.frombuffer(pcm,dtype='<i2').astype(float)/32768
    if len(data)<16000 or np.sqrt(np.mean(data*data))<.005:raise ValueError('Speak clearly for at least one second')
    frames=np.stack([data[i:i+512]*np.hanning(512) for i in range(0,len(data)-512,160)])
    spectrum=np.log1p(np.abs(np.fft.rfft(frames))**2)
    # A simple spectral descriptor; replay/synthetic voice can defeat it.
    means=spectrum.mean(axis=0);vector=np.r_[means[1:129],spectrum.std(axis=0)[1:129]]
    return vector/max(np.linalg.norm(vector),1e-9)
def enroll(paths):
    if len(paths)!=3:raise ValueError('Record three samples of the same phrase')
    vectors=[embedding(p) for p in paths];mean=np.mean(vectors,axis=0);mean/=max(np.linalg.norm(mean),1e-9)
    path=profile_directory()/'voice-profile.dpapi';path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(_crypt(json.dumps({'version':1,'embedding':mean.tolist()}).encode(),True))
    return 'Experimental local voice profile saved encrypted; raw recordings are not retained. This is not secure biometric authentication.'
def verify(path):
    score = similarity(embedding(path))
    return {'similarity':round(score,4),'similar_voice_experimental':score>=.92,'warning':'Can accept replay/synthetic/other voices. No file, vault or Windows login permission is granted.'}

def similarity(vector):
    saved=profile_directory()/'voice-profile.dpapi'
    if not saved.exists():raise ValueError('Enroll three samples first')
    profile=json.loads(_crypt(saved.read_bytes(),False))
    reference = np.array(profile['embedding'])
    if profile.get('version') != 1 or reference.shape != vector.shape or not np.isfinite(reference).all():
        raise ValueError('Voice profile invalid. Enroll again.')
    return float(np.dot(vector, reference))


def matches_owner(pcm):
    try:
        return similarity(embedding_pcm(pcm)) >= .92
    except (OSError, ValueError, KeyError, TypeError):
        return False


OWNER_VOICE_DENIED = 'Main owner ki awaaz verify nahi kar paayi. Aap kisi aur ke device mein changes nahi kar sakte.'
