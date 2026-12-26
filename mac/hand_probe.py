# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Opt-in observation for practice and Standard ranked. Never infer play choices from pixels or store frames."""
import time

W, H = 680, 165
LEFT, TOP = 380, 720


def frame(window):
    import opening_check
    return opening_check.capture(window, LEFT, TOP, W, H, W, H)


def hover_centers(buf):
    """Locate the broad blue ribbon below a raised card, suppressing narrow glints."""
    if len(buf) != 4*W*H:
        raise ValueError('invalid_hand_frame')
    groups = []
    for x in range(0, W, 2):
        votes = 0
        for y in range(133, 152, 2):
            k = (W*y+x)*4
            r, g, b = buf[k:k+3]
            votes += (125 < b < 235 and b-r > 38 and b-g > 25 and 55 < r < 153 and g > 80)
        if votes >= 4:
            if not groups or x-groups[-1][-1] > 10:
                groups.append([])
            groups[-1].append(x)
    return [(v[0]+v[-1])//2 for v in groups if len(v) >= 46 and 112 <= v[-1]-v[0] <= 146]


def layout_delta(a, b, x):
    # Sparse gradients around the exposed top edge. Ignore most particle effects.
    if len(a) != 4*W*H or len(b) != len(a):
        raise ValueError('invalid_hand_frame')
    if not 40 <= x < W-40:
        raise ValueError('outside_hand_region')
    values = []
    for y in range(43, 123, 4):
        for u in range(x-36, x+37, 4):
            k = (W*y+u)*4
            values.append(sum(abs(a[k+i]-b[k+i]) for i in range(3))//3)
    return sorted(values)[len(values)*9//10]


def match(centers, slot, xs):
    # Crowded hand ribbon centers measured in the 680 x 165 calibration region.
    calibrated = {8:(158,211,264,317,370,423,476,529),
                  9:(155,202,249,297,344,391,438,485,532),
                  10:(153,195,238,280,322,365,407,449,492,534)}
    expected = calibrated.get(len(xs), xs)
    target = expected[slot-1]
    radius = min((abs(v-target) for v in expected if v != target), default=100)*.46
    if not centers:
        return 'no_ribbon'
    if len(centers) != 1:
        return 'ambiguous'
    if abs(centers[0]-target) <= radius:
        return 'matched'
    return 'offset'


def signature(state):
    return tuple((e.id,e.zone_pos,e.card_id,e.cost) for e in state.hand())


def observe(window, row, xs, before):
    # Shadow only. No timer or permission to press originates from these metrics.
    try:
        image = frame(window)
        centers = hover_centers(image)
        if before is None:
            row['initial_centers'] = centers
        else:
            row['layout_p90'] = layout_delta(before, image, xs[row['slot']-1])
            row['pre_centers'] = centers
        return image
    except (OSError, ValueError, RuntimeError, AttributeError) as exc:
        row['capture_error'] = str(exc)


def measure_hover(window, row, xs, can_observe=None):
    try:
        centers = hover_centers(frame(window))
        # One fresh observation only on absent evidence. Never override an
        # offset/ambiguous match and never send any extra pointer events.
        if not centers and can_observe is not None and can_observe():
            row['first_hover'] = 'no_ribbon'
            centers = hover_centers(frame(window))
        row['centers'] = centers
        row['hover'] = match(centers, row['slot'], xs)
        if centers and centers == row.get('pre_centers'):
            row['hover'] = 'already_raised'
        row['visual_candidate'] = (row['hover']=='matched' and
                                   row.get('layout_p90',256) <= 20 and not row.get('pre_centers'))
    except (OSError, ValueError, RuntimeError, AttributeError) as exc:
        row.update(capture_error=str(exc),visual_candidate=False)


class MouseGuard:
    """Observe physical input only. A takeover stays latched for the match."""
    def __init__(self, age=None):
        if age is None:
            import ctypes as c
            cg = c.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
            age = cg.CGEventSourceSecondsSinceLastEventType
            age.argtypes = (c.c_int32, c.c_uint32)
            age.restype = c.c_double
        self.age = age
        self.started = time.monotonic()
        self.stopped = False

    def clear(self):
        elapsed = time.monotonic()-self.started
        if any(self.age(1, event) < elapsed for event in (1,2,3,4,5,6,7,22,25,26,27)):
            self.stopped = True
        return not self.stopped
