"""Temporary conversation cues from expressed feelings and measured speech activity."""
from collections import deque
import math
import re
import statistics

from .speech import rms


FEELINGS = {
    'stressed': r'stressed|tensed|anxious|pareshan|tension mein|परेशान|चिंतित',
    'sad': r'sad|upset|udaas|dukhi|उदास|दुखी',
    'happy': r'happy|excited|khush|खुश|उत्साहित',
    'frustrated': r'frustrated|angry|irritated|gusse mein|गुस्से में|नाराज|नाराज़',
    'tired': r'tired|exhausted|thaka|thaki|थका|थकी',
}
PREFIX = r"(?:\bi am|\bi'm|\bi feel|\bi am feeling|\bmain|\bmai|\bmein|\bmujhe|मैं|मुझे)\s+"
MODIFIERS = r'(?:(?:bahut|bohot|thoda|kaafi|really|very|a little|feeling|बहुत|थोड़ा|काफी)\s+){0,3}'
NEGATION = re.compile(r'\b(?:not|nahi|nhi|nahin)\b|नहीं|नही', re.I)
INDIRECT = re.compile(
    r'\b(?:if i|agar|lyrics|song|gaana|kahani|quote|'
    r'(?:he|she|my friend|mera dost|meri dost|usne)\s+(?:(?:ne|mujhe)\s+)?(?:said|says|told|bola|boli|kaha))\b'
    r'|अगर|उसने\s+कहा|गाना|कहानी', re.I)
QUESTION = re.compile(r'^\s*(?:(?:hu|hoon|hun|हूँ|हूं)\s*)?(?:\?|kya\b|क्या)', re.I)
LABELS = {'stressed': 'Stress', 'sad': 'Udaasi', 'happy': 'Khushi',
          'frustrated': 'Frustration', 'tired': 'Thakaan', 'unclear': 'Mood unclear'}
VOICE_CUES = ('tense_emphasis', 'upbeat_delivery', 'low_energy', 'hesitant_delivery', 'relaxed_delivery', 'unclear')


class VoiceProsody:
    """Keep bounded numeric measurements, without retaining microphone PCM."""
    def __init__(self):
        self.frames = deque(maxlen=300)

    def feed(self, pcm):
        duration = len(pcm) / 32000
        if duration:
            self.frames.append((duration, rms(pcm)))

    def reset(self):
        self.frames.clear()

    def summary(self, text):
        frames = list(self.frames)
        voiced = [index for index, (_, level) in enumerate(frames) if level >= 100]
        if not voiced:
            return {'voiced_seconds': 0, 'pace_wpm': None, 'energy_variation': None}
        frames = frames[voiced[0]:voiced[-1] + 1]
        levels = [level for _, level in frames if level >= 100]
        voiced_seconds = sum(duration for duration, level in frames if level >= 100)
        # Include pauses inside the utterance, excluding idle time before and after it.
        duration = sum(seconds for seconds, _ in frames)
        words = len(text.split())
        pace = round(words * 60 / duration) if duration >= 2 and words >= 5 and len(self.frames) < self.frames.maxlen else None
        mean = statistics.fmean(levels)
        variation = statistics.pstdev(levels) / mean if len(levels) > 1 else 0
        return {'voiced_seconds': round(voiced_seconds, 2), 'pace_wpm': pace,
                'energy_variation': round(variation, 2)}


def assess_expression(text, voice=None):
    """Detect explicit feeling statements, leaving indirect/unclear claims unlabelled."""
    normalized = ' '.join(str(text).replace('’', "'").split())
    normalized = re.sub(r'[“"][^”"]*[”"]', ' ', normalized)
    normalized = re.sub(r"(?<!\w)'[^']*'(?!\w)", ' ', normalized)
    feeling = 'unclear'
    matches = []
    for label, words in FEELINGS.items():
        pattern = PREFIX + MODIFIERS + '(?:' + words + r')(?=\s|$|[,.!])'
        for match in re.finditer(pattern, normalized, re.I):
            tail = re.split(r'\b(?:but|lekin|magar)\b|[,.!]|लेकिन', normalized[match.end():], maxsplit=1, flags=re.I)[0]
            if (not INDIRECT.search(normalized[:match.start()])
                    and not NEGATION.search(' '.join(tail.split()[:3])) and not QUESTION.search(tail)):
                matches.append((match.start(), label))
    direct_stress = re.match(
        r'(?:aaj\s+|abhi\s+|आज\s+)?' + MODIFIERS +
        r'(?:tension|stress|tanav|तनाव|टेंशन)\s+(?:hai|है)(?=\s|$|[,.!])', normalized, re.I)
    if direct_stress:
        tail = re.split(r'[,.;!]', normalized[direct_stress.end():], maxsplit=1)[0]
        if not NEGATION.search(' '.join(tail.split()[:3])) and not QUESTION.search(tail):
            matches.append((0, 'stressed'))
    if matches:
        feeling = max(matches)[1]
    return {'feeling': feeling, 'basis': 'expressed' if matches else 'unclear',
            'voice': voice or {'voiced_seconds': 0, 'pace_wpm': None, 'energy_variation': None}}


def cue_text(signal):
    feeling = signal.get('feeling', 'unclear')
    label = LABELS.get(feeling, LABELS['unclear'])
    text = f'{label} — aapke shabdon se cue' if signal.get('basis') == 'expressed' else label
    if signal.get('basis') == 'voice_estimate':
        text = f'{label} — AI ka awaaz se andaaza'
    pace = signal.get('voice', {}).get('pace_wpm')
    if isinstance(pace, (int, float)) and math.isfinite(pace):
        text += f' · bolne ki pace ~{round(pace)} words/min'
    variation = signal.get('voice', {}).get('energy_variation')
    if isinstance(variation, (int, float)) and signal.get('voice', {}).get('voiced_seconds', 0) >= 1:
        text += ' · voice energy varying' if variation >= .4 else ' · voice energy steady'
    return text


def voice_mood_declaration():
    return {
        'name': 'report_voice_feeling',
        'description': ('Report one tentative feeling cue from the current speaker’s actually heard voice and context. '
                        'Use only a meaningful audible cue. Respect explicit feelings and corrections. '
                        'Do not infer emotion from silence or label a quoted character. This only updates a local cue; it performs no device action.'),
        'parameters': {'type': 'OBJECT', 'properties': {
            'feeling': {'type': 'STRING', 'enum': list(LABELS)},
            'cue': {'type': 'STRING', 'enum': list(VOICE_CUES)},
        }, 'required': ['feeling', 'cue']},
    }


def combine_voice_report(text, report, voice):
    signal = assess_expression(text, voice)
    if signal['basis'] == 'expressed':
        return signal
    if (not isinstance(report, dict) or set(report) != {'feeling', 'cue'}
            or not isinstance(report.get('feeling'), str) or not isinstance(report.get('cue'), str)
            or report['feeling'] not in LABELS or report['cue'] not in VOICE_CUES):
        return signal
    if (NEGATION.search(text) or voice.get('voiced_seconds', 0) < .6
            or report['feeling'] == 'unclear' or report['cue'] == 'unclear'):
        return signal
    return {'feeling': report['feeling'], 'basis': 'voice_estimate',
            'voice_cue': report['cue'], 'voice': voice}


def voice_instruction(enabled=True):
    if not enabled:
        return 'Use a courteous, steady conversational voice. Do not label the owner’s mood. '
    return (
        'Use audible pace, hesitation and emphasis as tentative cues for reply tone only. '
        'When the owner hesitates mid-sentence, let them finish. Silence alone is neither a mood signal nor a request. '
        'Never initiate an action from silence, voice tone or inferred mood. Device actions require the same explicit spoken request as usual. '
        'For expressed stress or frustration, use a calm clear voice, acknowledge briefly, and offer one concrete step for the actual problem. '
        'For sadness or tiredness, use a gentler slightly slower delivery and ask once whether they want listening or practical help when unclear. '
        'For good news, use warm moderate enthusiasm. Avoid dramatic excitement, canned sympathy and repeatedly asking how they feel. '
        'Let the owner correct any inferred cue immediately. Never claim to know their emotional state or diagnose a condition. '
        'When a meaningful audible emotional cue is present, report it once with report_voice_feeling while continuing the natural reply. '
        'The report is tentative. Never call a device tool to publish mood. '
        'Do not save an inferred mood as a lasting user fact. '
    )
