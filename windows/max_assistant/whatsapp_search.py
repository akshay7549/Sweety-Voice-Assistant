"""Open an existing WhatsApp Desktop chat using local screen text."""
import re
import hashlib
from dataclasses import dataclass
from pathlib import Path

import psutil

from .core import Action
from .perception import validate_window_target
from .vision import exact_matches, physical_screen_coordinates


CHAT_TIMESTAMP = re.compile(
    r'(?:\d{1,2}:\d{2}(?:\s*[ap]m)?|'
    r'\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|'
    r'today|yesterday|'
    r'mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)\.?',
    re.I,
)


@dataclass(frozen=True)
class PendingDraft:
    name: str
    text: str
    target: dict
    rect: tuple
    box: tuple
    proof: bytes


def composer_proof(vision, actions, rect, box):
    frame, current_rect = vision.capture_target(actions)
    try:
        if current_rect != rect:
            raise RuntimeError('WhatsApp window moved.')
        x, y, _, bottom = box
        with frame.crop((max(0, x - 8), max(0, y - 8), frame.width, min(frame.height, bottom + 8))) as composer:
            return hashlib.sha256(composer.tobytes()).digest()
    finally:
        frame.close()


def click_text(actions, vision, label, region):
    match = vision.prepare_click(actions, label, region=region)
    with physical_screen_coordinates():
        x, y = vision.verify_click(actions, match)
        vision.verify_click_point(actions, x, y)
        if actions.stop_event.is_set():
            raise RuntimeError('WhatsApp action stopped.')
        actions.execute(Action('click', {'x': x, 'y': y}))


def search_field_query(screen, rect):
    """Find text strictly between the sidebar title and its filter buttons."""
    width, height = rect[2] - rect[0], rect[3] - rect[1]
    headings = [box for box in exact_matches(screen, 'Chats')
                if box[0] < width * .20 and box[1] < height * .13]
    filters = [box for box in exact_matches(screen, 'All')
               if box[0] < width * .20 and box[1] < height * .33]
    if len(headings) != 1 or len(filters) != 1:
        raise RuntimeError('WhatsApp search field ki position verify nahi hui.')
    region = (headings[0][0], headings[0][3], width * .25, filters[0][1])
    candidates = []
    for line in screen.get('lines', []):
        words = [word for word in line.get('words', [])
                 if region[0] <= word['x'] and word['x'] + word['width'] <= region[2]
                 and region[1] < word['y'] and word['y'] + word['height'] < region[3]
                 and not (word['x'] > width * .20 and word['text'].casefold() in ('x', '×'))]
        if words:
            candidates.append(' '.join(word['text'] for word in words))
    if len(candidates) != 1:
        raise RuntimeError('WhatsApp search text unique nahi hai. Search field check karein.')
    return candidates[0], region


def open_saved_chat(actions, vision, name, *, draft=None, return_target=False):
    name = ' '.join(name.split())
    if not name or len(name) > 100 or any(ord(c) < 32 for c in name):
        raise ValueError('WhatsApp mein chat ka naam boliye.')
    if draft is not None and (not draft.strip() or len(draft) > 160 or any(ord(c) < 32 for c in draft)):
        raise ValueError('Screen-based draft ke liye ek short single-line message chahiye.')

    try:
        target = actions.focus_app('WhatsApp', read_only=True)
    except ValueError:
        actions.execute(Action('open_app', {'app': 'whatsapp'}))
        target = actions.focus_app('WhatsApp', read_only=True)
    executable = Path(psutil.Process(target['pid']).exe())
    if not executable.parent.name.casefold().startswith('5319275a.whatsappdesktop_'):
        raise RuntimeError('Official WhatsApp Desktop window verify nahi hui.')
    actions.focus_app('WhatsApp')

    def check():
        if actions.stop_event.is_set() or actions.input_target != target['hwnd']:
            raise RuntimeError('WhatsApp search stopped or target changed.')
        validate_window_target(target)
        actions.verify_input_target()

    def inspect(search_anchor=None, *, recent=False):
        check()
        frame, rect = vision.capture_target(actions)
        try:
            result = vision.ocr_image(frame)
            proofs = {box: frame.crop(box).tobytes() for box in saved_chat_rows(
                result, name, search_anchor, search_typed=True, recent=recent)} if search_anchor else {}
            return result, rect, proofs
        finally:
            frame.close()

    def click(label, *, region=None):
        check()
        click_text(actions, vision, label, region)

    def finish(rect):
        staged = finish_chat(actions, inspect, click, check, name, draft, rect)
        if staged is None:
            return target if return_target else f'WhatsApp mein {name} ki chat khul gayi.'
        return PendingDraft(name, draft, target, rect, staged, composer_proof(vision, actions, rect, staged))

    def open_match(match, proofs, rect):
        with physical_screen_coordinates():
            check()
            frame, current_rect = vision.capture_target(actions)
            try:
                if current_rect != rect or frame.crop(match).tobytes() != proofs[match]:
                    raise RuntimeError('WhatsApp chat row changed before click.')
            finally:
                frame.close()
            x = rect[0] + (match[0] + match[2]) // 2
            y = rect[1] + (match[1] + match[3]) // 2
            vision.verify_click_point(actions, x, y)
            actions.execute(Action('click', {'x': x, 'y': y}))
        for _ in range(4):
            if actions.stop_event.wait(.35):
                raise RuntimeError('WhatsApp chat opening stopped.')
            result, current_rect, _ = inspect()
            if current_rect != rect:
                raise RuntimeError('WhatsApp window moved while opening the chat.')
            if chat_header_matches(result, name, rect):
                actions.whatsapp_verified_chat = (name.casefold(), target)
                return True
        return False

    def find_search(screen):
        search = 'Search or start a new chat'
        boxes = exact_matches(screen, search)
        if boxes:
            return search, boxes
        # The blinking caret can merge with the first OCR word in the focused field.
        suffix = 'or start a new chat'
        suffix_boxes = exact_matches(screen, suffix)
        if len(suffix_boxes) == 1:
            box = suffix_boxes[0]
            prefixes = [word for line in screen.get('lines', []) for word in line.get('words', [])
                        if word['text'].casefold().endswith('earch') and abs(word['y'] - box[1]) <= 10
                        and 0 <= box[0] - word['x'] - word['width'] <= 16]
            if len(prefixes) == 1:
                return suffix, [(prefixes[0]['x'], box[1], box[2], box[3])]
        return search, []

    before, rect, _ = inspect()
    if chat_header_matches(before, name, rect):
        return finish(rect)
    search, search_boxes = find_search(before)
    if len(search_boxes) == 1:
        # Existing chats appear in WhatsApp's own visible recent/pinned order.
        _, current_rect, recent_proofs = inspect(search_boxes[0], recent=True)
        if current_rect != rect:
            raise RuntimeError('WhatsApp window moved while checking recent chats.')
        if recent_proofs:
            match = min(recent_proofs, key=lambda box: (box[1], box[0]))
            if open_match(match, recent_proofs, rect):
                return finish(rect)
        before, rect, _ = inspect()
        search, search_boxes = find_search(before)
    width, height = rect[2] - rect[0], rect[3] - rect[1]
    heading = [box for box in exact_matches(before, 'Chats')
               if box[0] < width * .20 and box[1] < height * .13]
    filters = [box for box in exact_matches(before, 'All')
               if box[0] < width * .20 and box[1] < height * .33]
    existing_query = []
    if not search_boxes and len(heading) == len(filters) == 1:
        existing_query = [box for box in exact_matches(before, name)
                          if heading[0][3] < box[1] < filters[0][1] and box[0] < width * .25]
    if len(search_boxes) != 1 and len(existing_query) != 1:
        if not return_target and chat_header_matches(before, name, rect):
            return finish(rect)
        # Remove the blinking search caret before taking a pixel proof of its text.
        click('Chats', region=(0, 0, width * .20, height * .13))
        before, current_rect, _ = inspect()
        if current_rect != rect:
            raise RuntimeError('WhatsApp window moved before clearing search.')
        old_query, region = search_field_query(before, rect)
        click(old_query, region=region)
        for key in ('ctrl+a', 'backspace'):
            check()
            actions.execute(Action('press_key', {'key': key}))
        # Blur the caret before checking the empty placeholder with OCR.
        click('Chats', region=(0, 0, width * .20, height * .13))
        for _ in range(4):
            actions.stop_event.wait(.25)
            reset, reset_rect, _ = inspect()
            if reset_rect != rect:
                raise RuntimeError('WhatsApp window moved while clearing search.')
            search, search_boxes = find_search(reset)
            if len(search_boxes) == 1:
                break
        if len(search_boxes) != 1:
            raise RuntimeError('WhatsApp search clear hone ka result verify nahi hua.')
    if len(existing_query) == 1:
        left, top, right, bottom = existing_query[0]
        anchor = (left, top, max(right, round(width * .22)), bottom)
    else:
        anchor = search_boxes[0]
        click(search)
        for _ in range(3):
            actions.stop_event.wait(.25)
            focused, current_rect, _ = inspect()
            if current_rect != rect:
                raise RuntimeError('WhatsApp window moved while focusing search.')
            if exact_matches(focused, 'Recent searches'):
                break
        else:
            raise RuntimeError('WhatsApp search focus verify nahi hua.')
        check()
        actions.execute(Action('type_text', {'text': name}))

    previous = None
    for _ in range(4):
        if actions.stop_event.wait(.35):
            raise RuntimeError('WhatsApp search stopped.')
        _, current_rect, proofs = inspect(anchor)
        if current_rect != rect:
            raise RuntimeError('WhatsApp window moved during search.')
        matches = sorted(proofs, key=lambda box: (box[1], box[0]))
        if matches and previous == matches[0]:
            match = matches[0]
            break
        previous = matches[0] if matches else None
    else:
        raise RuntimeError(f'WhatsApp mein {name} ki matching chat nahi mili. Naam WhatsApp mein kaise dikh raha hai?')

    if open_match(match, proofs, rect):
        return finish(rect)
    raise RuntimeError('WhatsApp chat header verify nahi hua.')


def read_saved_chat(actions, vision, name):
    """Read the visible conversation only after rechecking its exact pinned identity."""
    target = open_saved_chat(actions, vision, name, return_target=True)
    actions.verify_input_target()
    validate_window_target(target)
    if actions.stop_event.is_set() or actions.input_target != target['hwnd']:
        raise RuntimeError('WhatsApp reading stopped or target changed.')
    frame, rect = vision.capture_target(actions)
    try:
        result = vision.ocr_image(frame)
        if not chat_header_matches(result, name, rect):
            raise RuntimeError('WhatsApp chat badal gayi. Text nahi padha gaya.')
        width, height = frame.size
        heading_top = min(box[1] for box in exact_matches(result, 'Chats'))
        header = [box for box in exact_matches(result, name)
                  if box[0] > width * .23 and abs(box[1] - heading_top) <= 18]
        if len(header) != 1:
            raise RuntimeError('WhatsApp chat header unique nahi hai.')
        left, top, _, bottom = header[0]
        lines = []
        for line in result.get('lines', []):
            words = [word['text'] for word in line.get('words', [])
                     if word['x'] >= left and bottom + height * .02 < word['y'] < height * .85]
            if words:
                lines.append(' '.join(words))
        actions.verify_input_target()
        validate_window_target(target)
        if actions.stop_event.is_set():
            raise RuntimeError('WhatsApp reading stopped.')
        return {'contact': name, 'scope': 'visible conversation text only; some text may be clipped or unreadable',
                'text': '\n'.join(lines)[:12000]}
    finally:
        frame.close()


def call_toolbar_point(frame, header_top, kind):
    """Match the installed WhatsApp toolbar's video, phone, search and menu icons together."""
    import cv2
    import numpy as np
    from PIL import Image

    assets = Path(__file__).resolve().parent / 'assets'
    if not assets.is_dir():
        assets = assets.parent.parent / 'assets'
    with Image.open(assets / 'whatsapp-call-toolbar.png') as asset:
        template = np.array(asset.convert('L'))
    left, top = round(frame.width * .55), max(0, header_top - 42)
    with frame.crop((left, top, frame.width, min(frame.height, header_top + 42))) as toolbar:
        pixels = np.asarray(toolbar.convert('L'), dtype=np.int16)
    mask = (np.abs(pixels - np.median(pixels)) >= 84).astype(np.uint8) * 255
    candidates = []
    for scale in (.67, .75, .80, .86, .92, 1.0, 1.08, 1.16, 1.23, 1.33, 1.5):
        resized = cv2.resize(template, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
        h, w = resized.shape
        if h > mask.shape[0] or w > mask.shape[1]:
            continue
        matches = cv2.matchTemplate(mask, resized, cv2.TM_CCOEFF_NORMED)
        _, score, _, (x, y) = cv2.minMaxLoc(matches)
        if score >= .86:
            candidates.append((score, x, y, scale))
    if not candidates:
        raise RuntimeError('Is WhatsApp layout mein call toolbar verify nahi hua.')
    _, x, y, scale = max(candidates)
    if any(abs(other_x - x) > 14 or abs(other_y - y) > 8 for _, other_x, other_y, _ in candidates):
        raise RuntimeError('WhatsApp mein ek unique call toolbar nahi mila.')
    center = 20 if kind == 'video' else 90
    return (left + x + round(center * scale), top + y + round(17 * scale))


def call_saved_chat(actions, vision, name, kind, approve):
    if kind not in ('voice', 'video'):
        raise ValueError('Choose voice or video call.')
    name = ' '.join(name.split())
    target = open_saved_chat(actions, vision, name, return_target=True)

    def observe():
        validate_window_target(target)
        if actions.input_target != target['hwnd'] or actions.stop_event.is_set():
            raise RuntimeError('WhatsApp call stopped or target changed.')
        frame, rect = vision.capture_target(actions)
        with frame:
            result = vision.ocr_image(frame)
            if not chat_header_matches(result, name, rect):
                raise RuntimeError('WhatsApp chat badal gayi. Call nahi laga.')
            heading = min(box[1] for box in exact_matches(result, 'Chats'))
            return rect, call_toolbar_point(frame, heading, kind)

    rect, point = observe()
    if not approve(f'{name} ko WhatsApp {kind} call kar doon?'):
        raise PermissionError('Call cancelled.')
    if actions.focus_app('WhatsApp', read_only=True) != target:
        raise RuntimeError('WhatsApp window badal gayi. Call nahi laga.')
    actions.focus_app('WhatsApp')
    if observe() != (rect, point):
        raise RuntimeError('WhatsApp call button ya window badal gayi.')
    with physical_screen_coordinates():
        x, y = rect[0] + point[0], rect[1] + point[1]
        vision.verify_click_point(actions, x, y)
        if actions.stop_event.is_set():
            raise RuntimeError('WhatsApp call stopped.')
        actions.execute(Action('click', {'x': x, 'y': y}))
    return f'WhatsApp mein {name} ka {kind} call button press kiya. Connection status verify nahi hua.'


def _avatar_prefix_matches(prefix, name, box, *, edge=None):
    if not prefix or len(prefix) > 2:
        return False
    parts = re.findall(r'[^\W\d_]+', name, re.UNICODE)
    initials = {parts[0][0].casefold()} if parts else set()
    if len(parts) > 1:
        initials.update(((parts[0][0] + parts[1][0]).casefold(), (parts[0][0] + parts[-1][0]).casefold()))
    elif parts:
        initials.add(parts[0][:2].casefold())
    badge = ''.join(word['text'] for word in prefix).casefold()
    avatar_right = max(word['x'] + word['width'] for word in prefix)
    return (badge.isalpha() and badge in initials and (edge is None or min(word['x'] for word in prefix) < edge)
            and box[0] - avatar_right >= max(16, box[3] - box[1]))


def chat_header_matches(result, name, rect):
    headings = exact_matches(result, 'Chats')
    if not headings:
        return False
    top = min(box[1] for box in headings)
    width = rect[2] - rect[0]
    expected = ' '.join(name.split()).casefold()
    for line in result.get('lines', []):
        words = [word for word in line.get('words', [])
                 if width * .23 < word['x'] < width * .78 and abs(word['y'] - top) <= 18]
        if ' '.join(word['text'] for word in words).casefold() == expected:
            return True
        for box in exact_matches({'lines': [{'words': words}]}, name):
            prefix = [word for word in words if word['x'] < box[0]]
            suffix = [word for word in words if word['x'] >= box[2]]
            if not suffix and _avatar_prefix_matches(prefix, name, box):
                return True
    return False


def finish_chat(actions, inspect, click, check, name, draft, rect):
    if draft is None:
        return None

    composer = 'Type a message'
    width = rect[2] - rect[0]
    height = rect[3] - rect[1]
    # The focused composer has a blinking caret that can hide the placeholder in OCR.
    click('Chats', region=(0, 0, width * .30, height * .22))
    for _ in range(4):
        result, current_rect, _ = inspect()
        if current_rect != rect:
            raise RuntimeError('WhatsApp chat changed before the draft.')
        if not chat_header_matches(result, name, rect):
            actions.stop_event.wait(.25)
            continue
        boxes = exact_matches(result, composer)
        if len(boxes) == 1 and boxes[0][0] >= width * .23 and boxes[0][1] >= height * .85:
            composer_box = boxes[0]
            try:
                click(composer, region=(width * .23, height * .85, width, height))
                break
            except ValueError:
                pass
        actions.stop_event.wait(.25)
    else:
        raise RuntimeError('WhatsApp ka khaali composer verify nahi hua.')
    focused, focused_rect, _ = inspect()
    if focused_rect != rect or not chat_header_matches(focused, name, rect):
        raise RuntimeError('WhatsApp draft target changed.')
    check()
    actions.execute(Action('type_text', {'text': draft}))
    # A blinking text caret can merge with the final letter in Windows OCR.
    # Defocus before reading back, not only after a successful readback.
    click('Chats', region=(0, 0, width * .30, height * .22))
    for _ in range(3):
        actions.stop_event.wait(.35)
        result, current_rect, _ = inspect()
        if current_rect != rect:
            break
        matching = [box for box in exact_matches(result, draft)
                    if abs(box[0] - composer_box[0]) <= 16 and abs(box[1] - composer_box[1]) <= 16]
        if len(matching) == 1 and chat_header_matches(result, name, rect):
            click('Chats', region=(0, 0, width * .30, height * .22))
            actions.stop_event.wait(.25)
            check()
            return matching[0]
    raise RuntimeError('Draft screen par verify nahi hua. Chat check karein.')


def send_saved_draft(actions, vision, pending):
    target = actions.focus_app('WhatsApp', read_only=True)
    if target != pending.target:
        raise RuntimeError('Draft wali WhatsApp window badal gayi.')
    actions.focus_app('WhatsApp')
    if actions.input_target != target['hwnd'] or actions.stop_event.is_set():
        raise RuntimeError('WhatsApp target verify nahi hua.')
    validate_window_target(target)
    frame, rect = vision.capture_target(actions)
    try:
        if rect != pending.rect or not chat_header_matches(vision.ocr_image(frame), pending.name, rect):
            raise RuntimeError('WhatsApp chat badal gayi. Send nahi hua.')
    finally:
        frame.close()
    if composer_proof(vision, actions, rect, pending.box) != pending.proof:
        raise RuntimeError('WhatsApp draft badal gaya. Send nahi hua.')

    x, y, right, bottom = pending.box
    click_text(actions, vision, pending.text, (x - 8, y - 8, right + 8, bottom + 8))
    validate_window_target(target)
    actions.verify_input_target()
    if actions.stop_event.is_set():
        raise RuntimeError('WhatsApp send stopped.')
    actions.execute(Action('press_key', {'key': 'enter'}))
    width=rect[2]-rect[0];height=rect[3]-rect[1]
    click_text(actions,vision,'Chats',(0,0,width*.30,height*.22))

    for _ in range(4):
        if actions.stop_event.wait(.35):
            break
        frame, current = vision.capture_target(actions)
        try:
            result = vision.ocr_image(frame)
            if current == rect and chat_header_matches(result, pending.name, rect) and any(
                box[0] >= x - 16 and box[1] >= y - 16 for box in exact_matches(result, 'Type a message')
            ):
                return f'WhatsApp ne {pending.name} ke draft ka Send action accept kiya.'
        finally:
            frame.close()
    return 'Send action bheja. Result confirm nahi hua. WhatsApp chat check karein.'


def saved_chat_rows(result, name, anchor, *, search_typed=False, recent=False):
    """Reject partial-name rows, search terms, and matches in message previews."""
    left, top, right, bottom = anchor
    sections = sorted((box[1], box[3], label) for label in ('Chats', 'Contacts', 'Groups in common', 'Messages')
                      for box in exact_matches(result, label) if box[0] < left and box[1] > bottom)
    if not recent and not search_typed and not any(box[1] <= bottom and left - 12 <= box[0] <= right for box in exact_matches(result, name)):
        return []
    ranges = [(end, sections[index + 1][0] if index + 1 < len(sections) else float('inf'))
              for index, (_, end, label) in enumerate(sections) if label in ('Chats', 'Contacts')]
    if search_typed and sections and sections[0][2] != 'Chats':
        # OCR can omit Chats above the first result while retaining a later section.
        ranges.append((bottom, sections[0][0]))
    if recent:
        ranges = [(bottom, float('inf'))]
    matches = set()
    for line in result.get('lines', []):
        words = line.get('words', [])
        if not words:
            continue
        candidate = exact_matches({'lines': [line]}, name)
        for box in candidate:
            if not any(start < box[1] < stop for start, stop in ranges) or not left <= box[0] <= right:
                continue
            prefix = [word for word in words if word['x'] < box[0]]
            if prefix and not _avatar_prefix_matches(prefix, name, box, edge=left):
                continue
            trailing = [word for word in words if word['x'] >= box[2]]
            tail = ' '.join(word['text'] for word in trailing)
            separated_timestamp = (trailing and trailing[0]['x'] - box[2] >= max(24, (box[3] - box[1]) * 2)
                                   and CHAT_TIMESTAMP.fullmatch(tail))
            if not tail or separated_timestamp:
                matches.add(box)
    return sorted(matches)
