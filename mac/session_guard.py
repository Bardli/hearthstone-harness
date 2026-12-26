# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Persistent input boundary and read-only pre-queue checks for the Mac client."""
import json
import os
import time
import hashlib
import tempfile
from pathlib import Path

LIMIT = 10000 * 1024
RESERVE = 6000 * 1024


def preflight(path, launch, *, configured=False):
    directory = path.parent
    if not directory.is_dir() or directory.stat().st_birthtime + 1 < launch:
        return dict(ready=False, reason='no_new_log_directory')
    if not path.exists():
        return dict(ready=True, reason='first_match', count=0, kb=0)
    if path.is_symlink() or not path.is_file():
        return dict(ready=False,reason='unexpected_log_path')
    size=path.stat().st_size
    with path.open('rb') as f:
        f.seek(max(0,size-65536))
        tail=f.read()
    if b'Truncating log' in tail:
        return dict(ready=False,reason='log_truncated')
    if size >= LIMIT-RESERVE and not (configured and size > LIMIT+256*1024):
        return dict(ready=False,reason='restart_between_games',kb=size//1024)
    return dict(ready=True,reason='headroom',kb=size//1024)


def checkpoint_paths(path, file_id, game, root=None):
    root=root or Path(tempfile.gettempdir())/('hs-codex-'+str(os.getuid()))
    name=hashlib.sha256(repr((str(path),file_id,game)).encode()).hexdigest()[:24]
    return root/(name+'.pending'),root/(name+'.jsonl')


def read_checkpoint(w, root=None):
    """Compact, advisory receipt lookup. Never clear a lock or return an input ticket."""
    s=w.state
    if (w.log_error or not w.file_id or s.game_seq<1 or s.log_truncated
            or s.identity_conflict or getattr(w,'_partial',b'')):
        return dict(status='unavailable',reason='incomplete_match')
    pending,events=checkpoint_paths(w.path,w.file_id,s.game_seq,root)
    info=dict(status='read_only',game=s.game_seq,game_type=s.game_type,
              format_type=s.format_type,phase=s.phase,turn=s.turn,options=s.options_id,
              player=s.local_player_id,submissions=s.submit_serial,choices=s.choice_submit_serial)
    if events.parent.is_symlink() or (events.parent.exists() and
            (events.parent.stat().st_uid!=os.getuid() or events.parent.stat().st_mode & 0o077)):
        raise ValueError('unsafe_checkpoint_directory')
    if pending.is_symlink() or events.is_symlink():
        raise ValueError('unsafe_checkpoint_file')
    if events.is_file():
        with events.open('rb') as f:
            f.seek(max(0,os.fstat(f.fileno()).st_size-65536))
            tail=f.read()
        if not tail.endswith(b'\n'):
            return dict(info,status='unavailable',reason='report_in_progress')
        row=json.loads(tail.splitlines()[-1])
        result=row['result']
        info['last_batch']=dict(turn=row['turn'],status=result.get('status'),
            reason=result.get('reason'),attempted=result.get('attempted'),
            receipts=[[r.get('do'),r.get('result')] for r in result.get('receipts',[])])
    info['pending']=pending.exists()
    return info


class InputGuard:
    """Never replay a pending gesture on a process restart."""
    def __init__(self,path,file_id,game,root=None):
        self.pending,self.events=checkpoint_paths(path,file_id,game,root)
        root=self.pending.parent
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        if root.is_symlink() or root.stat().st_uid!=os.getuid() or root.stat().st_mode & 0o077:
            raise ValueError('unsafe_checkpoint_directory')
        self.active=False
        if self.pending.exists():
            raise ValueError('previous_input_unconfirmed:no_replay')

    def before(self,step,s):
        with self.pending.open('x') as f:
            self.active=True
            json.dump(dict(turn=s.turn,options=s.options_id,action=step['do'],time=time.time()),f)

    def clear(self):
        if self.active:
            self.pending.unlink(missing_ok=True)
            self.active=False

    def report(self,result,turn,steps,elapsed):
        with self.events.open('a') as f:
            print(json.dumps(dict(time=time.time(),turn=turn,actions=steps,elapsed=round(elapsed,3),
                                  result=result),ensure_ascii=False),file=f)
