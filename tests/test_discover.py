# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Synthetic lists with arbitrary source IDs. No screen or native process."""
import unittest
from unittest.mock import patch
from types import SimpleNamespace as NS
import mac_harness as m


class Discover(unittest.TestCase):
    def setUp(self):
        self.s=s=m.powerlog.PowerLogState()
        self.w=NS(state=s,path='fixture',log_error=None)
        s.local_player_id=2
        s.game_entity_id=1
        s.name_to_pid['Local']=2
        s._handle_choices('id=4 Player=Local TaskList= ChoiceType=GENERAL CountMin=1 CountMax=1')
        s._choice_source[4]='unknown_source'
        s.logic_at=10
        self.time=patch('time.monotonic',return_value=12)
        self.time.start()
        self.addCleanup(self.time.stop)

    def add(self,idx):
        s=self.s
        eid=100+idx
        s.entities[eid]=m.powerlog.Entity(eid,card_id='fixture'+str(eid))
        s._handle_choices('Entities[%d]=%d'%(idx,eid))

    def test_sizes_and_stale_slots(self):
        for idx in range(4):
            self.add(idx)
            self.assertFalse(m.decisions.ready(self.w))
            self.s.choice_begun[4]=11
            self.assertTrue(m.decisions.ready(self.w))
            for j in range(idx+1):
                step=dict(do='choose',slot=j+1,total=idx+1,entity_id=100+j)
                m.decisions.check(self.w,m.decisions.key(self.w),step)
                self.assertEqual(m.gestures(step,self.s),[m.mac_point(m.geometry.choice_slot(j+1,idx+1))])
                with self.assertRaises(ValueError):
                    m.decisions.check(self.w,m.decisions.key(self.w),dict(step,entity_id=888))
            self.s.choice_begun.clear()
        self.add(4)
        self.s.choice_begun[4]=11
        self.assertFalse(m.decisions.ready(self.w))

    def test_missing_entry_or_partial(self):
        self.add(0)
        self.s.choice_begun[4]=11
        self.w._partial=b'Entities'
        self.assertFalse(m.decisions.ready(self.w))
        self.w._partial=b''
        self.add(2)
        self.assertFalse(m.decisions.ready(self.w))

    def test_rewind_reuses_prompt_id(self):
        self.s.choice_begun[4]=11
        self.s._handle_choices('id=4 Player=Local ChoiceType=GENERAL CountMin=1 CountMax=1')
        self.assertNotIn(4,self.s.choice_begun)
        self.add(0)
        self.assertFalse(m.decisions.ready(self.w))

if __name__=='__main__':unittest.main(verbosity=2)
