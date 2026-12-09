"""Sweety uses Google Chrome for browser work."""
from pathlib import PureWindowsPath
import re


CHROME_NAMES = frozenset({'browser', 'web browser', 'default browser', 'chrome',
                          'google chrome', 'chrome browser', 'ब्राउज़र', 'ब्राउजर', 'क्रोम'})
OTHER_BROWSERS = frozenset({
    'edge', 'microsoftedge', 'msedge', 'firefox', 'mozillafirefox', 'firefoxprivatebrowsing',
    'privatebrowsing', 'brave', 'bravebrowser', 'opera', 'operagx', 'vivaldi', 'iexplore',
    'internetexplorer', 'safari', 'torbrowser', 'chromium', 'waterfox', 'librewolf',
    'lockdownbrowseroem', 'कोईऔरब्राउज़र', 'एज', 'फायरफॉक्स',
})


def other_browser(name):
    stem = PureWindowsPath(str(name)).name.casefold().removesuffix('.exe')
    return re.sub(r'[^\w]+', '', stem).replace('_', '') in OTHER_BROWSERS


def require_chrome_browser(name):
    if other_browser(name):
        raise PermissionError('Sweety browser ke liye sirf Google Chrome use karti hai.')
