"""Emit at most one low-battery alert per discharge episode."""


class BatteryAlert:
    def __init__(self, threshold=20):
        self.threshold = threshold
        self.alerted = False
        self.was_plugged = None

    def update(self, battery, *, low_enabled=True, charger_enabled=False):
        if battery is None:
            return None
        unplugged = self.was_plugged is True and battery.power_plugged is False
        self.was_plugged = battery.power_plugged
        if battery.power_plugged or battery.percent >= self.threshold + 5:
            self.alerted = False
        elif low_enabled and battery.percent <= self.threshold and not self.alerted:
            self.alerted = True
            return f'Laptop battery {round(battery.percent)} percent hai. Charger laga lijiye.'
        if charger_enabled and unplugged:
            return 'Laptop charger disconnect ho gaya.'
        return None
