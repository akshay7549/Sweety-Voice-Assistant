"""Warn once per low-space episode on the Windows system drive."""


class DiskAlert:
    def __init__(self):
        self.alerted = False

    def update(self, drive, free_bytes):
        free_gib = free_bytes / 1024**3
        if free_gib >= 7:
            self.alerted = False
        elif free_gib <= 5 and not self.alerted:
            self.alerted = True
            return f'{drive} drive mein {free_gib:.1f} GiB jagah baaki hai.'
        return None
