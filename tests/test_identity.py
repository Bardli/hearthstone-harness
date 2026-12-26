# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Replication of mixed-owner options and GameState-only cold boot; no display or game input."""
import tempfile, unittest, sys
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from powerlog import PowerLogState, PowerLogWatcher
from harness import HybridRunner


def line(payload, func='DebugPrintPower', channel='GameState'):
    return f'D 12:00:00.0000001 {channel}.{func}() - {payload}\r\n'

def opening(local=2, masked=True):
    names = {local: 'Client#1000', 3-local: ('UNKNOWN HUMAN PLAYER' if masked else 'Rival#2000')}
    return ''.join([line('CREATE_GAME'),line('GameEntity EntityID=1'),line('tag=TURN value=3'),
                    line('tag=STEP value=MAIN_ACTION'),
                    *[line(f'Player EntityID={i+1} PlayerID={i}') for i in [1,2]],
                    *[line(f'PlayerID={i}, PlayerName={names[i]}','DebugPrintGame') for i in [1,2]],
                    line(f'TAG_CHANGE Entity={local+1} tag=CURRENT_PLAYER value=1')])

def feed(s, data):
    for x in data.splitlines(): s.feed_line(x)
    return s

def op(idx,actor,err):
    return line(f'option {idx} type=POWER mainEntity=[entityName=Hero id={70+actor} zone=PLAY zonePos=0 cardId=HERO_0{actor} player={actor}] error={err} errorParam=', 'DebugPrintOptions')

def prompt(id, name, typ='MULLIGAN', task=' TaskList=8'):
    return line(f'id={id} Player={name}{task} ChoiceType={typ} CountMin=0 CountMax=1','DebugPrintEntityChoices')

def entitychoice(e,controller):
    return line(f'Entities[0]=[entityName=Card id={e} zone=HAND zonePos=1 cardId=C1 player={controller}]','DebugPrintEntityChoices')

def opts(local):
    return line('id=4','DebugPrintOptions')+op(1,local,'NONE')+op(2,3-local,'REQ_YOUR_TURN')

class Identity(unittest.TestCase):
    def test_owner_order_and_seat_are_not_identity(self):
        for pid in (1,2):
            for order in (False,True):
                s=feed(PowerLogState(),opening(pid))
                mixed=[op(1,pid,'NONE'),op(2,3-pid,'REQ_YOUR_TURN')]
                feed(s,line('id=4','DebugPrintOptions')+''.join(mixed[::-1] if order else mixed))
                self.assertEqual((s.phase,s.local_player_id),('own',pid))
                self.assertEqual([o.index for o in s.options],[1])
    def test_zone_and_options_are_not_identity(self):
        s=feed(PowerLogState(),opening(masked=False)+line('FULL_ENTITY - Creating ID=9 CardID=REVEALED')+line('tag=CONTROLLER value=1')+line('tag=ZONE value=HAND')+opts(2))
        self.assertIsNone(s.local_player_id)
        self.assertEqual(s.phase,'unknown')
        feed(s,line('selectedOption=2 selectedSubOption=-1','SendOption'))
        self.assertIsNone(s.local_player_id)
        feed(s,opts(2)+line('selectedOption=1 selectedSubOption=-1','SendOption'))
        self.assertEqual(s.local_player_id,2)
    def test_opponent_prompt_does_not_replace_own_or_leak_into_it(self):
        s=feed(PowerLogState(),opening()+prompt(1,'Client#1000')+entitychoice(61,2)+prompt(2,'UNKNOWN HUMAN PLAYER')+entitychoice(66,1))
        self.assertEqual((s.choices.id,s.choices.entities,s.phase),(1,[61],'mulligan'))
        feed(s,line('id=1 ChoiceType=MULLIGAN','SendChoices'))
        self.assertIsNone(s.choices)
    def test_no_borrowed_identity_on_revealed_opponent_choices(self):
        s=feed(PowerLogState(),opening()+line('TAG_CHANGE Entity=Rival#2000 tag=CURRENT_PLAYER value=0')+prompt(8,'Rival#2000','GENERAL')+entitychoice(61,1))
        self.assertIsNone(s.choices)
        self.assertEqual(s.local_player_id,2)
    def test_server_completion_is_not_local_evidence(self):
        s=feed(PowerLogState(),opening(masked=False)+prompt(7,'Rival#2000')+entitychoice(61,1))
        feed(s,line('id=7 Player=Rival#2000 EntitiesCount=1','DebugPrintEntitiesChosen'))
        self.assertEqual((s.local_player_id,s.choices),(None,None))
        feed(s,opening()+prompt(8,'Client#1000')+entitychoice(61,2))
        self.assertEqual(s.phase,'mulligan')
        feed(s,line('id=8 Player=Client#1000 EntitiesCount=0','DebugPrintEntitiesChosen'))
        self.assertEqual((s.local_player_id,s.choices),(2,None))
    def test_confirm_binding_or_conflict_and_reset(self):
        s=feed(PowerLogState(),opening(masked=False)+prompt(4,'Client#1000')+entitychoice(61,2))
        self.assertEqual((s.phase,s.choices),('unknown',None))
        feed(s,line('id=4 ChoiceType=MULLIGAN','SendChoices')+opts(2))
        self.assertEqual(s.local_player_id,2)
        feed(s,prompt(5,'Rival#2000')+line('id=5 ChoiceType=MULLIGAN','SendChoices'))
        self.assertTrue(s.identity_conflict)
        self.assertEqual(s.phase,'unknown')
        feed(s,opening(1)+opts(1))
        self.assertEqual((s.local_player_id,s.identity_conflict,s.game_seq),(1,False,2))
    def test_cold_boot_real_boundary_and_line_fragments(self):
        # Both games have fake markers after the real GameState CREATE_GAME.
        large=line('x'*135000,channel='PowerTaskList')
        data=(opening(1)+opts(1)+large+opening(2)+opts(2)+line('CREATE_GAME',channel='PowerTaskList')+line('META_DATA - CREATE_GAME')).encode()
        expected=feed(PowerLogState(),data.decode())
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'Power.log';p.write_bytes(data[:-2])
            w=PowerLogWatcher(p);w.poll()
            with p.open('ab') as f: f.write(data[-2:])
            w.poll()
            self.assertEqual((w.state.game_seq,w.state.turn,w.state.local_player_id,w.state.phase),(2,3,2,'own'))
            for key in ('game_seq','turn','local_player_id','phase','options_id','mana'):
                self.assertEqual(w.state.to_facts()[key],expected.to_facts()[key])
    def test_wrong_actor_and_unknown_identity_cannot_dispatch(self):
        s=feed(PowerLogState(),opening()+opts(2));sent=[]
        watcher=SimpleNamespace(state=s,path=Path('test'),poll=lambda:None)
        desk=SimpleNamespace(screen=SimpleNamespace(focused=lambda:True),send_v2=lambda *args:sent.append(args))
        runner=HybridRunner(desk,watcher,dry=False)
        res=runner.start({'steps':[{'do':'attack_entity','from_id':71,'to_id':72}]})
        self.assertEqual((res['status'],res['reason'],sent),('halt','not_a_local_actor',[]))
        feed(s,line('CREATE_GAME'))
        with self.assertRaisesRegex(ValueError,'local_identity_unconfirmed'):
            runner.start({'steps':[{'do':'end'}]})
        self.assertEqual(sent,[])
    def test_unknown_mulligan_never_issues_a_click(self):
        s=feed(PowerLogState(),opening(masked=False)+line('TAG_CHANGE Entity=GameEntity tag=STEP value=BEGIN_MULLIGAN')+prompt(1,'Rival#2000')+entitychoice(80,1))
        self.assertIsNone(s.choices)
        self.assertEqual(s.phase,'unknown')

if __name__=='__main__': unittest.main(verbosity=2)
