# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Never launch native. Simulate the subprocess boundary and append synthetic receipts."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import mac_harness as m


class MacInput(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'Power.log'
        self.path.write_bytes(m.SAMPLE.read_bytes())
        m.append(self.path,m.PRESENT+['GameState.DebugPrintGame() - GameType=GT_VS_AI'])
        self.t=100.
        self.w=m.powerlog.PowerLogWatcher(self.path)
        self.calls=[]
        self.plan=m.json.loads((m.ROOT/'sample'/'plan.json').read_text())
        for p in [patch('time.monotonic',side_effect=lambda:self.t),
                  patch('time.sleep',side_effect=self.advance),
                  patch.object(m,'LOGS',self.path.parent),
                  patch.object(m,'probe',return_value=dict(window='fixture',launch=1,ready=1)),
                  patch.object(m.subprocess,'run',side_effect=self.record)]:
            p.start()
            self.addCleanup(p.stop)
        self.w.poll()
        self.t+=1
        self.plan['ticket']=m.snapshot(self.w)['ticket']
        self.d=m.MacDesk(self.path)
        self.d.bind_match(self.w)
        self.r=m.harness.HybridRunner(self.d,self.w,False)

    def test_review_returns_fresh_ticket_without_sending_end(self):
        self.plan['steps'][1:]=[dict(do='end')]
        result=m.dispatch(self.r,self.plan)
        self.assertEqual(result['status'],'replan_needed')
        self.assertEqual(result['reason'],'attacks_available')
        self.assertFalse(result['unconfirmed'])
        self.assertEqual(len(self.calls),1)
        self.t+=1
        with self.assertRaisesRegex(ValueError,'stale_or_missing_ticket'):
            m.dispatch(self.r,self.plan)
        ticket=m.observation(self.w,self.r,dict(op='log_state'))['ticket']
        def confirm_end(cmd,**kwargs):
            self.calls.append(cmd[3:])
            m.append(self.path,m.receipt(0,0,None,[]))
            return NS(returncode=0)
        with patch.object(m.subprocess,'run',side_effect=confirm_end):
            result=m.dispatch(self.r,dict(v=2,ticket=ticket,steps=[dict(do='end')]))
        self.assertEqual(result['status'],'done',result)
        self.assertEqual(len(self.calls),2)

    def test_rewind_transient_options(self):
        s = self.w.state
        eid = 111
        s.entities[eid] = m.powerlog.Entity(id=eid, tags={'ZONE':'HAND','ZONE_POSITION':'1','CONTROLLER':str(s.local_player_id),'CARDTYPE':'MINION'}, card_id='TEST')
        ref = f'[entityName=test id={eid} zone=PLAY zonePos=1 cardId=TEST player=1]'
        s._handle_power(f'TAG_CHANGE Entity={ref} tag=USED_REWIND value=1')
        self.assertNotIn('ticket', m.snapshot(self.w))
        s._handle_power(f'BLOCK_START BlockType=PLAY Entity={ref} EffectCardId=')
        self.assertIsNone(s.rewind_play)
        self.t += 1
        self.assertIn('ticket', m.snapshot(self.w))

    def test_hero_attack_waits_for_matching_task_end(self):
        s = self.w.state
        actor = s.ally_hero().id
        step = dict(do='attack_entity', from_id=actor, to_id=s.enemy_hero().id)
        update = f'TAG_CHANGE Entity={actor} tag=ATK value=5'
        s._handle_power(update)
        self.assertEqual(s.board_wait(step), 'await_hero_attack_task')
        self.assertIsNone(s.board_wait(dict(do='end')))
        s.feed_line('PowerTaskList.DebugDump() - ID=241')
        s.feed_line(f'PowerTaskList.DebugPrintPower() - TAG_CHANGE Entity={actor} tag=ATK value=3')
        s.feed_line('PowerProcessor.EndCurrentTaskList() - m_currentTaskList=241')
        self.assertEqual(s.board_wait(step), 'await_hero_attack_task')
        s.feed_line('PowerTaskList.DebugDump() - ID=246')
        s.feed_line('PowerTaskList.DebugPrintPower() - ' + update)
        s.feed_line('PowerProcessor.EndCurrentTaskList() - m_currentTaskList=245')
        self.assertEqual(s.board_wait(step), 'await_hero_attack_task')
        s.feed_line('PowerProcessor.EndCurrentTaskList() - m_currentTaskList=246')
        self.assertIsNone(s.board_wait(step))

    def test_damage_count_is_per_turn_and_unique(self):
        s = self.w.state
        for entity, value in [(21, 1), (21, 2), (64, 1), (80, 1)]:
            s._handle_power(f'TAG_CHANGE Entity={entity} tag=DAMAGE value={value}')
        s._handle_power('TAG_CHANGE Entity=21 tag=ZONE value=GRAVEYARD')
        s.tracker.played[1, 'OWN'] = 2
        s.tracker.played[2, 'SEEN'] = 1
        ctx = m.turn_context(s, {})
        self.assertEqual(ctx['friendly_damaged_ids'], [21, 64])
        self.assertEqual(ctx['friendly_damaged_count'], 2)
        self.assertEqual(ctx['enemy_plays_seen'], [('SEEN', 'SEEN', 1)])
        self.assertEqual(ctx['ally_free_slots'], 5)
        s._handle_power('TAG_CHANGE Entity=GameEntity tag=TURN value=2')
        self.assertEqual(m.turn_context(s, {})['friendly_damaged_count'], 0)

    def test_enemy_preview_never_arms(self):
        s = self.w.state
        s._handle_power('TAG_CHANGE Entity=2 tag=CURRENT_PLAYER value=0')
        s._handle_power('TAG_CHANGE Entity=3 tag=CURRENT_PLAYER value=1')
        s.entities[333] = m.powerlog.Entity(id=333, card_id='SECRET_HAND',
                                           tags={'CONTROLLER':2,'ZONE':'HAND'})
        request = dict(op='log_state', preview=True)
        self.assertNotIn('preview', m.snapshot(self.w))
        report = m.observation(self.w, self.r, request)
        self.assertNotIn('ticket', report)
        self.assertNotIn('SECRET_HAND', m.json.dumps(report))
        self.assertNotIn('legal_options', report['preview'])
        self.assertNotIn('ready', report['preview']['ally_board'][0])
        self.assertNotIn('preview', m.observation(self.w, self.r, dict(op='wait_state', preview=True)))
        with self.assertRaisesRegex(ValueError,'stale_or_missing_ticket'):
            m.dispatch(self.r, self.plan)
        self.assertFalse(self.calls)
        s.block_depth = 1
        self.assertNotIn('preview', m.observation(self.w, self.r, request))
        s.block_depth = 0
        self.w._partial = b'unknown'
        self.assertNotIn('preview', m.observation(self.w, self.r, request))

    def test_unknown_input_keeps_observations_but_withholds_ticket(self):
        self.r.uncertain_match = (self.path, self.w.state.game_seq, 1)
        for op in ('log_state','wait_state'):
            report = m.observation(self.w, self.r, dict(op=op))
            self.assertNotIn('ticket', report)
            self.assertEqual(report['status'], 'input_blocked')
            self.assertTrue(report['unconfirmed'])
            self.assertIn('ally_board', report)
        self.assertFalse(self.calls)

    def test_mac_fanned_hand(self):
        s=self.w.state
        for n in range(1,11):
            s.entities[100+n]=m.powerlog.Entity(id=100+n,card_id='FIXTURE',
                tags=dict(ZONE='HAND',ZONE_POSITION=n,CONTROLLER=s.local_player_id,CARDTYPE='MINION'))
            points=[]
            for pos in range(1,n+1):
                pts=m.gestures(dict(do='play_card',from_id=100+pos),s)
                x,y=pts[0][:2]
                old=m.mac_point(m.geometry.hand_slot(pos,n))
                self.assertEqual(y,old[1])
                if n<=7:self.assertEqual((x,y),old)
                points.append(x)
            self.assertEqual(points,sorted(set(points)))
            if n==8:self.assertEqual(points[5],779)
            if n==9:self.assertEqual(points[3],652)
            if n==10:self.assertEqual((points[0],points[3],points[-1]),(504,633,916))
        s.entities[104].tags['ZONE_POSITION']=5
        with self.assertRaisesRegex(ValueError,'ambiguous_hand_slots'):
            m.gestures(dict(do='play_card',from_id=104),s)

    def advance(self,seconds):
        self.t+=seconds
        if self.t>161:raise RuntimeError('timeout')

    def record(self,cmd,**kwargs):
        self.assertEqual(cmd[1:3],['--arm','fixture'])
        i=len(self.calls)
        self.calls.append(cmd[3:])
        m.append(self.path,m.receipt(*[(1,80,11,[22,23]),(1,66,12,[23]),(1,66,None,[])][i]))
        return NS(returncode=0)

    def ability_plan(self, disabled=False):
        rows = ['id=11','option 0 type=END_TURN mainEntity= error=NONE errorParam=',
                'option 1 type=POWER mainEntity=21 error=NONE errorParam=']
        for i in range(4):
            error = 'INVALID' if disabled and i == 3 else 'NONE'
            rows.append(f'subOption {i} entity={300+i} error={error} errorParam=')
            if i == 2:
                rows.append('target 0 entity=80 error=NONE errorParam=')
        m.append(self.path, [m.OPT+row for row in rows])
        self.w.poll()
        self.t+=1
        report=m.snapshot(self.w)
        self.assertEqual(report['abilities'][2]['targets'],[80])
        return dict(v=2,ticket=report['ticket'],
                    steps=[dict(do='use_ability',from_id=21,ability_id=302,to_id=80)])

    def ability_receipt(self,index,target):
        def record(cmd,**kwargs):
            self.calls.append(cmd[3:])
            m.append(self.path,[f'GameState.SendOption() - selectedOption=1 selectedSubOption={index} selectedTarget={target} selectedPosition=0'])
            return NS(returncode=0)
        return record

    def test_ability_targeted(self):
        plan=self.ability_plan()
        with patch.object(m.subprocess,'run',side_effect=self.ability_receipt(2,80)):
            result=m.dispatch(self.r,plan)
        self.assertEqual(result.get('confirmed'),1,result)
        self.assertEqual(len(self.calls[0]),3)

    def test_ability_untargeted(self):
        plan=self.ability_plan()
        plan['steps']=[dict(do='use_ability',from_id=21,ability_id=303)]
        with patch.object(m.subprocess,'run',side_effect=self.ability_receipt(3,0)):
            result=m.dispatch(self.r,plan)
        self.assertEqual(result.get('confirmed'),1,result)
        self.assertEqual(len(self.calls[0]),2)

    def test_ability_wrong_skill_not_confirmed(self):
        plan=self.ability_plan()
        with patch.object(m.subprocess,'run',side_effect=self.ability_receipt(0,80)):
            result=m.dispatch(self.r,plan)
        self.assertEqual(result.get('reason'),'no_log_confirmation',result)
        self.assertEqual(len(self.calls),1)
        self.r.tick()
        self.assertTrue(self.r.uncertain_match)

    def test_ability_invalid(self):
        plan=self.ability_plan()
        for changes in [dict(ability_id=999),dict(to_id=66),dict(ability_id=300),dict(from_id=80)]:
            with self.assertRaises(ValueError):
                m.dispatch(self.r,dict(plan,steps=[dict(plan['steps'][0],**changes)]))
        with self.assertRaises(ValueError):
            m.dispatch(self.r,dict(plan,steps=plan['steps']+[dict(do='end')]))
        self.assertFalse(self.calls)

    def test_ability_disabled_slot(self):
        with self.assertRaisesRegex(ValueError,'unsupported_ability_layout'):
            m.dispatch(self.r,self.ability_plan(disabled=True))
        self.assertFalse(self.calls)

    def test_checkpoint_is_read_only_and_match_scoped(self):
        root=self.path.parent/'recovery'
        w=self.w
        self.assertFalse(m.read_checkpoint(w,root)['pending'])
        self.assertFalse(root.exists())
        guard=m.InputGuard(w.path,w.file_id,w.state.game_seq,root)
        guard.before(dict(do='end'),w.state)
        guard.report(dict(status='halt',attempted=True,receipts=[]),w.state.turn,[dict(do='end')],1)
        info=m.read_checkpoint(w,root)
        self.assertTrue(info['pending'])
        self.assertNotIn('ticket',info)
        self.assertEqual(info['last_batch']['status'],'halt')
        self.assertTrue(guard.pending.exists())
        with patch.object(w.state,'game_seq',w.state.game_seq+1):
            self.assertNotIn('last_batch',m.read_checkpoint(w,root))
        self.assertFalse(self.calls)

    def test_checkpoint_rejects_partial_report(self):
        root=self.path.parent/'recovery'
        w=self.w
        guard=m.InputGuard(w.path,w.file_id,w.state.game_seq,root)
        guard.events.write_bytes(b'{')
        self.assertEqual(m.read_checkpoint(w,root)['reason'],'report_in_progress')
        self.assertFalse(self.calls)

    def test_pressure_and_truncation(self):
        from session_guard import preflight
        path=self.path
        self.assertTrue(preflight(path,0)['ready'])
        with path.open('wb') as f:f.truncate(4100*1024)
        self.assertFalse(preflight(path,0,configured=True)['ready'])
        with path.open('ab') as f:f.write(b'Truncating log')
        self.assertEqual(preflight(path,0)['reason'],'log_truncated')

    def test_no_press_timeout_reoffers_same_plan(self):
        s=self.w.state
        s._draw_settle[s.local_player_id]=self.t+16
        plan=dict(self.plan,steps=self.plan['steps'][:1])
        result=m.dispatch(self.r,plan)
        self.assertEqual(result['reason'],'draw_animation_unconfirmed')
        self.assertFalse(self.calls)
        self.assertFalse(result['unconfirmed'])
        self.t+=2
        self.assertEqual(m.dispatch(self.r,plan)['confirmed'],1)
        self.assertEqual(len(self.calls),1)

    def test_rewind_preserves_new_id(self):
        s=self.w.state
        ref='[entityName=weapon id=301 zone=PLAY zonePos=0 cardId=OLD player=2]'
        s._handle_power('FULL_ENTITY - Updating '+ref+' CardID=NEW')
        s._handle_power('TAG_CHANGE Entity='+ref+' tag=ATK value=3')
        self.assertEqual(s.entities[301].card_id,'NEW')

    def test_native_move_abort_before_first_button(self):
        from session_guard import InputGuard
        self.d.guard = InputGuard(self.path, (1, 2), 1, self.path.parent/'lock')
        for code in (4, 5, 7, 8):
            with patch.object(m.subprocess, 'run', return_value=NS(returncode=code)) as send:
                res=m.dispatch(self.r, self.plan)
                self.assertEqual(res['reason'], 'native_preflight_failed:no_input')
                self.assertFalse(res['attempted'])
                self.assertFalse(res['unconfirmed'])
                self.assertFalse(self.d.guard.pending.exists())
                self.assertEqual(send.call_count, 1)

    def test_interrupted_drag_stays_blocked(self):
        with patch.object(m.subprocess, 'run', return_value=NS(returncode=9)) as send:
            res=m.dispatch(self.r, self.plan)
            self.assertTrue(res['attempted'])
            self.assertTrue(res['unconfirmed'])
            self.assertEqual(send.call_count, 1)

    def test_late_receipt_retires_pending_without_reissue(self):
        from session_guard import InputGuard
        self.d.guard = InputGuard(self.path, (1, 2), 1, self.path.parent/'lock')
        self.plan['steps'] = self.plan['steps'][:1]
        with patch.object(m.subprocess, 'run', return_value=NS(returncode=0)) as send:
            before = self.t
            result = m.dispatch(self.r, self.plan)
            self.assertLess(self.t-before, 14)
            self.assertTrue(result['unconfirmed'])
            self.assertTrue(self.d.guard.pending.exists())
            self.r.tick()
            self.assertTrue(self.d.guard.pending.exists())
            m.append(self.path, m.receipt(1, 80, 11, [22, 23]))
            self.r.tick()
            self.assertFalse(self.d.guard.pending.exists())
            self.assertEqual(self.r.receipts[-1]['result'], 'confirmed_late')
            self.assertEqual(send.call_count, 1)

    def test_uncertain_restart_block(self):
        from session_guard import InputGuard
        args=(self.path,(1,2),1,self.path.parent/'lock')
        g=InputGuard(*args)
        g.before(dict(do='end'),self.w.state)
        with self.assertRaisesRegex(ValueError,'previous_input_unconfirmed'):
            InputGuard(*args)
        g.clear()
        InputGuard(*args)

    def test_opening_remote_ack_does_not_change_local_key(self):
        s=self.w.state
        actor=s.local_player_id
        s.name_to_pid['Local']=actor
        s._handle_choices('id=8 Player=Local TaskList= ChoiceType=MULLIGAN CountMin=0 CountMax=3')
        s.choices.entities=[21,22,23]
        old=m.decisions.key(self.w)
        self.assertEqual(old['phase'],'mulligan')
        for msg in ['id=9 Player=Other EntitiesCount=1','  Entities[0]=90']:
            s.feed_line('D 10:12:06.0000000 GameState.DebugPrintEntitiesChosen() - '+msg)
        self.assertEqual(old,m.decisions.key(self.w))
        s.choices.entities.reverse()
        self.assertNotEqual(old,m.decisions.key(self.w))

    def test_batch(self):
        result=m.dispatch(self.r,self.plan)
        self.assertEqual(result.get('confirmed'),3,result)
        self.assertEqual(self.calls,[['645,485,757,349'],['757,485,755,180'],['867,485,755,180']])

    def test_stale(self):
        self.plan['ticket']='old'
        with self.assertRaisesRegex(ValueError,'stale'):m.dispatch(self.r,self.plan)
        self.assertFalse(self.calls)

    def test_ranked_blocked(self):
        self.w.state.game_type='GT_RANKED'
        self.w.state.format_type='FT_STANDARD'
        self.plan['ticket']=m.snapshot(self.w)['ticket']
        out=m.dispatch(self.r,self.plan)
        self.assertEqual(out['reason'],'single_match_or_turn_guard')
        self.assertFalse(self.calls)

    def test_ticket_from_another_process_is_stale(self):
        other=m.powerlog.PowerLogWatcher(self.path)
        other.poll()
        self.t+=1
        self.plan['ticket']=m.snapshot(other)['ticket']
        with self.assertRaisesRegex(ValueError,'stale'):
            m.dispatch(self.r,self.plan)
        self.assertFalse(self.calls)

    def test_wrong_or_unknown_format_blocks_ranked(self):
        s=self.w.state
        s.game_type='GT_RANKED'
        desk=m.MacDesk(self.path,'ranked')
        for fmt in (None,'FT_WILD','FT_UNKNOWN'):
            s.format_type=fmt
            with self.assertRaisesRegex(ValueError,'standard_ranked_required'):
                desk.bind_match(self.w)
        s.format_type='FT_STANDARD'
        desk.bind_match(self.w)
        s.format_type='FT_WILD'
        self.assertFalse(desk.same_match(self.w))
        self.assertFalse(self.calls)

    def test_standard_title_required(self):
        self.assertFalse(m.standard_menu(b''))
        image=bytearray([255])*(756*443*4)
        self.assertFalse(m.standard_menu(image))
        for y,row in enumerate(m.STANDARD_TITLE,26):
            for x in range(23):
                if row & (1<<x):image[4*(y*756+256+x)]=0
        self.assertTrue(m.standard_menu(image))
        for y in range(26,35):
            image[4*(y*756+261)]^=255
        self.assertFalse(m.standard_menu(image))

    def test_ranked_requires_explicit_mode(self):
        self.w.state.game_type='GT_RANKED'
        self.w.state.format_type='FT_STANDARD'
        with self.assertRaisesRegex(ValueError,'active_match_required'):
            m.MacDesk(self.path).bind_match(self.w)
        desk=m.MacDesk(self.path,'ranked')
        desk.bind_match(self.w)
        self.assertTrue(desk.same_match(self.w))
        self.w.state.incarnation='next-game'
        self.assertFalse(desk.same_match(self.w))
        with self.assertRaisesRegex(ValueError,'active_match_required'):
            desk.bind_match(self.w)
        self.assertFalse(self.calls)

    def test_ranked_codex_plan(self):
        self.w.state.game_type='GT_RANKED'
        self.w.state.format_type='FT_STANDARD'
        self.d=m.MacDesk(self.path,'ranked')
        self.d.bind_match(self.w)
        self.r=m.harness.HybridRunner(self.d,self.w,False)
        self.plan['ticket']=m.snapshot(self.w)['ticket']
        self.assertEqual(m.dispatch(self.r,self.plan)['confirmed'],3)

    def test_no_next_game_or_replaced_log(self):
        for obj,attr,value in [(self.w.state,'game_seq',2),(self.w.state,'incarnation','other'),
                               (self.w,'file_id',(99,100))]:
            with patch.object(obj,attr,value):
                self.assertFalse(self.d.same_match(self.w))
        self.assertFalse(self.calls)

    def test_focus(self):
        with patch.object(m,'probe',return_value=dict(window='changed',ready=1)):
            with self.assertRaisesRegex(ValueError,'focus'):m.dispatch(self.r,self.plan)
        self.assertFalse(self.calls)

    def test_choice_geometry(self):
        s=NS(choices=NS(entities=[102,103]),entities={102:NS(card_id='TIME_000ta'),103:NS(card_id='TIME_000tb')})
        self.assertEqual(m.gestures(dict(do='choose',slot=1,total=2),s),[(455,668)])
        self.assertEqual(m.gestures(dict(do='choose',slot=2,total=2),s),[(273,668)])
        self.assertEqual(m.gestures(dict(do='mulligan',total=4,toggle_slots=[3,4]),s),
                         [(861,420),(1062,420),(759,705)])

    def test_unknown_and_trailing_commands(self):
        for steps in [[{'do':'end'},{'do':'end'}],[{'do':'click'}],[{'do':'play_card','from_id':True}]]:
            with self.assertRaises(ValueError):m.validate(dict(v=2,steps=steps))

if __name__=='__main__':unittest.main(verbosity=2)
