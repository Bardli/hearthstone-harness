# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

import unittest
from unittest.mock import patch
import mac_harness as m
import hand_probe as hp


class Anchor(unittest.TestCase):
    def setUp(self):
        self.s = m.powerlog.PowerLogState()
        self.card = m.powerlog.Entity(22,'card',tags=dict(ZONE='HAND',ZONE_POSITION=1,COST=1))
        self.s.hand = lambda:[self.card]

    def log(self, *lines):
        for line in lines:
            self.s.feed_line('D 01:02:03.0000000 '+line)

    def test_task(self):
        self.log('PowerTaskList.DebugDump() - ID=780',
                 'PowerTaskList.DebugPrintPower() - SHOW_ENTITY - Updating Entity=[id=22 zone=DECK] CardID=card',
                 'PowerTaskList.DebugPrintPower() - tag=ZONE value=HAND',
                 'PowerTaskList.DebugPrintPower() - TAG_CHANGE Entity=22 tag=ZONE_POSITION value=1',
                 'PowerProcessor.EndCurrentTaskList() - m_currentTaskList=779')
        self.assertFalse(self.s.hand_anchor(22)['ready'])
        self.log('PowerProcessor.EndCurrentTaskList() - m_currentTaskList=780')
        self.assertTrue(self.s.hand_anchor(22)['ready'])
        self.assertFalse(self.s.hand_anchor(23)['ready'])
        self.log('PowerTaskList.DebugDump() - ID=781',
                 'PowerTaskList.DebugPrintPower() - TAG_CHANGE Entity=22 tag=ZONE_POSITION value=0',
                 'PowerProcessor.EndCurrentTaskList() - m_currentTaskList=781')
        self.assertFalse(self.s.hand_anchor(22)['ready'])

    def test_opening_draw_and_conditional_hand(self):
        from test_native import MacInput
        case = MacInput()
        case.setUp()
        self.addCleanup(case.doCleanups)
        s = case.w.state
        s.game.tags['TURN'] = 1
        pid = s.local_player_id
        s._draw_server[pid]=(1,1)
        self.assertNotIn('ticket', m.snapshot(case.w))
        s._draw_done[pid]=(1,1)
        s._draw_settle[pid]=case.t+3
        self.card.tags.update(CONTROLLER=pid, CARDTYPE='MINION')
        self.card.id = 199
        s.entities[199] = self.card
        s._set_tag(199,'POWERED_UP','1')
        on=m.snapshot(case.w)
        self.assertEqual(on['draw_wait'],'hand_settling')
        self.assertIn('POWERED_UP', on['hand'][0]['flags'])
        s._set_tag(199,'POWERED_UP','0')
        off=m.snapshot(case.w)
        self.assertFalse(off['hand'][0]['powered_up'])
        self.assertNotEqual(on['ticket'],off['ticket'])

    def test_discount(self):
        before = hp.signature(self.s)
        self.card.tags['COST'] = 0
        self.assertNotEqual(before, hp.signature(self.s))

    def test_region_size_not_window_size(self):
        with patch.object(m.opening_check.C, 'CDLL') as library:
            cg = library.return_value
            window = '100:200:0:33:1512:886'
            for scale in (1, 2):
                cg.CGImageGetWidth.return_value = hp.W*scale
                cg.CGImageGetHeight.return_value = hp.H*scale
                self.assertEqual(len(hp.frame(window)), hp.W*hp.H*4)
                rect = cg.CGWindowListCreateImage.call_args.args[0]
                self.assertEqual((rect.x,rect.y,rect.w,rect.h), (380,753,680,165))
            cg.CGImageGetWidth.return_value = 1512
            cg.CGImageGetHeight.return_value = 886
            self.assertRaisesRegex(RuntimeError, 'unexpected_image_size',hp.frame,window)
            self.assertEqual(len(m.opening_check.frame(window)),756*443*4)

    def test_ribbon(self):
        buf = bytearray(4*hp.W*hp.H)
        self.assertEqual(hp.hover_centers(buf),[])
        for y in range(132,154):
            for x in range(257,388):
                k = 4*(y*hp.W+x)
                buf[k:k+4] = bytes((97,118,182,255))
        centers = hp.hover_centers(buf)
        self.assertEqual(hp.match(centers,5,range(10)),'matched')
        self.assertEqual(hp.match(centers,4,range(10)),'offset')
        self.assertEqual(hp.match(centers+[405],5,range(10)),'ambiguous')
        self.assertRaises(ValueError,hp.hover_centers,b'')

    def test_only_resample_missing_ribbon(self):
        for initial, allowed, expected, n in [([],True,'matched',2),([],False,'no_ribbon',1),
                                               ([245],True,'offset',1),([332,455],True,'ambiguous',1)]:
            row=dict(slot=2,layout_p90=0,pre_centers=[])
            with patch.object(hp,'frame') as read,patch.object(hp,'hover_centers',side_effect=[initial,[332]]):
                hp.measure_hover('fixture',row,[245,332,455],lambda:allowed)
                self.assertEqual(row['hover'],expected)
                self.assertEqual(read.call_count,n)

    def test_takeover(self):
        with patch('time.monotonic',side_effect=[10,11,12,13]):
            mouse = hp.MouseGuard(lambda src,event:100)
            self.assertTrue(mouse.clear())
            mouse.age = lambda src,event:1 if event==5 else 100
            self.assertFalse(mouse.clear())
            mouse.age = lambda src,event:100
            self.assertFalse(mouse.clear())

    def test_hover_handshake(self):
        from test_native import MacInput
        case = MacInput()
        case.setUp()
        self.addCleanup(case.doCleanups)
        desk, state = case.d, case.w.state
        desk.hand_shadow = True
        desk.hand_attempts = []
        desk.mouse_guard = hp.MouseGuard(lambda src,event:1000)
        desk.turn = state.turn
        desk.expect_guard = None
        desk.input_watcher = case.w
        desk.attempted = False
        self.card.tags.update(CONTROLLER=state.local_player_id, CARDTYPE='MINION')
        state.entities[199] = self.card
        self.card.id = 199
        step = dict(do='play_card',from_id=199)
        with patch.object(m.decisions,'check'), patch.object(hp,'frame',return_value=bytes(hp.W*hp.H*4)), \
                patch.object(m.subprocess,'Popen') as popen, patch.object(m.select,'select',return_value=([1],[],[])):
            proc = popen.return_value.__enter__.return_value
            proc.stdout.readline.return_value = b'hover\n'
            proc.communicate.return_value = (b'1.2 1.3\n',None)
            proc.returncode = 0
            desk.send_v2(step,state)
            proc.communicate.assert_called_once_with(b'Y')
            self.assertEqual(desk.hand_attempts[-1]['hover'],'no_ribbon')
            self.assertAlmostEqual(desk.hand_attempts[-1]['down_at'],1.2)
            proc.communicate.reset_mock()
            state.game_type = desk.game_type = 'GT_RANKED'
            desk.required_format = 'FT_STANDARD'
            state.format_type = 'FT_WILD'
            self.assertRaises(m.harness.StaleBeforePress,desk.send_v2,step,state)
            proc.communicate.assert_not_called()
            state.format_type = 'FT_STANDARD'
            desk.send_v2(step,state)
            proc.communicate.assert_called_once_with(b'Y')
            proc.communicate.reset_mock()
            with patch.object(hp,'measure_hover',side_effect=lambda *a:self.card.tags.update(COST=0)):
                self.assertRaises(m.harness.StaleBeforePress,desk.send_v2,step,state)
            proc.communicate.assert_not_called()

    def test_wrong_mode(self):
        self.assertRaisesRegex(ValueError,'invalid_hand_shadow_mode',m.serve,'wild',True)


if __name__=='__main__':
    unittest.main()
