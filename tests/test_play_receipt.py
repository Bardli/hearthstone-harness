# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""A delivered drag must not masquerade as a game submission."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from harness import HybridRunner
from powerlog import PowerLogState

def make():
    opt=NS(index=2,opt_type='POWER')
    st=NS(game_seq=2,options_id=3,local_player_id=1,game_entity_id=1,log_truncated=False,
          phase='own',identity_conflict=False,visual_synced=False,version=33,
          entities={8:NS(controller=1)},option_for_entity=lambda i:opt,
          can_entity_act=lambda i:True,submit_serial=1,last_submission=(2,1,0,0))
    sent=[]
    desk=NS(screen=NS(focused=lambda:True),send_v2=lambda cmd,state:sent.append(cmd))
    runner=HybridRunner(desk,NS(state=st,poll=lambda:None,path='Power.log'),False)
    plan={'steps':[{'do':'play_card','from_id':8,'to_id':None}]}
    return st,sent,runner,plan

with patch('harness.time.monotonic') as now:
    now.return_value=10
    st,sent,r,p=make()
    r.start(p)
    now.return_value=14
    r.tick()
    assert r.job and len(sent)==1 and r.note['status']=='checking'
    st.options_id=4
    st.last_submission=(2,3,1,0);st.submit_serial+=1
    r.tick();assert not r.receipts
    st.last_submission=(2,3,2,9);st.submit_serial+=1
    r.tick();assert not r.receipts
    st.last_submission=(2,3,2,0);st.submit_serial+=1
    r.tick();assert r.note['status']=='done' and len(sent)==1

    for switched in (False,True):
        now.return_value=10
        st,sent,r,p=make();r.start(p);now.return_value=23;r.tick()
        assert r.note['reason']=='late_receipt_wait_no_input' and len(sent)==1
        now.return_value=53;r.tick()
        assert r.note['reason']=='no_log_confirmation'
        try:r.start(p)
        except ValueError as e:assert 'no_replay' in str(e)
        else:raise AssertionError('unexpected second drag')
        st.last_submission=(2,3,2,0);st.submit_serial+=1
        if switched:st.game_seq+=1
        r.tick();assert len(sent)==1
        if not switched:
            assert r.note['status']=='done' and r.receipts[-1]['result']=='confirmed_late'
        else:assert not r.receipts
p=PowerLogState()
p.feed_line('D 12:00:00.0000001 GameState.SendOption() - selectedOption=2 selectedSubOption=-1 selectedTarget=0 selectedPosition=1')
assert p.submit_serial==1 and p.last_submission[-2:]==(2,0)
print('PASS: delayed, mismatched, missing, very late, and different-match receipts; exactly one drag')
