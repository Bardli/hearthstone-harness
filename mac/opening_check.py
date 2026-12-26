# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Window-only mulligan check. No screen files or OCR, no mouse calls."""
import ctypes as C
import time

CENTERS={3:(480,756,1030),4:(459,660,861,1062)}
W,H=756,443
class Rect(C.Structure):
    _fields_=[(k,C.c_double) for k in ('x','y','w','h')]

def frame(binding):
    return capture(binding, 0, 0, None, None, W, H)


def capture(binding, left, top, width, height, W, H):
    # Only read the particular client window authorized for this game.
    _,win,x,y,w,h=map(int,binding.split(':'))
    if w!=1512 or h not in (886,887) or win<=0:
        raise ValueError('unexpected_window')
    cg=C.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
    ptr=C.c_void_p
    size=C.c_size_t
    def call(name,restype,types,*args):
        f=getattr(cg,name)
        f.restype=restype
        f.argtypes=types
        return f(*args)
    if not call('CGPreflightScreenCaptureAccess',C.c_bool,[]):
        raise RuntimeError('no_window_capture_permission')
    width,height=width or w,height or h
    if min(left,top)<0 or width<=0 or height<=0 or left+width>w or top+height>h:
        raise ValueError('invalid_capture_bounds')
    im=call('CGWindowListCreateImage',ptr,[Rect,C.c_uint,C.c_uint,C.c_uint],Rect(x+left,y+top,width,height),8,win,1)
    if not im:raise RuntimeError('no_window_image')
    buf=(C.c_ubyte*(W*H*4))()
    cs=ctx=None
    try:
        if (call('CGImageGetWidth',size,[ptr],im),call('CGImageGetHeight',size,[ptr],im)) not in ((width,height),(width*2,height*2)):
            raise RuntimeError('unexpected_image_size')
        cs=call('CGColorSpaceCreateDeviceRGB',ptr,[])
        if not cs:raise RuntimeError('no_color_space')
        ctx=call('CGBitmapContextCreate',ptr,[ptr,size,size,size,size,ptr,C.c_uint],buf,W,H,8,W*4,cs,0x4001)
        if not ctx:raise RuntimeError('no_bitmap')
        call('CGContextDrawImage',None,[ptr,Rect,ptr],ctx,Rect(0,0,W,H),im)
    finally:
        if ctx:call('CGContextRelease',None,[ptr],ctx)
        if cs:call('CGColorSpaceRelease',None,[ptr],cs)
        call('CGImageRelease',None,[ptr],im)
    return bytes(buf)

def sample(pixels,total):
    if len(pixels)!=W*H*4:raise RuntimeError('incomplete_capture')
    cards=[]
    for x in CENTERS[total]:
        rows=[]
        for y in range(120,300):
            i=4*(y*W+x//2-50)
            rows.append(pixels[i:i+400])
        if max(max(row[::4]) for row in rows)<100 or len(set(rows))<32:
            raise RuntimeError('empty_card_region')
        cards.append(rows)
    return cards

def red(r,g,b):
    return r>=125 and r-g>=68 and r-b>=52 and r>=1.65*g

def measure(before,after):
    # Distinguish two crossing diagonal strokes from red artwork and banners.
    mask=[];added=0;changed=0
    for y,row in enumerate(after):
        a=bytearray(100)
        for i in range(0,400,4):
            r,g,b=row[i:i+3]
            u,v,w=before[y][i:i+3]
            changed+=abs(r-u)+abs(g-v)+abs(b-w)>85
            if red(r,g,b):
                a[i//4]=1
                added+=not red(u,v,w) or r-u>45
        mask.append(a)
    count=sum(map(sum,mask))
    if count<110:return dict(red=count,new=added,delta=changed,x=0)
    # Dilate horizontally by two samples to tolerate irregular brush edges.
    wide=[bytes(int(1 in row[max(0,x-2):x+3]) for x in range(100)) for row in mask]
    best=0
    for cx in range(36,66,3):
        for cy in range(36,140,3):
            if not wide[cy][cx]:continue
            for slope in (.8,1.1,1.4):
                for size in (15,24,32):
                    seq=range(3,size+1,2)
                    arms=[]
                    for dx,dy in ((1,1),(1,-1),(-1,1),(-1,-1)):
                        arms.append(sum(wide[cy+dy*int(k*slope)][cx+dx*k] for k in seq
                                        if 0<=cy+dy*int(k*slope)<180)/len(seq))
                    score=(sum(arms)/4+min(arms))/2
                    if score<=best:continue
                    off=sum(wide[cy+dy*k][cx+dx*k] for k in range(size//2,size+1,2)
                            for dx,dy in ((0,1),(0,-1),(1,0),(-1,0)))
                    best=max(best,score-.7*off/(4*len(range(size//2,size+1,2))))
    return dict(red=count,new=added,delta=changed,x=round(best,3))

def classify(before,after):
    d=measure(before,after)
    if d['x']>=.71 and d['new']>=120:
        flag='marked'
    elif d['delta']<650 and d['new']<75 and d['x']<.71:
        flag='clear'
    else:
        flag='uncertain'
    return dict(d,flag=flag)

def verify(total,slots,read,press,guard,attempt):
    wanted=set(slots)
    if len(wanted)!=len(slots) or not wanted.issubset(range(1,total+1)):
        raise ValueError('invalid_mulligan_slots')
    checks=attempt['checks']=[]
    guard()
    base=read()
    if len(base)!=total or any(measure(c,c)['x']>=.71 for c in base):
        raise RuntimeError('opening_not_clear')
    def inspect():
        guard()
        rows=read()
        if len(rows)!=total:raise RuntimeError('missing_slots')
        result=[classify(a,b) for a,b in zip(base,rows)]
        checks.append(result)
        return [v['flag'] for v in result]
    pending=list(slots)
    desired=['marked' if k in wanted else 'clear' for k in range(1,total+1)]
    for cycle in range(2):
        if pending:
            guard()
            press(pending)
            # Keep the existing 500 ms release-to-next-move interval.
            time.sleep(.5)
        state=inspect()
        time.sleep(.10)
        again=inspect()
        if state!=again or 'uncertain' in again:
            time.sleep(.18)
            state=again
            again=inspect()
        if state!=again or 'uncertain' in again:
            raise RuntimeError('opening_unverified')
        if again==desired:
            guard()
            press(['confirm'])
            attempt['visual_match']=True
            return
        if any(s=='marked' and d=='clear' for s,d in zip(again,desired)):
            raise RuntimeError('opening_unexpected_selection')
        pending=[k for k in slots if again[k-1]=='clear']
    raise RuntimeError('opening_missing_selection')

def run_checked(window,step,points,attempt,guard,invoke):
    total=step['total']
    slots=step.get('toggle_slots',[])
    mapping=dict(zip(slots+['confirm'],points))
    attempt.update(edges=[],batches=[],visual_match=False)
    def press(keys):
        batch=[mapping[k] for k in keys]
        p=invoke(batch)
        attempt['batches'].append(list(keys))
        attempt['code']=p.returncode
        edges=[list(map(float,row.split())) for row in p.stdout.splitlines()]
        attempt['edges'].extend(edges)
        if p.returncode or len(edges)!=len(keys):
            raise RuntimeError('native_aborted_no_retry:'+str(p.returncode))
    verify(total,slots,lambda:sample(frame(window),total),press,guard,attempt)
