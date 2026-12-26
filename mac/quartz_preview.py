# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Build a drag in memory via public Core Graphics. Never post it; never warp the cursor."""
import ctypes as C
import sys


class Point(C.Structure):
    _fields_ = [("x", C.c_double), ("y", C.c_double)]


def bind(lib, name, ret, *params):
    fn = getattr(lib, name)
    fn.argtypes = params
    fn.restype = ret
    return fn


def test_drags(rows):
    if sys.platform != "darwin":
        return {"skipped": "macOS only"}
    cg = C.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    cf = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    ptr, ui = C.c_void_p, C.c_uint32
    create = bind(cg,"CGEventCreateMouseEvent",ptr,ptr,ui,Point,ui)
    get_point = bind(cg,"CGEventGetLocation",Point,ptr)
    get_kind = bind(cg,"CGEventGetType",ui,ptr)
    release = bind(cf,"CFRelease",None,ptr)
    count = 0
    for row in rows:
        src, dst = row["source_pt"],row["target_pt"]
        if not all(0 < x < 1512 and 29 < y < 887 for x,y in (src,dst)):
            raise ValueError("outside fixture window")
        # Synthetic top-left (0,72) in desktop points. Not a real window lookup.
        for kind, fraction in [(5,0),(1,0)]+[(6,j/12) for j in range(1,13)]+[(2,1)]:
            x,y = (a+(b-a)*fraction for a,b in zip(src,dst))
            pt = Point(x,y+72)
            e = create(None,kind,pt,0)
            if not e:
                raise RuntimeError("CGEventCreateMouseEvent failed")
            try:
                actual = get_point(e)
                if get_kind(e)!=kind or (actual.x,actual.y)!=(pt.x,pt.y):
                    raise RuntimeError("event did not round-trip")
                count += 1
            finally:
                release(e)
    return {"quartz_events_in_memory": count,"posted":0}
