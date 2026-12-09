"""Use only an available ad skip control; never skip a track instead."""
import re


def skip_ad(page, check=lambda: None):
    check()
    label = re.compile(r'^(?:skip\s+(?:ad|ads|advertisement)(?:\s*\([0-9]+\))?|(?:विज्ञापन|ऐड|एड)\s*(?:छोड़ें|स्किप करें))$', re.I)
    controls = page.get_by_role('button', name=label)
    visible = [controls.nth(i) for i in range(controls.count())
               if controls.nth(i).is_visible() and controls.nth(i).is_enabled()]
    if not visible:
        # YouTube's current player may expose only "Skip"; constrain that
        # fallback to its actual ad-skip control rather than a next-track button.
        controls = page.locator('.ytp-ad-skip-button, .ytp-skip-ad-button')
        visible = [controls.nth(i) for i in range(controls.count())
                   if controls.nth(i).is_visible() and controls.nth(i).is_enabled()]
    if len(visible) != 1:
        raise ValueError('Ek available Skip ad button nahi mila. Ad abhi unskippable, countdown par, ya doosre Chrome tab mein ho sakta hai.')
    check()
    visible[0].click()
    # Click exactly once. A slow site must not lead to a second unintended click.
    try:
        visible[0].wait_for(state='hidden', timeout=2500)
        verified = True
    except Exception:
        verified = False
    return {'clicked': 'Skip ad', 'verified': verified,
            'result': 'Skip button hat gaya.' if verified else 'Click bheja; ad khatam hona verify nahi hua.'}
