# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from types import SimpleNamespace as NS
from harness import HybridRunner, LayoutNotReady
from powerlog import PowerLogState, MulliganProof
class Desk:
    def __init__(self): self.screen=NS(focused=lambda:True);self.calls=0;self.presses=0;self.moving=False
    def send_v2(self,step,st):
        self.calls+=1
        if self.moving:raise LayoutNotReady('moving')
        self.presses+=1;return {'mulligan':True}
def make():
    st=NS(game_seq=1,options_id=5,local_player_id=1,game_entity_id=9,log_truncated=False,phase='mulligan',identity_conflict=False,visual_synced=False,incarnation="fixture",entities={i:NS(card_id=str(i)) for i in (41,42,43)},choices=NS(id=17,entities=[41,42,43]),last_choice_submission=(1,17),choice_submit_serial=1,version=1)
    desk=Desk();r=HybridRunner(desk,NS(state=st,poll=lambda:None,path='log'),dry=False)
    return st,desk,r
plan={'steps':[{'do':'mulligan','toggle_slots':[1],'total':3}]}
st,d,r=make();d.moving=True;r.start(plan);assert r.note['status']=='waiting_layout' and d.presses==0
d.moving=False;r.tick();assert d.presses==1
st.options_id+=1;st.phase='own';r.tick();assert not r.receipts
st.last_choice_submission=(1,22);st.choice_submit_serial+=1;r.tick();assert not r.receipts
st.last_choice_submission=(1,17);st.choice_submit_serial+=1;st.mulligan_proof=MulliganProof((1,17),st.choice_submit_serial,1,{42,43},{41},True);r.tick();assert len(r.receipts)==1 and d.presses==1
st,d,r=make();r.start(plan);r.job['due']=0;r.tick();assert r.note['reason']=='no_log_confirmation'
try:r.start(plan)
except ValueError as ex:assert 'no_replay' in str(ex)
else:raise AssertionError('unexpected retry')
assert d.presses==1
p=PowerLogState();p.feed_line('D 12:00:00.0000010 GameState.DebugPrintEntitiesChosen() - id=17')
assert p.last_choice_submission is None
p.feed_line('D 12:00:00.0000020 GameState.SendChoices() - id=17 ChoiceType=MULLIGAN')
assert p.last_choice_submission==(p.game_seq,17) and p.choice_submit_serial==1
print('PASS: resize-before-press resumes; wrong/stale receipt ignored; matching new SendChoices accepted; uncertain input not replayed')
