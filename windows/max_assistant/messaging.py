"""Exact WhatsApp messages, resolving names locally from WhatsApp or optional owner mappings."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import urllib.parse


def name_key(name):
    return re.sub(r'\s+', ' ', str(name).strip()).casefold()


def phone_number(value):
    value = str(value).strip()
    if not re.fullmatch(r'\+?[0-9 ()-]+', value):
        raise ValueError('Phone number mein country code aur digits use karo, jaise +91 followed by the number.')
    digits = re.sub(r'[^0-9]', '', value)
    if not re.fullmatch(r'[1-9][0-9]{7,14}', digits):
        raise ValueError('Full international phone number chahiye: country code ke saath 8–15 digits; leading zero nahi.')
    return digits


def validate_contact(name, phone, aliases='', whatsapp_label=''):
    name = str(name).strip()
    if not name or len(name) > 100:
        raise ValueError('Contact name 1–100 characters hona chahiye.')
    aliases = [part.strip() for part in aliases.split(',') if part.strip()] if isinstance(aliases, str) else aliases
    if not isinstance(aliases, list) or any(not isinstance(alias, str) or not 0 < len(alias) <= 100 for alias in aliases):
        raise ValueError('Invalid contact aliases')
    if len(str(whatsapp_label)) > 200:
        raise ValueError('WhatsApp label must have at most 200 characters.')
    return {'name': name, 'phone': phone_number(phone), 'aliases': aliases,
            'whatsapp_label': str(whatsapp_label).strip() or name}


def confirmation_decision(text):
    heard = name_key(text).rstrip('.!।')
    if heard in ('haan', 'han', 'ha', 'हाँ', 'हां', 'send message', 'confirm send', 'send it', 'haan bhejo', 'bhej do', 'भेज दो', 'हाँ भेजो'):
        return True
    if heard in ('cancel', 'no', 'stop', 'nahi', 'nahin', 'mat bhejo', 'नहीं', 'नही', 'रुको'):
        return False
    return None


@dataclass(frozen=True)
class MessageDraft:
    name: str
    phone: str
    text: str
    whatsapp_label: str
    source: str = 'local'


class WhatsAppContactLookupUnavailable(RuntimeError):
    """The Desktop layout does not expose the control needed for native lookup."""


def resolve_message(args, contacts, lookup=None):
    # Numbers come from a verified WhatsApp lookup or an optional owner mapping, never AI output.
    if not isinstance(args, dict) or set(args) != {'contact', 'text'}:
        raise ValueError('WhatsApp action needs only the saved contact name and exact text, not a model-provided number.')
    key, text = name_key(args['contact']), args['text']
    if not isinstance(text, str) or not text.strip() or len(text) > 2000:
        raise ValueError('Message must have 1–2000 characters.')
    matches = []
    for item in contacts.values():
        record = validate_contact(item['name'], item['phone'], item.get('aliases', []), item.get('whatsapp_label', ''))
        keys = {name_key(record['name']), *(name_key(alias) for alias in record['aliases'])}
        if key in keys:
            matches.append(record)
    if not matches:
        if lookup is None:raise ValueError('WhatsApp saved-name lookup is unavailable. Use the exact saved WhatsApp name, or an optional local alias.')
        if not key or len(str(args['contact']))>100 or any(ord(c)<32 for c in str(args['contact'])):raise ValueError('Use a valid saved contact name')
        resolved=lookup(str(args['contact']).strip())
        if not isinstance(resolved,dict) or resolved.get('state')!='resolved' or resolved.get('source')!='whatsapp' or name_key(resolved.get('name',''))!=key:raise ValueError('WhatsApp contact identity could not be verified; no message prepared')
        return MessageDraft(str(resolved['name']),phone_number(resolved['phone']),text.strip(),str(resolved.get('label') or resolved['name']),'whatsapp')
    if len(matches) != 1:
        raise ValueError('Contact name ambiguous hai. Contacts mein unique name/alias use karo.')
    record = matches[0]
    return MessageDraft(record['name'], record['phone'], text.strip(), record['whatsapp_label'])


class WhatsAppDesktop:
    def __init__(self, scripts: Path, stop_event):
        self.scripts, self.stop_event = scripts, stop_event
        self.lock = threading.Lock()
        self.process = None

    def cancel(self):
        with self.lock:
            if self.process and self.process.poll() is None:
                self.process.terminate()

    def _native(self, mode, draft, handle=0):
        if self.stop_event.is_set():
            raise RuntimeError('WhatsApp action cancelled')
        payload = {'mode': mode, 'label': draft.whatsapp_label, 'phone': draft.phone,
                   'text': draft.text, 'handle': handle}
        with self.lock:
            if self.stop_event.is_set():
                raise RuntimeError('WhatsApp action cancelled')
            proc = subprocess.Popen(
                ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Mta', '-File', str(self.scripts / 'whatsapp.ps1')],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding='utf-8', errors='replace',
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            self.process = proc
        try:
            output, error = proc.communicate(json.dumps(payload, ensure_ascii=True), timeout=25)
            if proc.returncode:
                raise RuntimeError('WhatsApp Desktop layout/account could not be verified. No automatic retry. ' + error.strip()[-500:])
            result = json.loads(output.strip('\ufeff\r\n '))
            if not isinstance(result, dict) or not result.get('ok'):
                message = str(result.get('error', 'WhatsApp verification failed')) if isinstance(result, dict) else 'WhatsApp verification failed'
                if mode == 'lookup' and 'WhatsApp New chat control is not accessible on this layout.' in message:
                    raise WhatsAppContactLookupUnavailable(
                        'WhatsApp ka contact panel is layout mein accessible nahi hai. Saved chat naam se khol sakte ho.'
                    )
                raise RuntimeError(message)
            return result
        except subprocess.TimeoutExpired:
            proc.kill(); proc.communicate()
            raise RuntimeError('WhatsApp timed out. Check the chat before retrying; outcome may be unknown.') from None
        finally:
            with self.lock:
                if self.process is proc:
                    self.process = None

    def prepare(self, draft):
        if self.stop_event.is_set():
            raise RuntimeError('WhatsApp action cancelled')
        uri = 'whatsapp://send?' + urllib.parse.urlencode({'phone': draft.phone, 'text': draft.text}, quote_via=urllib.parse.quote)
        try:
            os.startfile(uri)
        except OSError:
            raise RuntimeError('WhatsApp Desktop install/login karo. Windows ko whatsapp: protocol handler nahi mila.') from None
        result = self._native('prepare', draft)
        if result.get('phone') != draft.phone or result.get('draft') != draft.text:
            raise RuntimeError('WhatsApp recipient/draft mismatch. Message nahi bheja gaya.')
        return result

    def lookup(self,name):
        if self.stop_event.is_set():raise RuntimeError('WhatsApp lookup stopped')
        try:os.startfile('whatsapp://')
        except OSError:raise RuntimeError('WhatsApp Desktop install/login is required for saved-contact lookup') from None
        return self._native('lookup',MessageDraft(name,'','',name,'whatsapp'))

    def send(self, draft, prepared):
        if self.stop_event.is_set():
            raise RuntimeError('WhatsApp action cancelled')
        if prepared.get('phone') != draft.phone or prepared.get('draft') != draft.text or not prepared.get('handle'):
            raise RuntimeError('Missing verified WhatsApp draft')
        result = self._native('send', draft, prepared['handle'])
        if result.get('state') == 'submitted':
            return f'WhatsApp ne {draft.name} ke liye Send action accept kiya; delivery/read status verify nahi hua.'
        raise RuntimeError('WhatsApp send outcome unknown. Chat check karo; automatic retry nahi ki gayi.')

    def call(self,draft,kind):
        if kind not in ('voice','video'):raise ValueError('Choose voice or video call')
        if self.stop_event.is_set():raise RuntimeError('Call cancelled')
        os.startfile('whatsapp://send?phone='+draft.phone)
        result=self._native(kind+'call',MessageDraft(draft.name,draft.phone,'',draft.whatsapp_label))
        if result.get('state')!='call_requested' or result.get('phone')!=draft.phone:raise RuntimeError('Call result unverified; no automatic retry')
        return 'WhatsApp '+kind+' call requested to '+draft.name+'. Connection/answer status is not verified.'
