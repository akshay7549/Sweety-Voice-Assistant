"""Windows physical monitor enumeration and DDC/CI brightness."""
import ctypes
from ctypes import wintypes as w


class PhysicalMonitor(ctypes.Structure):
    _fields_ = [('handle', w.HANDLE), ('name', w.WCHAR * 128)]


def manage_brightness(monitor='', percent=None):
    user = ctypes.WinDLL('user32', use_last_error=True)
    api = ctypes.WinDLL('dxva2', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(w.BOOL, w.HANDLE, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
    user.EnumDisplayMonitors.argtypes = [w.HDC, ctypes.POINTER(w.RECT), callback_type, w.LPARAM]
    api.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    api.GetPhysicalMonitorsFromHMONITOR.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(PhysicalMonitor)]
    api.DestroyPhysicalMonitors.argtypes = [w.DWORD, ctypes.POINTER(PhysicalMonitor)]
    api.GetMonitorBrightness.argtypes = [w.HANDLE] + [ctypes.POINTER(w.DWORD)] * 3
    api.SetMonitorBrightness.argtypes = [w.HANDLE, w.DWORD]
    logical = []

    @callback_type
    def collect(handle, dc, rect, data):
        area = rect.contents
        logical.append((handle, area.left, area.top))
        return True

    if not user.EnumDisplayMonitors(None, None, collect, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    rows, handles, groups = [], [], []
    try:
        for handle, left, top in sorted(logical, key=lambda item: (item[1], item[2])):
            count = w.DWORD()
            if not api.GetNumberOfPhysicalMonitorsFromHMONITOR(handle, ctypes.byref(count)) or not count.value:
                rows.append({'id': '', 'name': 'Display without physical monitor access', 'left': left, 'top': top, 'supported': False})
                handles.append(None)
                continue
            physical = (PhysicalMonitor * count.value)()
            if not api.GetPhysicalMonitorsFromHMONITOR(handle, count, physical):
                continue
            groups.append((count, physical))
            for item in physical:
                minimum, current, maximum = w.DWORD(), w.DWORD(), w.DWORD()
                supported = bool(api.GetMonitorBrightness(item.handle, ctypes.byref(minimum), ctypes.byref(current), ctypes.byref(maximum))) and maximum.value > minimum.value
                rows.append({'id': str(len(rows) + 1), 'name': item.name, 'left': left, 'top': top, 'supported': supported,
                             'percent': round(100 * (current.value - minimum.value) / (maximum.value - minimum.value)) if supported else None})
                handles.append((item.handle, minimum.value, maximum.value))
        if percent is None:
            return rows
        if not 0 <= percent <= 100 or not monitor.strip():
            raise ValueError('Choose a monitor ID or exact name and a brightness from 0 to 100.')
        key = monitor.strip().casefold()
        matches = [i for i, row in enumerate(rows) if key in (row['id'], row['name'].casefold())]
        if len(matches) != 1 or not rows[matches[0]]['supported']:
            raise ValueError('Unique DDC/CI brightness monitor not found. List monitors first and check DDC/CI in its menu.')
        handle, low, high = handles[matches[0]]
        if not api.SetMonitorBrightness(handle, low + round((high - low) * percent / 100)):
            raise RuntimeError('Monitor rejected the brightness change.')
        minimum, current, maximum = w.DWORD(), w.DWORD(), w.DWORD()
        verified = api.GetMonitorBrightness(handle, ctypes.byref(minimum), ctypes.byref(current), ctypes.byref(maximum))
        actual = round(100 * (current.value - low) / (high - low)) if verified else None
        return {'monitor': rows[matches[0]]['name'], 'requested_percent': percent, 'readback_percent': actual}
    finally:
        for count, physical in groups:
            api.DestroyPhysicalMonitors(count, physical)
