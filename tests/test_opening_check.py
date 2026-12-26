# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

import unittest
from unittest.mock import patch
import opening_check as oc
from types import SimpleNamespace as NS

def paint(mode):
    rows=[]
    for y in range(180):
        row=bytearray()
        for x in range(100):
            u,v=x-49,y-83
            ink=mode=='x' and abs(abs(u)-abs(v))<6 and abs(u)<33
            ink|=mode=='banner' and abs(v)<13
            ink|=mode=='slash' and abs(u+v)<8 and abs(v)<37
            row.extend([216,31,21,255] if ink else [90+y%48,91,68,255])
        rows.append(bytes(row))
    return rows

class TestOpening(unittest.TestCase):
    def play(self,total,wanted,frames):
        self.batches=[]
        self.attempt={}
        cards={v:paint(v) for v in ('','x','banner','slash')}
        seq=iter(frames)
        def read():
            state=next(seq)
            return [cards[state.get(k,'')] for k in range(1,total+1)]
        with patch('opening_check.time.sleep'):
            oc.verify(total,wanted,read,self.batches.append,lambda:None,self.attempt)
    def test_miss_first(self):
        self.play(3,[1,3],[{},{3:'x'},{3:'x'},{1:'x',3:'x'},{1:'x',3:'x'}])
        self.assertEqual(self.batches,[[1,3],[1],['confirm']])
    def test_unexpected(self):
        with self.assertRaisesRegex(RuntimeError,'unexpected'):
            self.play(4,[1],[{},{2:'x'},{2:'x'}])
        self.assertEqual(self.batches,[[1]])
    def test_uncertain(self):
        for v in ('banner','slash'):
            with self.assertRaisesRegex(RuntimeError,'unverified'):
                self.play(3,[2],[{}]+[{2:v}]*3)
            self.assertEqual(self.batches,[[2]])
    def test_still_missing(self):
        with self.assertRaisesRegex(RuntimeError,'missing_selection'):
            self.play(3,[1],[{}]*5)
        self.assertEqual(self.batches,[[1],[1]])
    def test_no_change(self):
        self.play(4,[],[{}]*3)
        self.assertEqual(self.batches,[['confirm']])
    def test_armed(self):
        a={};calls=[]
        def invoke(batch):
            calls.append(batch)
            return NS(stdout=b'1.0 1.2\n',returncode=0)
        with patch('opening_check.frame'),patch('opening_check.sample',side_effect=[[paint('')]*3]+[[paint(''),paint('x'),paint('')]]*2),patch('opening_check.time.sleep'):
            oc.run_checked('fixture',dict(total=3,toggle_slots=[2]),['756,420','759,705'],a,lambda:None,invoke)
        self.assertEqual(calls,[['756,420'],['759,705']])
        self.assertTrue(a['visual_match'])
    def test_baseline(self):
        with self.assertRaisesRegex(RuntimeError,'not_clear'):
            self.play(3,[1],[{1:'x'}])
        self.assertFalse(self.batches)

if __name__=='__main__':unittest.main(verbosity=2)
