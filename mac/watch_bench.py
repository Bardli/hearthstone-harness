# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Measure file append to read-only state in a resident process. No game or GUI."""
import json
from pathlib import Path
import selectors
import statistics
import subprocess
import sys
import tempfile
import time
import mac_harness as m

def bench():
    with tempfile.TemporaryDirectory() as td, selectors.DefaultSelector() as sel:
        root=Path(td)
        folder=root/'Hearthstone_2026_01_01_11_00_00'
        folder.mkdir()
        log=folder/'Power.log'
        proc=subprocess.Popen([sys.executable,"-B",str(m.ROOT/'mac_harness.py'),"watch","--logs",td],
                              stdout=subprocess.PIPE,bufsize=0)
        try:
            sel.register(proc.stdout,selectors.EVENT_READ)
            def until(predicate):
                stop=time.monotonic()+4
                while time.monotonic()<stop and sel.select(max(0,stop-time.monotonic())):
                    line=proc.stdout.readline()
                    if not line:break
                    msg=json.loads(line)
                    if msg['input_enabled']:raise AssertionError(msg)
                    if predicate(msg):return msg
                raise RuntimeError("no matching response from watch")
            until(lambda r:r['status']=='waiting_for_log')
            data=m.SAMPLE.read_bytes()
            log.write_bytes(data)
            msg=until(lambda r:r['status']=='needs_decision')
            m.check('ticket' in msg and 'steps' not in msg,msg)
            suffix=data[data.index(b'D 18:01:00.0000033'):]
            times=[]
            for i in range(11,31):
                lines=suffix.replace(b'id=10\n',('id=%d\n'%i).encode(),1)
                t=time.perf_counter()
                with log.open("ab") as f:f.write(lines)
                msg=until(lambda r:r.get('options')==i and r['status']=='needs_decision')
                times.append(1000*(time.perf_counter()-t))
                m.check(len(msg["legal_options"])==4,msg)
            (root/'Hearthstone_2026_01_01_12_00_00').mkdir()
            until(lambda r:r['status']=='waiting_for_log' and '12_00_00' in r['file'])
            return {"synthetic_append_to_state_n":len(times),"median_ms":round(statistics.median(times),2),
                    "p95_ms":round(sorted(times)[18],2),"rotation_no_stale_preview":True}
        finally:
            proc.terminate()
            proc.wait(timeout=4)
            proc.stdout.close()

if __name__=="__main__": print(json.dumps(bench()))
