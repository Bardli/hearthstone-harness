# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Offline, no window: row identity, both owners, animations, and dispatch."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_identity import feed, line, opening
from powerlog import BOARD_SETTLE_S, Entity, PowerLogState
from harness import _board_wait


class Rows(unittest.TestCase):
    def setUp(self):
        self.t = 20.
        timer = patch('time.monotonic', side_effect=lambda: self.t)
        timer.start()
        self.addCleanup(timer.stop)
        self.s = feed(PowerLogState(), opening(local=2))
        for eid, pid, kind, pos in [(10, 2, 'MINION', 1), (12, 2, 'LOCATION', 2),
                                    (20, 1, 'MINION', 1), (21, 1, 'HERO', 0),
                                    (11, 2, 'HERO', 0), (30, 2, 'SPELL', 1),
                                    (31, 2, 'MINION', 2)]:
            self.s.entities[eid] = Entity(eid, 'offline', tags=dict(
                CONTROLLER=pid, CARDTYPE=kind, ZONE_POSITION=pos,
                ZONE='HAND' if eid >= 30 else 'PLAY'))
        self.begin(100)
        self.spawn(10, 2, 1)
        self.spawn(12, 2, 2)
        self.spawn(20, 1, 1)
        self.end(100)
        self.t += 1
        self.assertIsNone(self.wait())

    def wait(self, action='attack_entity', src=10, target=20):
        return _board_wait(self.s, dict(do=action, from_id=src, to_id=target))

    def emit(self, msg):
        self.s.feed_line(line(msg, channel='PowerTaskList'))

    def begin(self, task):
        self.s.feed_line(line(f'ID={task} ParentID=0 PreviousID=1 TaskCount=3',
                              'DebugDump','PowerTaskList'))

    def end(self, task):
        self.s.feed_line(line(f'm_currentTaskList={task}', 'EndCurrentTaskList','PowerProcessor'))

    def spawn(self, eid, pid, pos):
        self.emit(f'FULL_ENTITY - Updating [entityName=Token id={eid} zone=PLAY '
                  f'zonePos={pos} cardId=X player={pid}] CardID=X')

    def test_enemy_target_gates_only_dependent_steps(self):
        self.begin(101)
        self.spawn(20, 1, 1)
        for action, src in [('attack_entity',10), ('attack_entity',11), ('activate_location',12),
                            ('hero_power',None), ('play_card',30), ('play_card',31)]:
            self.assertEqual(self.wait(action, src), 'board_position_task')
            self.assertIsNone(self.wait(action, src, 21))
        self.end(101)
        self.assertEqual(self.wait(), 'board_settling')
        self.t += BOARD_SETTLE_S
        self.assertIsNone(self.wait())

    def test_ally_shift_blocks_deployment_not_untargeted_spell(self):
        self.begin(101)
        self.spawn(10, 2, 1)
        self.assertEqual(self.wait('play_card',31,None), 'board_position_task')
        self.assertEqual(self.wait('activate_location',12,None), 'board_position_task')
        self.assertEqual(self.wait('play_card',30,10), 'board_position_task')
        self.assertIsNone(self.wait('play_card',30,None))
        for action in ('end','choose','mulligan'):
            self.assertIsNone(self.wait(action))

    def test_departure_recenters_row_even_when_own_slot_did_not_change(self):
        self.s.entities[12].tags['ZONE'] = 'GRAVEYARD'
        self.assertEqual(self.wait(), 'await_board_position')
        self.begin(101)
        self.emit('TAG_CHANGE Entity=12 tag=ZONE value=GRAVEYARD')
        self.assertEqual(self.wait(), 'board_position_task')
        self.end(101)
        self.assertEqual(self.wait(), 'board_settling')
        self.t += 1
        self.assertIsNone(self.wait())

    def test_replacement_in_same_slot_needs_new_identity(self):
        old = self.s.entities[20]
        self.s.entities[22] = Entity(22,'offline',tags=old.tags.copy())
        old.tags['ZONE'] = 'HAND'
        self.assertEqual(self.wait(target=22), 'await_board_position')
        self.begin(101)
        self.emit('HIDE_ENTITY - Entity=20 tag=ZONE value=HAND')
        self.spawn(22, 1, 1)
        self.end(101)
        self.t += 1
        self.assertIsNone(self.wait(target=22))

    def test_show_entity_uses_new_zone_not_hand_from_ref(self):
        self.begin(101)
        ref = '[entityName=UNKNOWN ENTITY [cardType=INVALID] id=22 zone=HAND zonePos=3 cardId= player=1]'
        self.emit(f'SHOW_ENTITY - Updating Entity={ref} CardID=X')
        self.emit('tag=CONTROLLER value=1')
        self.emit('tag=ZONE value=PLAY')
        self.emit('tag=ZONE_POSITION value=0')
        self.emit(f'TAG_CHANGE Entity={ref} tag=ZONE_POSITION value=2')
        self.end(101)
        self.t += 1
        self.assertNotIn(22, self.s.entities)  # no mutation of GameState
        self.assertEqual(self.wait(), 'await_board_position')
        self.s.entities[22] = Entity(22, 'X', tags=dict(CONTROLLER=1, CARDTYPE='MINION',
                                                        ZONE='PLAY', ZONE_POSITION=2))
        self.assertIsNone(self.wait())

    def test_unrelated_hand_slot_is_not_a_board_slot(self):
        self.begin(101)
        self.emit('TAG_CHANGE Entity=[id=31 zone=HAND zonePos=1 player=2] tag=ZONE_POSITION value=2')
        self.assertIsNone(self.wait())
        self.assertIsNone(self.s.attack_layout(31))

    def test_older_task_must_end_too(self):
        self.begin(101)
        self.spawn(10,2,1)
        self.begin(102)
        self.spawn(12,2,2)
        self.end(102)
        self.t += 1
        self.assertEqual(self.wait(), 'board_position_task')
        self.end(101)
        self.assertEqual(self.wait(), 'board_settling')
        self.t += 1
        self.assertIsNone(self.wait())

    def test_control_transfer_guards_both_rows(self):
        self.s.entities[12].tags['CONTROLLER'] = 1
        self.begin(101)
        self.emit('TAG_CHANGE Entity=12 tag=CONTROLLER value=1')
        self.assertEqual(self.wait(src=11), 'board_position_task')
        self.assertEqual(self.wait(target=21), 'board_position_task')
        self.end(101)
        self.t += 1
        self.assertIsNone(self.wait())

    def test_all_row_sizes_and_single_departures(self):
        # Every position on both sides. Entity ids and card names carry no rule.
        for pid in (1,2):
            for size in range(1,8):
                for departing in range(1,size+1):
                    with self.subTest(owner=pid, size=size, removed=departing):
                        self.s=feed(PowerLogState(),opening(local=2))
                        self.begin(1)
                        for i in range(1,size+1):
                            self.s.entities[50+i]=Entity(50+i, f'unknown{i}', tags=dict(
                                CONTROLLER=pid,CARDTYPE='MINION',ZONE='PLAY',ZONE_POSITION=i))
                            self.spawn(50+i,pid,i)
                        self.end(1)
                        self.t+=1
                        self.assertIsNone(self.s._row_wait(pid))
                        self.s.entities[50+departing].tags['ZONE']='GRAVEYARD'
                        for i in range(departing+1,size+1):
                            self.s.entities[50+i].tags['ZONE_POSITION']=i-1
                        self.assertEqual(self.s._row_wait(pid),'await_board_position')
                        self.begin(2)
                        self.emit(f'TAG_CHANGE Entity={50+departing} tag=ZONE_POSITION value=0')
                        for i in range(departing+1,size+1):
                            self.emit(f'TAG_CHANGE Entity={50+i} tag=ZONE_POSITION value={i-1}')
                        self.assertEqual(self.s._row_wait(pid),'board_position_task')
                        self.end(2)
                        self.assertEqual(self.s._row_wait(pid),'board_settling')
                        self.t+=1
                        self.assertIsNone(self.s._row_wait(pid))

    def test_unknown_task_never_released_by_unrelated_end(self):
        self.spawn(10,2,1)
        self.end(101)
        self.t += 60
        self.assertIsNotNone(self.wait())
        self.s.reset()
        self.assertIsNone(self.s.attack_layout(10))


if __name__ == '__main__':
    unittest.main(verbosity=2)
