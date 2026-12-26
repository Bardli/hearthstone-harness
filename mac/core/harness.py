# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""v4.3 portable HybridRunner subset."""
import time,json
class StaleBeforePress(ValueError):
    """No button was touched during this gesture."""


class DrawNotReady(ValueError):
    pass


class LayoutNotReady(ValueError):
    """Layout changed before any button press; waiting cannot replay input."""


def _board_wait(st, step):
    if hasattr(st, 'board_wait'):
        return st.board_wait(step)
    return None


class HybridRunner:
    """Tick-driven v2 executor synced against PowerLogWatcher."""

    def __init__(self, desk, watcher, dry=True):
        self.desk = desk
        self.watcher = watcher
        self.dry = dry
        self.job = None
        self.note = {'status': 'idle'}
        self.receipts = []
        self.timing = {}
        self.plan_id = None
        self.observed=self.offered=self.logic_ready_at=self.plan_match=self.last_consumed=self.last_confirmed=None
        self.journal=None
        self.play_inputs=[]
        self.attack_inputs=[]
        self.last_ticket = None
        self.uncertain_match = None
        self.pending_card_ack = None
        self.pending_opening = None
        self.resolved_opening = None

    def reconcile_opening(self):
        """Only classify a final receipt; never resume or issue input by polling."""
        import decision_events as decisions
        j = self.pending_opening
        if not j or self.job:
            return False
        w = self.watcher
        if (j['mulligan_incarnation'] != w.state.incarnation or
                j['match'] != (w.path,w.state.game_seq,w.state.local_player_id)):
            self.pending_opening = None
            return False
        proof = decisions.closed_opening(w, j)
        if proof is None or self.uncertain_match != j['match']:
            return False
        self.pending_opening = None
        self.resolved_opening = j
        self.receipts.append(dict(step=j['i']+1, do='mulligan',
            result='confirmed_late' if proof['matched'] else 'mulligan_mismatch',
            ms=round((time.monotonic()-j['send_at'])*1000,1), **proof))
        if proof['matched'] and j.get('verify_after_close'):
            if getattr(self.desk,'guard',None):
                self.desk.guard.clear()
            self.uncertain_match = None
            self.note = dict(status='replan_needed', reason='opening_confirmed_late',
                             confirmed=1, proof=proof['actual'])
        else:
            self.note = dict(status='halt', reason='opening_resolved:explicit_resume_required',
                             confirmed=int(proof['matched']))
        self.record()
        return True

    def halt(self, why):
        if self.job and (self.job.get('waiting') or self.job.get('dispatching')):
            self.uncertain_match = self.job['match']
            if (why=='opening_unverified' and self.job.get('dispatching')
                    and self.job.get('mulligan_verify') and self.job.get('send_at') is not None):
                self.pending_opening = dict(self.job, verify_after_close=True)
            if (why in ('no_log_confirmation','mulligan_result_mismatch:no_retry')
                    and self.job.get('mulligan_verify') and self.job.get('waiting')):
                self.pending_opening = dict(self.job)
            if why == 'no_log_confirmation':
                pending = dict(self.job)
                if pending.get('expect_attack') is not None:
                    pending['expect_card'] = pending['expect_attack']
                if pending.get('expect_card') is not None:
                    self.pending_card_ack = (pending, self.plan_id)
        self.job = None
        self.note = {'status': 'halt', 'reason': why, 'confirmed': sum(r['result'].startswith('confirmed') for r in self.receipts)}
        if self.receipts==[] or why not in ('stopped','cancelled'):self.record()

    def stamp(self,name,value=None):
        if self.timing.get('plan_received_at') is None:return
        self.timing[name]=time.monotonic() if value is None else value
        stages=('logic_ready_at','notified_at','plan_received_at','anim_released_at','pressed_at','receipt_at')
        self.timing['delta_ms']={a[:-3]+'__'+b[:-3]:round((self.timing[b]-self.timing[a])*1000,2)
                                 for a,b in zip(stages,stages[1:]) if a in self.timing and b in self.timing}

    def record(self):
        if self.journal and (self.play_inputs or self.attack_inputs or self.timing.get('plan_received_at') is not None):
            with self.journal.open('a',encoding='utf8') as f:
                print(json.dumps(dict(plan_id=self.plan_id,expect=self.last_consumed,note=self.note,timing=self.timing,receipts=self.receipts,play_inputs=self.play_inputs,attack_inputs=self.attack_inputs),
                                 ensure_ascii=False),file=f)

    def status(self):
        return {
            'timing': dict(self.timing),
            **self.note,
            'plan_id': self.plan_id,
            'receipts': list(self.receipts),
            'attack_inputs': list(self.attack_inputs),
            'log_version': self.watcher.state.version,
            'options_id': self.watcher.state.options_id,
        }

    def start(self, plan_dict, plan_id='codex'):
        import decision_events as decisions
        import dark_gift
        if self.job:
            raise ValueError('busy')
        steps = plan_dict.get('steps', [])
        if not steps:
            raise ValueError('empty_steps')
        self.watcher.poll()
        state = self.watcher.state
        if getattr(self.watcher,'log_error',None):
            raise ValueError(self.watcher.log_error)
        if state.log_truncated:
            raise ValueError(f'power_log_truncated:{state.log_truncation_source or "unknown"}')
        if not state.local_player_id or state.identity_conflict or state.game_entity_id is None:
            raise ValueError('local_identity_unconfirmed')
        if self.uncertain_match == (self.watcher.path,state.game_seq,state.local_player_id):
            raise ValueError('previous_input_unconfirmed:no_replay')
        if any('gift_ticket' in step for step in steps):
            if len(steps) != 1 or steps[0]['do'] != 'choose' or not getattr(self.desk,'log_only',False):
                raise ValueError('gift_requires_one_log_only_choice')
            dark_gift.validate_pick(self.watcher, steps[0])
        expect=plan_dict.get('expect')
        received=time.monotonic()
        if expect is not None:
            if not getattr(self.desk,'log_only',False) or len(steps)!=1:
                raise ValueError('guarded_epoch_requires_one_log_only_action')
            decisions.check(self.watcher,expect,steps[0])
            if not self.offered or self.offered[0]!=expect or self.last_consumed==expect:
                raise ValueError('stale_or_unoffered_expect')
        self.resolved_opening = self.pending_opening = None
        self.plan_match=(self.watcher.path,state.game_seq,state.local_player_id)
        self.plan_id = plan_id
        self.play_inputs=[]
        self.attack_inputs=[]
        self.receipts = []
        self.timing = {'solve_ms': plan_dict.get('solve_ms'), 'strategy': plan_dict.get('strategy')}
        if expect is not None:
            self.timing.update(logic_ready_at=self.offered[1],notified_at=self.offered[2],plan_received_at=received)
            self.stamp('plan_received_at',received)
        if 'gift_ticket' in steps[0]:
            self.timing['gift_gate_at_plan'] = state.choice_wait
        self.job = {
            'steps': steps, 'expect':expect, 'incarnation':getattr(state,'incarnation',None),
            'review': plan_dict.get('review'),
            'match': (self.watcher.path, state.game_seq, state.local_player_id),
            'i': 0,
            'waiting': False,
            'start_at': time.monotonic(),
            'due': time.monotonic() + 3.0,
            'wait_visual_due': time.monotonic() + (25.0 if steps[0]['do']=='mulligan' else 15.0),
        }
        self.note = {'status': 'accepted', 'when': 'now', 'steps': len(steps)}
        if expect is None:self.tick()  # guarded submit returns before any physical input
        return {**self.note, 'plan_id': self.plan_id, 'timing': self.timing}

    @staticmethod
    def matches_option(job, state):
        if state.last_submission != job['expect_card']:
            return False
        if job.get('expect_attack') is not None and job.get('expect') is None:
            # An attack can be submitted before the reaction/next options arrive.
            return (state.submit_serial == job['pre_card_serial'] + 1
                    and state.options_id != job['pre_opt_id'])
        if 'expect_sub' not in job:
            return True
        return (state.submit_serial == job['pre_card_serial'] + 1
                and state.last_sub_option == job['expect_sub'])

    def wrong_card(self, job, state):
        actual = state.last_submission
        options = job.get('hand_options', {})
        if (not options or state.identity_conflict or state.log_truncated or
                (self.watcher.path, state.game_seq, state.local_player_id) != job['match'] or
                state.submit_serial <= job['pre_card_serial'] or not actual or
                actual[:2] != job['expect_card'][:2]):
            return None
        actor = options.get(actual[2])
        if actor is not None and actor != job['pre_from_id']:
            return dict(step=job['i']+1, do='play_card', result='wrong_card_played',
                        expected_entity=job['pre_from_id'], actual_entity=actor,
                        selected_option=actual[2], expected_option=job['expect_card'][2])
        return None

    def tick(self):
        import decision_events as decisions
        import dark_gift
        self.watcher.poll()
        j = self.job
        error = getattr(self.watcher,'log_error',None)
        if j and (error or (j.get('incarnation') and j['incarnation'] != self.watcher.state.incarnation)):
            self.halt(error or 'match_changed:no_retry')
            return
        if not j:
            self.reconcile_opening()
            # Read-only reconciliation even after timeout. Never dispatch an old plan.
            if self.pending_card_ack:
                old, pid = self.pending_card_ack
                st = self.watcher.state
                if error or (old.get('incarnation') and old['incarnation'] != st.incarnation) or (
                        self.watcher.path, st.game_seq, st.local_player_id) != old['match']:
                    self.pending_card_ack = None
                elif mismatch := self.wrong_card(old, st):
                    self.pending_card_ack = None
                    self.receipts.append(mismatch)
                    self.halt('wrong_card_played:no_retry')
                elif (not st.identity_conflict and not st.log_truncated
                      and st.submit_serial > old['pre_card_serial']
                      and self.matches_option(old, st)):
                    self.pending_card_ack = None
                    if getattr(self.desk, 'guard', None):
                        self.desk.guard.clear()
                    self.uncertain_match = None
                    self.last_confirmed=old.get('expect')
                    self.stamp('receipt_at')
                    self.receipts.append({'step':old['i']+1,'do':old['steps'][old['i']]['do'],'result':'confirmed_late',
                        'ms':round((time.monotonic()-old['send_at'])*1000,1)})
                    self.note = {'status':'done' if old['i']+1==len(old['steps']) else 'replan_needed',
                                 'reason':'late_game_receipt','confirmed':len(self.receipts),'plan_id':pid}
                    self.record()
            return
        try:
            if not self.desk.screen.focused():
                self.halt('focus_lost')
                return
            st = self.watcher.state
            if st.log_truncated:
                self.halt(f'power_log_truncated:{st.log_truncation_source or "unknown"}')
                return
            t = time.monotonic()
            if j['waiting']:
                # A turn boundary retires END. Never press it again to obtain a receipt.
                if (j['steps'][j['i']]['do']=='end' and
                    (st.turn != j['input_turn'] or st.phase == 'victory') and
                    st.last_submission != j.get('expect_card') and
                    not st.identity_conflict and st.game_seq==j['match'][1]):
                    j['waiting']=False
                    self.halt('turn_changed_without_end_receipt')
                    return
                changed = (
                    st.options_id != j['pre_opt_id']
                    or st.phase != j['pre_phase']
                    or (j.get('pre_from_id') is not None and not st.can_entity_act(j['pre_from_id']))
                )
                if j.get('expect_attack') is not None:
                    changed = (st.last_submission == j['expect_attack'] and st.options_id != j['pre_opt_id'])
                    if st.last_submission == j['expect_attack'] and j['i']+1 == len(j['steps']):
                        changed = True
                if j.get('expect_card') is not None:
                    mismatch = self.wrong_card(j, st)
                    if mismatch:
                        self.receipts.append(mismatch)
                        self.halt('wrong_card_played:no_retry')
                        return
                    changed = ((self.watcher.path, st.game_seq, st.local_player_id) == j['match']
                               and not st.identity_conflict and st.submit_serial > j['pre_card_serial']
                               and self.matches_option(j, st))
                    if changed and j['i']+1<len(j['steps']) and st.options_id==j['pre_opt_id']:
                        # Stay read-only until a new option list arrives. Never reissue this press.
                        if st.phase in ('own','transition') and t-j['send_at']<4.0:
                            self.note=dict(status='checking',reason='await_next_options')
                            return
                        self.receipts.append({'step':j['i']+1,'do':j['steps'][j['i']]['do'],'result':'confirmed'})
                        self.job=None
                        self.note={'status':'replan_needed','reason':'await_next_options','confirmed':len(self.receipts)}
                        self.record()
                        return
                if j.get('expect_choice') is not None:
                    changed = ((self.watcher.path, st.game_seq, st.local_player_id) == j['match']
                               and not st.identity_conflict and st.last_choice_submission == j['expect_choice'] and
                               st.choice_submit_serial > j['pre_choice_serial'])
                    if changed and ('gift_ticket' in j['steps'][j['i']] or j.get('expect') and j['steps'][j['i']]['do']=='choose'):
                        step = j['steps'][j['i']]
                        changed = st.last_choice_entity == (st.choice_submit_serial, j['expect_choice'], step['entity_id'])
                if j.get('mulligan_verify') and j['mulligan_incarnation']!=st.incarnation:
                    self.halt('mulligan_match_changed:no_retry')
                    return
                if changed and j.get('mulligan_verify'):
                    outcome=decisions.mulligan_result(st,*j['mulligan_verify'])
                    if outcome is False:
                        self.halt('mulligan_result_mismatch:no_retry')
                        return
                    changed=outcome is True
                if not changed:
                    if t > j['due']:
                        if (j.get('expect_card') is not None and
                                t <= j['due'] + 30.0):
                            # Keep IPC clients attached while only polling the game.
                            self.note = {'status':'checking','reason':'late_receipt_wait_no_input',
                                         'step':j['i']+1,'do':j['steps'][j['i']]['do']}
                        else:
                            self.halt('no_log_confirmation')
                    return
                if getattr(self.desk,'guard',None):
                    self.desk.guard.clear()
                self.last_confirmed=j.get('expect')
                self.stamp('receipt_at',t)
                self.receipts.append({
                    'step': j['i'] + 1,
                    'do': j['steps'][j['i']]['do'],
                    'result': 'confirmed',
                    'ms': round((t - j['send_at']) * 1000, 1),
                    **({'mulligan':st.mulligan_proof.facts()} if j.get('mulligan_verify') else {}),
                })
                j['i'] += 1
                j['waiting'] = False
                j['wait_visual_due'] = t + 15.0
                if j['i'] >= len(j['steps']):
                    self.timing['total_ms'] = round((t - j['start_at']) * 1000, 1)
                    self.job = None
                    self.note = {'status': 'done', 'confirmed': len(self.receipts)}
                    self.record()
                    return

            board_wait=_board_wait(st,j['steps'][j['i']])
            if j.get('expect') or getattr(self.desk, 'log_only', False):
                last_gate=j.pop('gate_sample',None)
                if last_gate:
                    durations=self.timing.setdefault('gate_ms',{})
                    reason,start=last_gate
                    durations[reason]=round(durations.get(reason,0)+(t-start)*1000,3)
                reason=(getattr(st,'opening_wait',None) or getattr(st,'choice_wait',None) or getattr(st,'draw_wait',None)
                        or ('visual_sync' if st.visual_synced and not st.visual_ready else board_wait))
                if reason:j['gate_sample']=(reason,t)
            if j.get('expect') and decisions.key(self.watcher)!=j['expect']:
                self.halt('stale_expect')
                return
            if 'gift_ticket' in j['steps'][j['i']]:
                dark_gift.validate_pick(self.watcher, j['steps'][j['i']])
            opening = getattr(st, 'opening_wait', None)
            if j['steps'][j['i']]['do'] == 'mulligan' and opening:
                if t > j['wait_visual_due']:
                    self.halt('opening_animation_unconfirmed')
                else:
                    self.note = {'status':'waiting_animation','reason':opening,'step':j['i']+1}
                return
            if j['steps'][j['i']]['do']=='choose' and getattr(self.desk,'log_only',False) and st.choice_wait:
                if t>j['wait_visual_due']: self.halt('choice_begin_unconfirmed')
                else: self.note={'status':'waiting_animation','reason':st.choice_wait,'step':j['i']+1}
                return
            if (j['steps'][j['i']]['do']=='end' and
                    (st.turn!=getattr(self.desk,'turn',st.turn) or st.phase in ('enemy','victory'))):
                self.halt('turn_changed_before_end:no_input')
                return
            if getattr(st, 'draw_wait', None):
                if t > j['wait_visual_due']:
                    self.halt('draw_animation_unconfirmed')
                else:
                    self.note={'status':'waiting_animation','reason':st.draw_wait,'step':j['i']+1}
                return
            if st.visual_synced and not st.visual_ready:
                if t > j.get('wait_visual_due', t + 15.0):
                    self.halt('visual_not_ready')
                    return
                self.note = {
                    'status': 'waiting_animation',
                    'step': j['i'] + 1,
                    'visual_turn': st.visual_turn,
                    'turn': st.turn,
                    'visual_options_played': st.visual_options_played,
                    'options_played': st.local_options_played,
                }
                return

            if board_wait:
                if t>j['wait_visual_due']:
                    step = j['steps'][j['i']]
                    self.timing['board_block'] = dict(reason=board_wait, step=j['i']+1,
                                                      rows=st.board_evidence(step))
                    self.halt('board_layout_unconfirmed:no_input')
                else:
                    self.note=dict(status='waiting_animation',reason=board_wait,step=j['i']+1)
                return
            while j['i'] < len(j['steps']):
                step = j['steps'][j['i']]
                if (st.identity_conflict or not st.local_player_id
                        or (self.watcher.path, st.game_seq, st.local_player_id) != j['match']):
                    raise ValueError('local_identity_changed')
                expected_phase = {'choose': 'choice', 'mulligan': 'mulligan'}.get(step['do'], 'own')
                if st.phase != expected_phase:
                    raise ValueError('wrong_action_phase:' + st.phase)
                # A confirmed prefix is never replayed. Yield before arming the
                # next gesture, with no uncertainty marker for the unsent tail.
                if j['i'] and j['review']:
                    review = j['review'](st, step)
                    if review:
                        self.job = None
                        self.note = dict(status='replan_needed', confirmed=len(self.receipts),
                                         next_step=j['i']+1, **review)
                        self.record()
                        return
                if step.get('from_id') is not None:
                    actor = st.entities.get(step['from_id'])
                    if actor is None or actor.controller != st.local_player_id:
                        raise ValueError('not_a_local_actor')
                if j.get('expect'):
                    self.watcher.poll()
                    opt_guard=decisions.check(self.watcher,j['expect'],step)
                    self.stamp('anim_released_at')
                if self.dry:
                    self.job = None
                    self.note = {'status': 'preview_only', 'would_do': step, 'remaining': len(j['steps']) - j['i'] - 1}
                    return
                send_at = time.monotonic()
                pre_opt = st.options_id
                pre_phase = st.phase
                j['expect_attack'] = ((st.game_seq, pre_opt, st.option_for_entity(step['from_id']).index, step['to_id'])
                                      if step['do']=='attack_entity' and st.option_for_entity(step['from_id']) else None)
                if j['expect_attack'] is not None:
                    j['pre_card_serial'] = st.submit_serial
                self.desk.input_watcher = self.watcher
                self.desk.input_plan_id = self.plan_id
                j['expect_card'] = None
                if step['do'] in ('hero_power','end'):
                    opt=next((o for o in st.options if o.opt_type=='END_TURN'),None) if step['do']=='end' else st.option_for_entity(st.hero_power().id)
                    if opt is None:raise ValueError('no_live_option')
                    j['expect_card']=(st.game_seq,pre_opt,opt.index,step.get('to_id') or 0)
                    j['pre_card_serial']=st.submit_serial
                if step['do'] == 'use_ability':
                    if not j.get('expect') or len(j['steps']) != 1:
                        raise ValueError('ability_requires_single_ticket')
                    j['expect_sub'] = decisions.ability_slot(st,step)[1]
                if step['do'] in ('play_card','activate_location'):
                    opt=st.option_for_entity(step['from_id'])
                    if opt is None or opt.opt_type!='POWER':
                        raise ValueError('no_current_card_option')
                    j['expect_card']=(st.game_seq,pre_opt,opt.index,step.get('to_id') or 0)
                    j['pre_card_serial']=st.submit_serial
                j['expect_choice'] = None
                if step['do'] in ('mulligan','choose'):
                    if not st.choices or (step['do']=='mulligan' and not step.get('confirm',True)):
                        raise ValueError('choice_submission_required')
                    j['expect_choice'] = (st.game_seq, st.choices.id)
                    j['pre_choice_serial'] = st.choice_submit_serial
                if j.get('expect') and opt_guard:
                    j['expect_card']=(st.game_seq,pre_opt,opt_guard.index,step.get('to_id') or 0)
                    j['pre_card_serial']=st.submit_serial
                self.desk.expect_guard=j.get('expect')
                if step['do']=='mulligan':
                    j['send_at']=send_at
                    originals=[i for i in st.choices.entities if st.entities[i].card_id!='GAME_005']
                    slots=step.get('toggle_slots',[])
                    if (len(originals)!=step.get('total',3) or len(set(originals))!=len(originals)
                            or any(type(k) is not int or not 1<=k<=len(originals) for k in slots)
                            or len(set(slots))!=len(slots)):
                        raise ValueError('invalid_mulligan_layout:no_input')
                    j['mulligan_incarnation']=st.incarnation
                    j['mulligan_verify']=(originals,{originals[k-1] for k in slots})
                j['dispatching'] = True
                if j.get('expect'):
                    self.last_consumed = j['expect']
                self.desk.play_trace = None
                self.desk.attack_trace = None
                if step['do'] == 'play_card':
                    # Freeze option -> entity before the client's next options list replaces it.
                    hand_ids = {e.id for e in st.hand()} if hasattr(st, 'hand') else set()
                    j['hand_options'] = {o.index:o.main_entity for o in getattr(st, 'options', ())
                                         if o.main_entity in hand_ids}
                else:
                    j.pop('hand_options', None)
                try:
                    res = self.desk.send_v2(step, st)
                finally:
                    if self.desk.attack_trace is not None:
                        self.attack_inputs.append(dict(step=j['i']+1, **self.desk.attack_trace))
                    if self.desk.play_trace is not None:
                        self.play_inputs.append(dict(step=j['i']+1, **self.desk.play_trace))
                if self.desk.play_trace is not None and res:
                    self.play_inputs[-1].update({k:res[k] for k in ('source_down','actual_source_px','endpoint') if k in res})
                j['dispatching'] = False
                if j['i'] == 0 and res and 'source_down' in res:
                    self.stamp('pressed_at',res['source_down'])
                    self.timing['first_down_ms'] = round((res['source_down'] - j['start_at']) * 1000, 1)
                j['input_turn'] = getattr(st,'turn',None)
                j['waiting'] = True
                j['pre_opt_id'] = pre_opt
                j['pre_phase'] = pre_phase
                j['pre_from_id'] = step.get('from_id')
                j['send_at'] = send_at
                j['due'] = time.monotonic() + (12.0 if j['expect_card'] is not None or (j.get('expect') and j.get('mulligan_verify')) else 3.0)
                self.note = {'status': 'checking', 'step': j['i'] + 1, 'do': step['do']}
                return
        except StaleBeforePress as e:
            if j.get('expect'):
                self.last_consumed = None
            j['dispatching']=False
            self.halt(str(e))
        except DrawNotReady as e:
            j['dispatching'] = False
            if time.monotonic()>j['wait_visual_due']:
                self.halt('options_timeout:no_input')
                return
            self.note={'status':'waiting_animation','reason':str(e),'step':j['i']+1}
        except LayoutNotReady as e:
            # This exception originates exclusively in refresh_layout, before send_v2 sends input.
            j['dispatching'] = False
            if time.monotonic() >= j['wait_visual_due']:
                self.halt(str(e))
            else:
                self.note = {'status':'waiting_layout','reason':str(e)}
        except (ValueError, RuntimeError, OSError) as e:
            self.halt(str(e))
