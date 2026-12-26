# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Mac v4.3. Only external decisions. Explicitly armed one-shot foreground dispatch."""
import argparse
import subprocess
import select
import os
import json
import hashlib
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "core"))
import decision_events as decisions
import geometry
import harness
import powerlog
from local_cards import rules, require_rules
import dark_gift
import quartz_preview
import opening_check
import hand_probe
import play_hud
from session_guard import InputGuard, preflight, read_checkpoint

LOGS = Path("/Applications/Hearthstone/Logs")
SAMPLE = ROOT / "sample" / "board.txt"


def current(root):
    if root.name == "Power.log":
        return root
    sessions = sorted(p for p in root.glob("Hearthstone_????_??_??_??_??_??") if p.is_dir())
    return (sessions[-1] if sessions else root) / "Power.log"


def turn_context(s, db):
    """Public observations only. Never infer hidden cards or rank actions."""
    own = s.local_player_id
    hurt = sorted(eid for pid, eid in s.tracker.hurt if pid == own) if s.tracker.damage_turn == s.turn else []
    return dict(
        friendly_damaged_ids=hurt,
        friendly_damaged_count=len(hurt),
        ally_free_slots=max(0, 7-len(s.ally_board())),
        enemy_free_slots=max(0, 7-len(s.enemy_board())),
        enemy_plays_seen=[(cid, db.get(cid, (cid,))[0], n)
                          for (pid, cid), n in s.tracker.played.items()
                          if pid in s.players and pid != own and cid],
    )


def snapshot(w, *, preview=False):
    s = w.state
    out = dict(phase=s.phase, game_type=s.game_type, format_type=s.format_type, game=s.game_seq, turn=s.turn, parsed_bytes=s.log_size_bytes,
               options=s.options_id, visual_sync=s.visual_synced)
    if w.log_error or s.identity_conflict or s.log_truncated or not s.local_player_id or s.game_entity_id is None:
        return dict(out, status=w.log_error or "unsafe_or_incomplete")
    if s.phase=="victory":
        p=s.player_entity(s.local_player_id)
        return dict(out,status="finished",result=p.tags.get("PLAYSTATE") if p else None,
                    submissions=s.submit_serial,choice_submissions=s.choice_submit_serial)
    enemy_preview = (preview and s.phase == 'enemy' and not s.block_depth
                     and not getattr(w, '_partial', b'') and s.step == 'MAIN_ACTION'
                     and time.monotonic() - s.logic_at >= decisions.QUIET)
    if not enemy_preview and not decisions.ready(w):
        return dict(out, status="waiting_for_decision")
    # The initial draw can sit behind both players' mulligan animations.
    # Hold the input ticket until its PTL task ends. The existing 3s settle
    # still runs in the executor, with its original timeout and safety checks.
    if (s.phase=='own' and s.turn in (1,2) and
            s.draw_wait in ('await_draw_task_end','draw_task_in_progress')):
        return dict(out,status='waiting_for_decision',draw_wait=s.draw_wait)
    f = s.to_facts()
    db = rules()
    seen = list(f['hand']) + list(f['ally_board']) + list(f['enemy_board'])
    if f['choices']:
        seen += f['choices']['entities']
    for h in ('hero_power','ally_hero','enemy_hero'):
        if f[h]:
            seen.append(f[h])
    for row in seen:
        ent=s.entities.get(row['id'])
        if not ent:
            continue
        row['card_id']=ent.card_id
        row['type']=ent.card_type
        values={k:v for k,v in ent.tags.items() if k.startswith('TAG_SCRIPT_DATA_NUM_')}
        if values:
            row['script_data']=values
        if ent.card_type=='MINION':
            row.update(atk=ent.atk,hp=ent.remaining_hp)
        if ent.card_type=='LOCATION':
            row['durability']=ent.remaining_hp
        if ent.card_id in db:
            row['name'],row['text']=db[ent.card_id]
            if ent.card_id=='CATA_585' and 'TAG_SCRIPT_DATA_NUM_1' in values:
                row['base_damage']=values['TAG_SCRIPT_DATA_NUM_1']
                row['text']=row['text'].replace('$8','$'+str(row['base_damage']),1)
        row["flags"]=[k for k in ("FROZEN","POISONOUS","LIFESTEAL","REBORN","STEALTH","IMMUNE","DORMANT","RUSH","CHARGE","WINDFURY","SILENCED") if ent.has(k)]
    visible={key:f[key] for key in ("mana","ally_hero","enemy_hero","hero_power","hand","ally_board","enemy_board","choices","visual_ready","opening_wait","attack_waits","choice_wait","draw_wait")}
    visible['weapons']=[dict(id=e.id,card_id=e.card_id,name=db.get(e.card_id, [e.card_id])[0],owner=e.controller,attack=e.atk,durability=int(e.tags.get('DURABILITY',e.tags.get('HEALTH',0)))-e.damage) for e in s.entities.values() if e.zone=='PLAY' and e.card_type=='WEAPON']
    for weapon in visible['weapons']:
        weapon['text'] = db.get(weapon['card_id'], ('', ''))[1]
    visible['context'] = turn_context(s, db)
    if enemy_preview:
        # The previous turn's option list cannot be used to plan a click.
        fields = {k: visible[k] for k in ('ally_hero','enemy_hero','hand','ally_board','enemy_board','weapons','context')}
        for row in fields['hand'] + fields['ally_board'] + fields['enemy_board']:
            row.pop('ready', None)
            row.pop('playable', None)
        return dict(out, status='waiting_for_decision', preview=fields)
    hero = s.ally_hero()
    if hero and (why := s.attack_wait(hero.id)):
        visible['attack_waits'][str(hero.id)] = why
    visible['legal_options']=[vars(o) for o in s.options] if s.phase=='own' else []
    abilities = []
    if s.phase == 'own':
        for opt in s.options:
            for index, eid, targets in opt.sub_options:
                ent = s.entities.get(eid)
                card = ent.card_id if ent else ''
                name, description = db.get(card, ('',''))
                try:
                    pick=dict(from_id=opt.main_entity,ability_id=eid)
                    if targets: pick['to_id']=targets[0]
                    decisions.ability_slot(s,pick)
                    blocked=None
                except ValueError as error:
                    blocked=str(error)
                abilities.append(dict(from_id=opt.main_entity, ability_id=eid, index=index, blocked=blocked,
                                      name=name, text=description, targets=targets))
    if abilities:
        visible['abilities'] = abilities
    if s.phase=='own':
        for row in visible['hand']:
            # Report only the client's explicit tag. Unseen does not mean false.
            ent=s.entities.get(row['id'])
            if ent and ent.tags.get('POWERED_UP') in (0,1):
                row['powered_up']=bool(ent.tags['POWERED_UP'])
                if row['powered_up']:row['flags'].append('POWERED_UP')
            opt = s.option_for_entity(row['id'])
            if opt and opt.sub_options:
                row['blocked']='deployment_suboptions_not_supported'
            elif opt and opt.targets and row['type']=='MINION' and row['card_id']!='TLC_600':
                row['blocked']='targeted_deployment_not_calibrated'
    visible['dark_gift']=dark_gift.offer(w)
    visible['recent']=list(s.tracker.recent)
    visible['local_player_id']=s.local_player_id
    key=[str(w.path),w.file_id,s.incarnation,s.game_seq,s.turn,s.phase,s.options_id,s.choice_submit_serial,
         {k:v for k,v in visible.items() if k not in ("visual_ready","opening_wait","attack_waits","choice_wait","draw_wait","dark_gift")}]
    ticket=hashlib.sha256(json.dumps(key,sort_keys=True,default=str).encode()).hexdigest()[:24]
    return dict(out,status="needs_decision",ticket=ticket,**visible)


def watch(root, continuous):
    last = prev = watcher = None
    scan = 0
    while True:
        if time.monotonic() >= scan:
            path = current(root)
            scan = time.monotonic() + 0.25
        if path != last or not path.is_file():
            watcher = None
            last = path
        if watcher is None and path.is_file():
            watcher = powerlog.PowerLogWatcher(path)
        if watcher is None:
            report = {"status": "waiting_for_log"}
        else:
            watcher.poll()
            if not continuous:
                time.sleep(decisions.QUIET + 0.005)
                watcher.poll()
            report = snapshot(watcher)
        report.update(file=str(path), input_enabled=False)
        if report != prev:
            print(json.dumps(report, ensure_ascii=False), flush=True)
            prev = report
        if not continuous:
            return
        time.sleep(.025)


def mac_point(pt):
    # Calibrated affine profile for the measured 1512 x 886/887 point client window only.

    return (round(756 + (pt[0]-479.5)*858/640), round(29 + (pt[1]+.5)*858/640))


class MemoryDesk:
    """No desktop capabilities. Validate IDs and record an in-memory trace."""
    log_only = True
    def __init__(self):
        self.screen = self
        self.trace = []
        self.active = True

    def focused(self):
        return self.active

    def send_v2(self, step, state):
        if step["do"] != "attack_entity":
            raise ValueError("fixture_only_supports_attacks")
        decisions.check(self.input_watcher, decisions.key(self.input_watcher), step)
        src, dst = (mac_point(geometry.entity_point(state, step[k])) for k in ("from_id","to_id"))
        self.trace.append(dict(actor=step["from_id"], target=step["to_id"],
                               source_pt=src, target_pt=dst, options=state.options_id))


def append(path, lines):
    with path.open("a", encoding="utf-8") as f:
        for line in lines:
            f.write("D 18:02:00.0000010 " + line + "\n")


PTL = "PowerTaskList.DebugPrintPower() - "
OPT = "GameState.DebugPrintOptions() - "
TAG = "GameState.DebugPrintPower() - TAG_CHANGE Entity="
PRESENT = ["PowerTaskList.DebugDump() - ID=100 ParentID=0 PreviousID=1 TaskCount=4",
           PTL+"TAG_CHANGE Entity=GameEntity tag=TURN value=1",
           PTL+"TAG_CHANGE Entity=GameEntity tag=STEP value=MAIN_ACTION"]
PRESENT += [PTL+f"FULL_ENTITY - Updating [entityName=Token id={e} zone=PLAY zonePos={slot} cardId=X player={pid}] CardID=X"
            for e, pid, slot in [(21,1,1),(22,1,2),(23,1,3),(80,2,1)]]
PRESENT += ["PowerProcessor.EndCurrentTaskList() - m_currentTaskList=100"]


def receipt(index, target, options, remaining):
    rows = [f"GameState.SendOption() - selectedOption={index} selectedSubOption=-1 selectedTarget={target} selectedPosition=0"]
    if options == 11:
        rows += [TAG+"80 tag=ZONE value=GRAVEYARD", TAG+"21 tag=DAMAGE value=2"]
    if options:
        rows += [OPT+f"id={options}", OPT+"option 0 type=END_TURN mainEntity= error=NONE errorParam="]
        for k, eid in enumerate(remaining, 1):
            rows += [OPT+f"option {k} type=POWER mainEntity={eid} error=NONE errorParam=",
                     OPT+"target 0 66 error=NONE errorParam="]
    return rows


def check(flag, why):
    if not flag:
        raise RuntimeError(why)


def replay():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)/"Power.log"
        p.write_bytes(SAMPLE.read_bytes())
        start = time.perf_counter()
        w = powerlog.PowerLogWatcher(p)
        w.poll()
        parse_ms = 1000*(time.perf_counter()-start)
        plan = json.loads((ROOT/"sample"/"plan.json").read_text())
        desk = MemoryDesk()
        # dry=True exits before dispatch, so use full runner with an in-memory desk only.
        runner = harness.HybridRunner(desk, w, dry=False)
        runner.start(plan, "synthetic")
        first_gate = runner.note.get("reason")
        check(first_gate == "await_board_position" and not desk.trace, runner.note)
        append(p, PRESENT)
        runner.tick()
        check(not desk.trace and runner.note.get("reason")=="board_settling", runner.note)
        time.sleep(powerlog.BOARD_SETTLE_S + .03)
        runner.tick()
        for i, args in enumerate([(1,80,11,[22,23]),(1,66,12,[23]),(1,66,None,[])]):
            check(len(desk.trace)==i+1 and runner.job and runner.job["waiting"], runner.note)
            runner.tick()
            check(len(desk.trace)==i+1, "unexpected_retry")
            append(p,receipt(*args))
            w.poll()
            time.sleep(decisions.QUIET+.005)
            runner.tick()
        check(runner.note.get("status")=="done" and runner.note.get("confirmed")==3, runner.note)
        check([(e["actor"],e["target"]) for e in desk.trace]==[(21,80),(22,66),(23,66)],desk.trace)
        return dict(**quartz_preview.test_drags(desk.trace), input_enabled=False, mode="synthetic_receipts", runner="v4.3 HybridRunner",
                    source="sample/plan.json", initial_gate=first_gate, trace=desk.trace,
                    synthetic_confirmations=runner.note["confirmed"], status=runner.note["status"],
                    parse_once_ms=round(parse_ms,3))


# Window-local x positions on the 1512-point Mac client. Hover-verified on
# the exposed area of every slot. Keep the shared curve for vertical position.
HAND_X = {
    8: (513, 570, 625, 672, 729, 779, 838, 912),
    9: (509, 558, 605, 652, 698, 747, 793, 845, 913),
    10: (504, 548, 591, 633, 676, 719, 764, 807, 850, 916),
}


def gestures(step, s):
    def point(i):
        # Validate contiguous positions and entity identity before indexing.
        x, y = mac_point(geometry.entity_point(s,i))
        entity = s.entities[i]
        if entity.zone == 'HAND' and entity.controller == s.local_player_id:
            row = HAND_X.get(len(s.hand()))
            if row:
                x = row[entity.zone_pos - 1]
        return x, y
    do=step['do']
    if do=='mulligan':
        xs=opening_check.CENTERS[step['total']]
        return [(xs[k-1],420) for k in step.get('toggle_slots',[])]+[(759,705)]
    if do=='choose':
        # Rewind is a pair of fixed controls beside the hero, in reversed log order.
        if tuple(s.entities[i].card_id for i in s.choices.entities)==('TIME_000ta','TIME_000tb'):
            return [(455,668) if step['slot']==1 else (273,668)]
        return [mac_point(geometry.choice_slot(step['slot'],step['total']))]
    if do=='end':
        return [mac_point(geometry.END_TURN)]
    src=mac_point(geometry.HERO_POWER) if do=='hero_power' else point(step['from_id'])
    dst=point(step['to_id']) if step.get('to_id') is not None else None
    if do=='use_ability':
        opt,index = decisions.ability_slot(s,step)
        slot = mac_point(geometry.choice_slot(index+1,len(opt.sub_options)))
        return [src,slot] + ([dst] if dst else [])
    if do=='attack_entity' and dst:
        return [src+dst]
    if do in ('hero_power','activate_location'):
        return [src,dst] if dst else [src]
    if do=='play_card':
        kind=s.entities[step['from_id']].card_type
        if kind not in ('MINION','LOCATION','WEAPON','SPELL','HERO'):
            raise ValueError('unknown_card_kind')
        if dst and kind=='MINION' and s.entities[step['from_id']].card_id=='TLC_600':
            victim=s.entities[step['to_id']]
            if victim.controller==s.local_player_id or victim.zone!='PLAY' or victim.card_type not in ('HERO','MINION'):
                raise ValueError('invalid_enemy')
            return [src+mac_point(geometry.play_drop(kind,s.ally_board())),dst]
        if dst and kind!='SPELL':
            raise ValueError('targeted_deployment_not_calibrated')
        drop=dst or mac_point(geometry.play_drop(kind,s.ally_board(),step.get('side','right')))
        return [src+drop]
    raise ValueError('unsupported_action')


def probe():
    p=subprocess.run([str(ROOT/'native'),'probe'],capture_output=True,text=True)
    if p.returncode:
        raise ValueError(p.stdout.strip() or "probe_failed")
    return json.loads(p.stdout)


# Thresholded "标准" title on the verified zhCN menu at 756 x 443.
# Compare only the two distinguishing glyphs. Unknown titles fail closed.
STANDARD_TITLE=(0xe209c,0x15e7dc,0x20e7e2,0x3ed834,0x36cef6,
                0x40aefe,0x76eabe,0x7eaef4,0x30318)


def standard_menu(pixels):
    if len(pixels)!=opening_check.W*opening_check.H*4:
        return False
    errors=0
    for y,expected in enumerate(STANDARD_TITLE,26):
        offset=4*(y*opening_check.W+256)
        row=sum((pixels[offset+4*i]<125)<<i for i in range(23))
        errors+=bin(row^expected).count('1')
    return errors<=5


class MacDesk:
    log_only=True
    def __init__(self, path, mode='practice'):
        self.game_type={'practice':'GT_VS_AI','ranked':'GT_RANKED'}[mode]
        self.required_format='FT_STANDARD' if mode=='ranked' else None
        self.match=None
        self.screen=self
        self.path=path
        self.hud=play_hud.configured()
        self.binding=probe()
        if path!=current(LOGS) or not path.is_file() or path.stat().st_birthtime+1 < self.binding['launch']:
            raise ValueError("no_current_session_log")
        self.last_probe=0
        self.opening_attempts=[]
        self.guard=None

    def bind_match(self, w):
        s=w.state
        if (self.match is not None or w.path!=self.path or not w.file_id or w.log_error
                or s.log_truncated or s.game_seq<1 or s.game_entity_id is None
                or s.phase=='victory' or s.game_type!=self.game_type):
            raise ValueError('active_match_required_for_selected_mode')
        if self.required_format and s.format_type!=self.required_format:
            raise ValueError('standard_ranked_required')
        self.match=(w.file_id,s.game_seq,s.incarnation)

    def same_match(self, w):
        s=w.state
        return (self.path==w.path and not w.log_error and not s.log_truncated
                and self.game_type==s.game_type
                and (not self.required_format or self.required_format==s.format_type)
                and self.match==(w.file_id,s.game_seq,s.incarnation))

    def focused(self):
        if getattr(self,'hud',None) and not self.hud.clear():return False
        if getattr(self,'hand_shadow',False) and not self.mouse_guard.clear():
            return False
        if self.path!=current(LOGS):
            return False
        if time.monotonic()-self.last_probe>.35:
            b=probe()
            if not b['ready'] or b['window']!=self.binding['window']:
                return False
            self.last_probe=time.monotonic()
        return True

    def send_v2(self, step, state):
        w=self.input_watcher
        k=decisions.key(w)
        w.poll()
        if getattr(self,'first_key',None) is not None and k!=self.first_key:
            raise harness.StaleBeforePress('first_decision_changed')
        if (state is not w.state or self.path!=current(LOGS) or k!=decisions.key(w)
            or state.turn!=self.turn or not self.same_match(w)):
            raise harness.StaleBeforePress("single_match_or_turn_guard")
        if not decisions.ready(w) and time.monotonic()-state.logic_at<decisions.QUIET:
            raise harness.DrawNotReady("options_settling")
        try:
            decisions.check(w,self.expect_guard or k,step)
            points=gestures(step,state)
        except ValueError as e:
            raise harness.StaleBeforePress(str(e)) from e
        if getattr(self,'hud',None):
            if not self.hud.clear():raise harness.StaleBeforePress('space_stop:no_input')
            self.hud.action(state,step,rules())
        args=[','.join(map(str,p)) for p in points]
        self.first_key=None
        if step['do']=='mulligan':
            attempt=dict(clock=state.opening_clock(),slots=step.get('toggle_slots',[]))
            self.opening_attempts.append(attempt)
            window=self.binding['window']
            def guard():
                w.poll()
                if (state is not w.state or k!=decisions.key(w) or self.path!=current(LOGS)
                    or not self.same_match(w) or not self.focused() or state.opening_wait):
                    raise RuntimeError('opening_state_changed')
                decisions.check(w,k,step)
            def invoke(batch):
                if self.guard and not self.attempted:self.guard.before(step,state)
                self.attempted=True
                return subprocess.run([str(ROOT/'native'),'--arm',window,'--mulligan',*batch],capture_output=True)
            try:
                opening_check.run_checked(window,step,args,attempt,guard,invoke)
            except (ValueError, RuntimeError, OSError) as exc:
                if not self.attempted:
                    raise harness.StaleBeforePress(str(exc)) from exc
                raise
            return
        if step['do']=='play_card' and step['from_id'] in getattr(self,'powered_at_plan',()):
            if state.entities[step['from_id']].tags.get('POWERED_UP')!=1:
                raise harness.StaleBeforePress('hand_condition_changed:no_input')
        if step['do']=='play_card' and hasattr(self, 'hand_attempts'):
            hand=state.hand()
            self.hand_attempts.append(dict(entity=step['from_id'],slot=state.entities[step['from_id']].zone_pos,
                                           total=len(hand),source=points[0][:2],options=state.options_id))
        if step['do']=='play_card' and getattr(self,'hand_shadow',False):
            if not (state.game_type=='GT_VS_AI' or
                    (state.game_type=='GT_RANKED' and state.format_type=='FT_STANDARD'
                     and self.required_format=='FT_STANDARD')):
                raise harness.StaleBeforePress('hand_probe_mode_mismatch:no_input')
            row=self.hand_attempts[-1]
            window=self.binding['window']
            positions=HAND_X.get(len(hand)) or [
                mac_point(geometry.hand_slot(i+1,len(hand)))[0] for i in range(len(hand))]
            xs=[x-hand_probe.LEFT for x in positions]
            frozen=hand_probe.signature(state)
            row['anchor']=state.hand_anchor(step['from_id'])
            initial=hand_probe.observe(window,row,xs,None)
            def verify():
                if not self.mouse_guard.clear():
                    raise harness.StaleBeforePress('space_stop:no_input' if self.hud else 'mouse_takeover:no_input')
                w.poll()
                if (state is not w.state or not self.same_match(w) or self.path!=current(LOGS)
                        or frozen!=hand_probe.signature(state) or state.draw_wait or state.board_wait(step)
                        or (state.visual_synced and not state.visual_ready)):
                    raise harness.StaleBeforePress('changed_hand_before_press:no_input')
                try:
                    decisions.check(w,k,step)
                except ValueError as exc:
                    raise harness.StaleBeforePress(str(exc)+':no_input') from exc
            verify()
            hand_probe.observe(window,row,xs,initial)
            with subprocess.Popen([str(ROOT/'native'),'--arm',window,'--hand-shadow',*args],
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
                if not select.select([proc.stdout],[],[],1)[0] or proc.stdout.readline()!=b'hover\n':
                    raise harness.StaleBeforePress('no_hover:no_input')
                start=time.monotonic()
                # Observe inside the existing 84 ms hover. Native still enforces the full dwell.
                time.sleep(.055)
                hand_probe.measure_hover(window,row,xs,self.focused)
                row['sample_ms']=round(1000*(time.monotonic()-start),1)
                verify()
                row['before_down']=state.hand_anchor(step['from_id'])
                if self.guard:self.guard.before(step,state)
                self.attempted=True
                stamps,_=proc.communicate(b'Y')
                if proc.returncode in (8,11):
                    self.attempted=False
                    raise harness.StaleBeforePress('native_preflight_failed:no_input')
                if proc.returncode:
                    raise RuntimeError('native_aborted_no_retry:'+str(proc.returncode))
                row['down_at']=float(stamps.split()[0])
            return
        if self.guard:self.guard.before(step,state)
        self.attempted=True
        p=subprocess.run([str(ROOT/'native'),'--arm',self.binding['window'],*args],capture_output=True)
        if p.returncode == 4 or (len(args)==1 and p.returncode in (5, 7, 8)):
            # For one gesture these exit paths precede the first mouse-down.
            self.attempted=False
            raise harness.StaleBeforePress('native_preflight_failed:no_input')
        if p.returncode:
            raise RuntimeError('native_aborted_no_retry:'+str(p.returncode))


def validate(plan):
    steps=plan.get('steps')
    if plan.get('v')!=2 or not isinstance(steps,list) or not 1<=len(steps)<=12:
        raise ValueError("need_v2_steps")
    fields={'use_ability':('from_id','ability_id','to_id'),'attack_entity':('from_id','to_id'),'play_card':('from_id','to_id','side'),
            'hero_power':('to_id',),'activate_location':('from_id','to_id'),'end':(),
            'choose':('slot','total','entity_id','gift_ticket'),'mulligan':('toggle_slots','total','confirm')}
    for i,step in enumerate(steps):
        do=step.get('do') if isinstance(step,dict) else None
        if not isinstance(do,str) or do not in fields or set(step)-set(fields[do])-{'do'}:
            raise ValueError("bad_step")
        if do in ('choose','mulligan') and len(steps)>1 or do=='end' and i<len(steps)-1:
            raise ValueError("invalid_sequence")
        if step.get('side','right') not in ('left','right','center'):
            raise ValueError("bad_side")
        if do=='use_ability' and (len(steps)!=1 or 'from_id' not in step or 'ability_id' not in step):
            raise ValueError('ability_requires_one_actor_and_skill')
        if any(type(step[k])!=int or step[k]<=0 for k in ('from_id','to_id','entity_id','ability_id','slot','total') if k in step):
            raise ValueError('bad_entity_or_slot')
        if do in ('attack_entity','play_card','activate_location') and 'from_id' not in step:
            raise ValueError('missing_actor')
        if do=='attack_entity' and 'to_id' not in step:
            raise ValueError('missing_target')
    return steps


def batch_review(initial):
    """Report changed premises. Only the caller chooses attacks or passes."""
    allies = {e.id:e.card_id for e in initial.ally_board()}
    enemies = {e.id:e.card_id for e in initial.enemy_board()}

    def review(state, step):
        changed = [e.id for e in state.enemy_board() if enemies.get(e.id) != e.card_id]
        changed += [e.id for e in state.ally_board()
                    if e.id in allies and allies[e.id] != e.card_id]
        if changed:
            return dict(reason='board_changed', entities=changed)
        if step['do']=='end':
            attacks = [dict(actor=e.id, targets=list(o.targets))
                       for e,o in state.legal_attackers()]
            if attacks:
                return dict(reason='attacks_available', attacks=attacks)
        return None

    return review


def dispatch(r, data):
    steps=validate(data)
    w=r.watcher
    w.poll()
    facts=snapshot(w)
    ticket=facts.get('ticket')
    if not ticket or ticket!=data.get('ticket') or r.last_ticket==ticket:
        raise ValueError('stale_or_missing_ticket')
    if not r.desk.focused():
        raise ValueError('focus_or_window_changed')
    hud=getattr(r.desk,'hud',None)
    if hud:
        hud.state(w.state)
        hud.show(message=f'已提交 {len(steps)} 步')
    r.desk.turn=w.state.turn
    expect=decisions.key(w)
    decisions.check(w,expect,steps[0])
    gestures(steps[0],w.state)
    r.desk.first_key=expect
    r.desk.attempted=False
    r.desk.hand_attempts=[]
    r.desk.powered_at_plan={row['id'] for row in facts.get('hand',[]) if row.get('powered_up')}
    plan=dict(steps=steps, review=batch_review(w.state))
    if len(steps)==1:
        r.offered=(expect,time.monotonic(),time.monotonic())
        plan['expect']=expect
    started=time.monotonic()
    r.start(plan,ticket)
    while r.job:
        r.tick()
        if r.job and r.note.get('reason')=='late_receipt_wait_no_input':
            # Release the command channel at the existing first deadline.
            # The runner still checks delayed submissions in idle ticks, but
            # cannot continue the old batch or repeat a gesture.
            r.halt('no_log_confirmation')
        if r.job:
            time.sleep(.025)
    if r.desk.attempted:
        r.last_ticket=ticket
    extra={'hand_attempts':r.desk.hand_attempts} if r.desk.hand_attempts else {}
    if steps[0]['do']=='mulligan':
        extra['opening_attempts']=r.desk.opening_attempts
    result=dict(r.note,receipts=r.receipts,unconfirmed=bool(r.uncertain_match),
                attempted=r.desk.attempted,**extra)
    if hud:
        msg = f'✓ 已确认 {len(r.receipts)} 步' if result['status']=='done' else '暂停核对 · '+str(result.get('reason','回执'))
        if result['status']=='replan_needed':
            msg = {'attacks_available':'仍可攻击 · 复核后再结束',
                   'board_changed':'场面变化 · 重新决策'}.get(result.get('reason'),msg)
        hud.show(message=msg)
    if r.desk.guard:
        if not r.uncertain_match:r.desk.guard.clear()
        r.desk.guard.report(dict(result,gate_ms=r.timing.get('gate_ms',{})),
                            r.desk.turn,steps,time.monotonic()-started)
    return result


def emit(obj):
    print(json.dumps(obj,ensure_ascii=False,separators=(',',':')),flush=True)


def restore_opening_clock(s):
    # Only the initial replay of a live, bound client uses the log clock.
    if s.phase!='mulligan' or not s.local_player_id:
        return
    player=s.players.get(s.local_player_id)
    age=s.opening_clock()['opening_elapsed_s']
    if not player or age is None or not 0<=age<=90:
        return
    for k in (player.name,str(player.entity_id)):
        if k in s._opening_input_at:
            s._opening_input_at[k]=min(s._opening_input_at[k],time.monotonic()-max(0,age-.001))
            break


def observation(w, runner, request):
    preview = request.get('op') == 'log_state' and request.get('preview') is True
    report = snapshot(w, preview=preview)
    if runner.uncertain_match and report['status'] != 'finished':
        report.pop('ticket', None)
        report.update(status='input_blocked', reason='previous_input_unconfirmed:no_replay')
    return dict(report, runner=runner.note, unconfirmed=bool(runner.uncertain_match))


def serve(mode, hand_shadow=False):
    path=current(LOGS)
    if hand_shadow and mode not in ('practice','ranked'):
        raise ValueError('invalid_hand_shadow_mode')
    require_rules()
    desk=MacDesk(path,mode)
    desk.hand_shadow=hand_shadow
    if hand_shadow:desk.mouse_guard=desk.hud or hand_probe.MouseGuard()
    w=powerlog.PowerLogWatcher(path)
    w.poll()
    desk.bind_match(w)
    restore_opening_clock(w.state)
    desk.guard=InputGuard(path,w.file_id,w.state.game_seq)
    r=harness.HybridRunner(desk,w,dry=False)
    r.last_ticket=None
    emit(dict(status='listening',mode=mode,hand_shadow=hand_shadow,format_type=w.state.format_type,game=w.state.game_seq,window=desk.binding['window'],journal=str(desk.guard.events)))
    buf=b''
    def update_panel():
        if desk.hud:
            if desk.hud.clear():desk.hud.state(w.state)
            else:desk.hud.show(status='已停手  ·  等待明确恢复')
    while path==current(LOGS):
        r.tick()
        update_panel()
        if not r.uncertain_match and not r.job:desk.guard.clear()
        if not desk.same_match(w):break
        if b'\n' not in buf:
            if not select.select([sys.stdin],[],[],.025)[0]:
                continue
            part=os.read(sys.stdin.fileno(),65536)
            if not part:return
            buf+=part
            if len(buf)>262144:raise ValueError('oversize_request')
            if b'\n' not in buf:continue
        line,buf=buf.split(b'\n',1)
        try:
            data=json.loads(line)
            if not isinstance(data,dict):raise ValueError('object_required')
            if data.get('op')=='quit':return
            if data.get('op') in ('log_state','wait_state'):
                limit=time.monotonic()+min(30,max(0,float(data.get('seconds',15))))
                while True:
                    r.tick()
                    if not desk.same_match(w):return emit(dict(status="session_changed"))
                    update_panel()
                    if desk.hud and not desk.hud.clear() and data['op']=='wait_state':
                        report=dict(status='input_blocked',reason='space_stop_or_overlay_lost')
                        break
                    report=observation(w,r,data)
                    if (data['op']=='log_state' or report['status']=='finished' or
                        report.get('ticket') and report['ticket']!=r.last_ticket or
                        time.monotonic()>=limit or path!=current(LOGS) or r.uncertain_match):
                        break
                    time.sleep(.025)
                emit(report)
            elif data.get('op')=='plan':
                result=dispatch(r,data)
                emit(result)
                if result.get("status")=="done" and data["steps"][-1]["do"]!="end":
                    until=time.monotonic()+1.8
                    while time.monotonic()<until:
                        r.tick()
                        if decisions.ready(w) and snapshot(w).get("ticket")!=r.last_ticket:break
                        time.sleep(.025)
                    if not desk.same_match(w):return emit(dict(status="session_changed"))
                    emit(snapshot(w))
            else:raise ValueError('unknown_request')
        except (KeyError,TypeError,ValueError,OSError,RuntimeError) as e:
            if r.job:r.halt('command_error')
            emit(dict(status='rejected',reason=str(e)))
    emit(dict(status='session_changed'))


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('command',choices=['replay','status','watch','serve','probe','preflight','checkpoint'])
    ap.add_argument('--mode',choices=['practice','ranked'],default='practice')
    ap.add_argument('--arm',action='store_true')
    ap.add_argument('--hand-shadow',action='store_true',help='observe hand anchors in practice or standard ranked')
    ap.add_argument("--logs",type=Path,default=LOGS)
    args=ap.parse_args()
    try:
        if args.command=='serve':
            if not args.arm or args.logs!=LOGS:ap.error('serve requires --arm and the default live log path')
            serve(args.mode,args.hand_shadow)
        elif args.command=='replay':emit(replay())
        elif args.command=='checkpoint':
            w=powerlog.PowerLogWatcher(current(args.logs))
            w.poll()
            emit(read_checkpoint(w))
        elif args.command=='preflight':
            require_rules()
            p=probe()
            path=current(LOGS)
            config=LOGS.parent/'client.config'
            configured=config.is_file() and 'FileSizeLimit.Int=-1' in config.read_text().splitlines()
            report=preflight(path,p['launch'],configured=configured)
            if report['ready'] and path.is_file():
                w=powerlog.PowerLogWatcher(path)
                w.poll()
                s=w.state
                report['count']=s.game_seq
                if w.log_error or s.log_truncated or s.identity_conflict or (s.game_seq and s.phase!='victory'):
                    report.update(ready=False,reason='unfinished_or_unreadable_log')
            if not p['ready']:report.update(ready=False,reason='window_not_ready')
            if report['ready'] and args.mode=='ranked':
                try:
                    matched=standard_menu(opening_check.frame(p['window']))
                except (RuntimeError,ValueError,OSError):
                    matched=False
                if matched:
                    report.update(menu='FT_STANDARD')
                else:
                    report.update(ready=False,reason='standard_menu_not_verified')
            emit(dict(report,path=str(path),window=p['window'],configured=configured))
        elif args.command=='probe':emit(probe())
        else:watch(args.logs,args.command=='watch')
    except (ValueError,OSError) as e:
        emit(dict(status='unavailable',reason=str(e)))
        sys.exit(1)
