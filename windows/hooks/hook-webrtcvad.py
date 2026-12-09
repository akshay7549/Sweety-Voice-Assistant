"""The maintained wheels distribution keeps the webrtcvad import name."""
from PyInstaller.utils.hooks import copy_metadata

datas=copy_metadata('webrtcvad-wheels')
hiddenimports=['_webrtcvad']
