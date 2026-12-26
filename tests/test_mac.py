# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import mac_harness as m


class Cases(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"Power.log"
        self.path.write_bytes(m.SAMPLE.read_bytes())
        self.t=100.
        timer=patch("time.monotonic",side_effect=lambda:self.t)
        timer.start()
        self.addCleanup(timer.stop)
        self.w=m.powerlog.PowerLogWatcher(self.path)
        self.w.poll()
        self.plan=m.json.loads((m.ROOT/"sample"/"plan.json").read_text())
        self.d=m.MemoryDesk()
        self.r=m.harness.HybridRunner(self.d,self.w,dry=False)
        self.t+=.05

    def first(self):
        m.append(self.path,m.PRESENT)
        self.w.poll()
        self.t+=1.
        self.r.start(self.plan)
        self.assertEqual(len(self.d.trace),1)

    def test_timeout_and_no_repeat(self):
        self.first()
        self.t+=4
        self.r.tick()
        self.assertEqual(self.r.note["reason"],"no_log_confirmation")
        with self.assertRaisesRegex(ValueError,"previous_input_unconfirmed"):
            self.r.start(self.plan)
        self.assertEqual(len(self.d.trace),1)

    def test_delayed_attack_requires_new_options_and_discards_tail(self):
        self.first()
        m.append(self.path,m.receipt(1,80,None,[]))
        self.t+=4
        self.r.tick()
        self.r.tick()
        self.assertTrue(self.r.uncertain_match)
        m.append(self.path,m.receipt(1,80,11,[22,23])[1:])
        self.r.tick()
        self.assertIsNone(self.r.uncertain_match)
        self.assertEqual(self.r.note['status'],'replan_needed')
        self.assertEqual(self.r.receipts[-1]['result'],'confirmed_late')
        self.assertEqual(len(self.d.trace),1)

    def test_unverified_opening_needs_closed_exact_proof(self):
        s=self.w.state
        self.r.job=dict(match=(self.path,s.game_seq,s.local_player_id),
                        dispatching=True,send_at=self.t,i=0,mulligan_incarnation=s.incarnation,
                        mulligan_verify=([60,58,76],{60}),pre_choice_serial=0,
                        expect_choice=(s.game_seq,2))
        self.r.halt('opening_unverified')
        s.mulligan_proof=m.powerlog.MulliganProof((s.game_seq,2),1,s.local_player_id,{58,76},{60})
        self.r.tick()
        self.assertTrue(self.r.uncertain_match)
        s.mulligan_proof.closed=True
        self.r.tick()
        self.assertIsNone(self.r.uncertain_match)
        self.assertEqual(self.r.note['reason'],'opening_confirmed_late')
        self.assertEqual(len(self.d.trace),0)

    def test_wrong_target_receipt(self):
        self.first()
        m.append(self.path,m.receipt(1,66,11,[22,23]))
        self.r.tick()
        self.t+=4
        self.r.tick()
        self.assertEqual(self.r.note["reason"],"no_log_confirmation")
        self.r.tick()
        self.assertTrue(self.r.uncertain_match)
        self.assertEqual(len(self.d.trace),1)

    def test_before_focus_loss(self):
        self.d.active=False
        self.r.start(self.plan)
        self.assertEqual(self.r.note["reason"],"focus_lost")
        self.assertFalse(self.d.trace)

    def test_mid_focus_loss(self):
        self.first()
        self.d.active=False
        self.r.tick()
        self.assertEqual(self.r.note["reason"],"focus_lost")
        self.assertEqual(len(self.d.trace),1)

    def test_partial(self):
        with self.path.open('ab') as f:
            f.write(b'D 18:02:00.0000000 GameState.DebugPrintOptions() - id=')
        self.w.poll()
        self.t+=1
        self.assertNotIn("ticket",m.snapshot(self.w))

    def review_after_attack(self, remaining, extra=()):
        self.plan['steps'][1:] = [dict(do="end")]
        self.plan['review'] = m.batch_review(self.w.state)
        self.first()
        m.append(self.path, list(extra)+m.receipt(1,80,11,remaining))
        self.t+=1.
        self.r.tick()
        self.t+=1.
        self.r.tick()
        self.assertEqual(self.r.note['status'],'replan_needed')
        self.assertEqual(self.r.note['confirmed'],1)
        self.assertFalse(self.r.uncertain_match)
        self.assertEqual(len(self.d.trace),1)
        self.assertIsNone(self.r.job)

    def test_review_unspent_weapon_or_minion(self):
        self.review_after_attack([64,22])
        self.assertEqual(self.r.note['attacks'],[dict(actor=i,targets=[66]) for i in (64,22)])

    def test_review_new_enemy(self):
        self.review_after_attack([],[
            'GameState.DebugPrintPower() - FULL_ENTITY - Creating ID=186 CardID=BE_256',
            *['GameState.DebugPrintPower() -     tag='+tag for tag in
              ('CONTROLLER value=2','CARDTYPE value=MINION','ZONE value=PLAY','ZONE_POSITION value=1')]])
        self.assertEqual(self.r.note['entities'],[186])

    def test_review_transform_before_next_action(self):
        s=self.w.state
        review=m.batch_review(s)
        s.entities[21].card_id='CS2_tk1'
        self.assertEqual(review(s, dict(do='hero_power'))['entities'],[21])

    def test_no_forced_attack_or_unnecessary_stop(self):
        s=self.w.state
        review=m.batch_review(s)
        self.assertIsNone(review(s,dict(do='play_card')))
        s.options=[]
        self.assertIsNone(review(s,dict(do='end')))

    def test_truncate(self):
        self.path.write_bytes(b"")
        self.w.poll()
        self.assertNotIn("ticket",m.snapshot(self.w))

    def test_newer_without_log(self):
        a=Path(self.tmp.name)/"Hearthstone_2026_01_01_01_00_00"
        b=Path(self.tmp.name)/"Hearthstone_2026_01_01_02_00_00"
        a.mkdir()
        (a/"Power.log").write_bytes(m.SAMPLE.read_bytes())
        b.mkdir()
        self.assertEqual(m.current(a.parent),b/"Power.log")

    def test_stale_after_new_options(self):
        self.first()
        m.append(self.path,[m.OPT+"id=11"])
        self.r.tick()
        self.assertEqual(len(self.d.trace),1)
        self.assertEqual(self.r.note["status"],"checking")

    def test_missing_board(self):
        self.r.start(self.plan)
        self.assertEqual(self.r.note["reason"],"await_board_position")
        self.t+=20
        self.r.tick()
        self.assertEqual(self.r.note["reason"],"board_layout_unconfirmed:no_input")
        self.assertEqual(len(self.d.trace),0)

if __name__=="__main__":
    unittest.main(verbosity=2)
