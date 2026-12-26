# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

from types import SimpleNamespace as NS
from unittest.mock import patch
from test_identity import opening, prompt, entitychoice, feed, line, PowerLogState, HybridRunner

s=feed(PowerLogState(),opening()+prompt(2,'Client#1000')+''.join(entitychoice(i,2) for i in (61,62,63)))
desk=NS(screen=NS(focused=lambda:True), calls=0)
def send(step, state):
    desk.calls+=1
    return {}
desk.send_v2=send
r=HybridRunner(desk, NS(state=s,path='test',poll=lambda:None),dry=False)
ptl=lambda payload:line(payload,channel='PowerTaskList')
feed(s,ptl('TAG_CHANGE Entity=GameEntity tag=STEP value=BEGIN_MULLIGAN'))
with patch('time.monotonic') as clock:
    clock.return_value=100.
    r.start({'steps':[{'do':'mulligan','total':3,'toggle_slots':[]}]})
    assert desk.calls==0, 'pressed on BEGIN_MULLIGAN before local INPUT'
    feed(s,line('TAG_CHANGE Entity=Client#1000 tag=MULLIGAN_STATE value=INPUT'))
    assert s.opening_wait=='await_local_mulligan_input'
    feed(s,ptl('TAG_CHANGE Entity=2 tag=MULLIGAN_STATE value=INPUT'))
    clock.return_value=102.;r.tick();assert desk.calls==0
    local=ptl('TAG_CHANGE Entity=Client#1000 tag=MULLIGAN_STATE value=INPUT')
    feed(s,local);r.tick();assert desk.calls==0
    clock.return_value=103.5;feed(s,local);r.tick();assert desk.calls==0
    clock.return_value=122.999;r.tick();assert desk.calls==0
    clock.return_value=123.0;r.tick();r.tick();assert desk.calls==1
    feed(s,line('id=2 ChoiceType=MULLIGAN','SendChoices'));r.tick()
    assert not r.receipts
    for ix,eid in enumerate((61,62,63)):feed(s,line(f'm_chosenEntities[{ix}]={eid}','SendChoices'))
    feed(s,line('TAG_CHANGE Entity=Client#1000 tag=MULLIGAN_STATE value=DONE'));r.tick()
    assert r.note['status']=='done' and desk.calls==1
    feed(s,opening()+prompt(2,'Client#1000')+''.join(entitychoice(i,2) for i in (61,62,63)))
    assert s.opening_wait=='await_local_mulligan_input'
print('PASS opening: wait for local display task + settle; one press, confirmed; resets for next match')

with patch('time.monotonic') as clock:
    clock.return_value=200.
    pid=s.local_player_id
    assert pid
    s._draw_tasks[55]={pid:(s.turn,1)}
    assert s.draw_wait=='draw_task_in_progress'
    s._observe_draw('PowerProcessor.EndCurrentTaskList() - m_currentTaskList=55')
    clock.return_value=202.999
    assert s.draw_wait=='hand_settling'
    clock.return_value=203.001
    assert s.draw_wait is None
print('PASS draw task + 3.0s guard')

# First-player starts can emit an empty TaskList field, including for the opponent.
for task in (' TaskList=', ' TaskList=8', ''):
    s=feed(PowerLogState(),opening()+prompt(1,'UNKNOWN HUMAN PLAYER',task=task))
    assert s.choices is None
    feed(s,prompt(2,'Client#1000',task=task)+entitychoice(62,2))
    assert s.choices and s.choices.id==2 and s.choices.entities==[62]
print('PASS missing, empty and numbered TaskList')
