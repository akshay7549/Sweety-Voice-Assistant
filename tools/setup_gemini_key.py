"""Read credential from a non-echoing pipe, validate with Google, then DPAPI-store."""
from pathlib import Path
import json
import getpass
import sys
import urllib.error
import urllib.request
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'windows'))
from max_assistant.credentials import save_key

print('Waiting for credential on stdin; input is not echoed or logged.', flush=True)
key = getpass.getpass('Credential (hidden): ').strip()
if not key or len(key)>4096: raise SystemExit('EMPTY_OR_INVALID_CREDENTIAL')
request = urllib.request.Request('https://generativelanguage.googleapis.com/v1beta/models', headers={'x-goog-api-key':key})
try:
    with urllib.request.urlopen(request, timeout=30) as response: result = json.load(response)
except urllib.error.HTTPError as error:
    print(json.dumps({'validated':False, 'http_status':error.code, 'saved':False}), flush=True)
    raise SystemExit(2)
except Exception:
    print(json.dumps({'validated':False, 'network_error':True, 'saved':False}), flush=True)
    raise SystemExit(3)
save_key(key)
models = result.get('models', [])
print(json.dumps({'validated':True, 'saved_encrypted':True,
    'live_models':[m['name'] for m in models if 'bidiGenerateContent' in m.get('supportedGenerationMethods',[])]}), flush=True)
