# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""GameState for logic; PowerTaskList for presentation gates only."""
from __future__ import annotations
import os
import re
from card_tracker import CardTracker
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Render safety only, not a game-rule delay. Start after the final slot task.
BOARD_SETTLE_S = 0.75
DRAW_SETTLE_S = 3.0
OPENING_SPREAD_S = 21.0  # after the local client presentation INPUT, not GameState INPUT

_TRUNC_MARKER = 'Truncating log, which has reached the size limit'
_TRUNC_BYTES = b'Truncating log, which has reached the size limit'

_BRACKET_RE = re.compile(r'\[(.*)\]$')
_ID_RE = re.compile(r'\b(?:id|ID)=(\d+)\b')
_PLAYER_ATTR_RE = re.compile(r'\bplayer=(\d+)\b')
_CARD_ID_ATTR_RE = re.compile(r'\bcardId=([^\s\]]+)')
_ZONE_ATTR_RE = re.compile(r'\bzone=([^\s\]]+)')
_ZPOS_ATTR_RE = re.compile(r'\bzonePos=(\d+)')
_NAME_ATTR_RE = re.compile(r'entityName=(.*?)\s+id=\d+')
_LINE_RE = re.compile(r'^[DIWE]\s+\d{2}:\d{2}:\d{2}\.\d+\s+GameState\.(\w+)\(\)\s+-\s?(.*)$')
_PTL_GAME_TAG_RE = re.compile(
    r'^[DIWE]\s+\d{2}:\d{2}:\d{2}\.\d+\s+PowerTaskList\.DebugPrintPower\(\)\s+-\s+TAG_CHANGE\s+Entity=GameEntity\s+tag=(TURN|STEP)\s+value=(\S+)'
)
_PTL_OPT_PLAYED_RE = re.compile(
    r'^[DIWE]\s+\d{2}:\d{2}:\d{2}\.\d+\s+PowerTaskList\.DebugPrintPower\(\)\s+-\s+TAG_CHANGE\s+Entity=(.+?)\s+tag=NUM_OPTIONS_PLAYED_THIS_TURN\s+value=(\d+)'
)
# Exact protocol boundary; the animation logger repeats CREATE_GAME later.
_GAME_START = re.compile(rb'^[DIWE][ \t]+\d{2}:\d{2}:\d{2}\.\d+[ \t]+GameState\.DebugPrintPower\(\)[ \t]+-[ \t]*CREATE_GAME[ \t]*\r?$', re.M)
_ANON = 'UNKNOWN HUMAN PLAYER'
_OPT_RE = re.compile(r'^option\s+(\d+)\s+type=(\w+)\s+mainEntity=(.*?)\s+error=(\w+)(?:\s+errorParam=(.*))?$')
_SUBOPT_RE = re.compile(r'^subOption\s+(\d+)\s+(?:entity=)?(.*?)\s+error=(\w+)(?:\s+errorParam=(.*))?$')
_TARGET_RE = re.compile(r'^target\s+(\d+)\s+(?:entity=)?(.*?)\s+error=(\w+)(?:\s+errorParam=(.*))?$')
_CHOICE_HDR_RE = re.compile(r'^id=(\d+)\s+Player=(.+?)(?:\s+TaskList=\d*)?\s+ChoiceType=(\w+)\s+CountMin=(\d+)\s+CountMax=(\d+)')
_CHOICE_ENT_RE = re.compile(r'^Entities\[(\d+)\]=(.+)$')
_TAG_CHANGE_RE = re.compile(r'^TAG_CHANGE\s+Entity=(.+?)\s+tag=(\w+)\s+value=(\S+)')
_TAG_LINE_RE = re.compile(r'^tag=(\w+)\s+value=(\S+)')
_FULL_ENTITY_RE = re.compile(r'^FULL_ENTITY\s+-\s+(Creating|Updating)\s+(.*?)(?:\s+CardID=(\S*))?$')
_SHOW_OR_CHANGE_RE = re.compile(r'^(SHOW_ENTITY|CHANGE_ENTITY)\s+-\s+Updating\s+Entity=(.*?)(?:\s+CardID=(\S*))?$')
_HIDE_ENTITY_RE = re.compile(r'^HIDE_ENTITY\s+-\s+Entity=(.*?)\s+tag=(\w+)\s+value=(\S+)')
_PLAYER_HDR_RE = re.compile(r'^Player\s+EntityID=(\d+)\s+PlayerID=(\d+)\b(?:\s+GameAccountId=\[hi=(\d+)\s+lo=(\d+)\])?')
_DEBUG_GAME_PLAYER_RE = re.compile(r'PlayerID=(\d+),\s*PlayerName=(.+)$')

_INT_TAGS = {
    'POWERED_UP',
    'ZONE_POSITION', 'CONTROLLER', 'ATK', 'HEALTH', 'DAMAGE', 'ARMOR', 'COST',
    'RESOURCES', 'RESOURCES_USED', 'TEMP_RESOURCES', 'EXHAUSTED',
    'NUM_ATTACKS_THIS_TURN', 'WINDFURY', 'MEGA_WINDFURY', 'CANT_ATTACK',
    'CANT_ATTACK_HERO', 'FROZEN', 'TAUNT', 'DIVINE_SHIELD', 'STEALTH',
    'POISONOUS', 'LIFESTEAL', 'RUSH', 'CHARGE', 'REBORN', 'IMMUNE',
    'DORMANT', 'CANT_BE_TARGETED_BY_SPELLS', 'CANT_BE_TARGETED_BY_HERO_POWERS',
    'TURN', 'CURRENT_PLAYER', 'HERO_ENTITY', 'LOCATION_COOLDOWN',
    'DURABILITY', 'ENTITY_ID', 'PLAYER_ID', 'NUM_TURNS_IN_PLAY',
    'NUM_OPTIONS_PLAYED_THIS_TURN',
}


def discover_latest_power_log(hint: str | Path | None = None) -> Path | None:
    if hint and str(hint) != 'auto':
        hp = Path(hint)
        if hp.is_file():
            return hp
        if hp.is_dir():
            logs = sorted(hp.glob('Hearthstone_*/Power.log'), key=lambda p: p.stat().st_mtime_ns, reverse=True)
            if logs:
                return logs[0]
            direct = hp / 'Power.log'
            if direct.is_file():
                return direct
        return None
    env_path = os.environ.get('HS_LOG_PATH')
    if env_path and Path(env_path).is_file():
        return Path(env_path)
    ldir = Path(os.environ.get('HS_LOGS_DIR') or '/Applications/Hearthstone/Logs')
    if not ldir.is_dir():
        return None
    logs = list(ldir.glob('Hearthstone_*/Power.log'))
    direct = ldir / 'Power.log'
    if direct.is_file():
        logs.append(direct)
    if not logs:
        return None
    return max(logs, key=lambda p: (p.stat().st_mtime_ns, str(p)))


@dataclass
class Entity:
    id: int
    card_id: str = ''
    name: str = ''
    tags: dict[str, Any] = field(default_factory=dict)

    @property
    def zone(self) -> str:
        return str(self.tags.get('ZONE', ''))

    @property
    def zone_pos(self) -> int:
        return int(self.tags.get('ZONE_POSITION', 0) or 0)

    @property
    def controller(self) -> int:
        return int(self.tags.get('CONTROLLER', 0) or 0)

    @property
    def card_type(self) -> str:
        return str(self.tags.get('CARDTYPE', ''))

    @property
    def atk(self) -> int:
        return int(self.tags.get('ATK', 0) or 0)

    @property
    def health(self) -> int:
        return int(self.tags.get('HEALTH', 0) or 0)

    @property
    def damage(self) -> int:
        return int(self.tags.get('DAMAGE', 0) or 0)

    @property
    def remaining_hp(self) -> int:
        return max(0, self.health - self.damage)

    @property
    def armor(self) -> int:
        return int(self.tags.get('ARMOR', 0) or 0)

    @property
    def effective_hp(self) -> int:
        return self.remaining_hp + self.armor

    @property
    def cost(self) -> int:
        return int(self.tags.get('COST', 0) or 0)

    def has(self, tag: str) -> bool:
        return bool(self.tags.get(tag, 0))

    @property
    def max_attacks(self) -> int:
        if self.has('MEGA_WINDFURY'):
            return 4
        if self.has('WINDFURY'):
            return 2
        return 1


@dataclass
class PlayerInfo:
    entity_id: int
    player_id: int
    name: str = ''
    account_id: tuple[int, int] | None = None


@dataclass
class LegalOption:
    index: int
    opt_type: str  # END_TURN | POWER
    main_entity: int | None
    targets: list[int] = field(default_factory=list)
    sub_options: list[tuple[int, int, list[int]]] = field(default_factory=list)
    sub_count: int = 0


@dataclass
class ChoiceState:
    id: int
    player_name: str
    choice_type: str
    count_min: int
    count_max: int
    entities: list[int] = field(default_factory=list)
    contiguous: bool = True


@dataclass
class MulliganProof:
    """Monotonic evidence, scoped to one local SendChoices; never inferred from final hand."""
    choice: tuple[int, int]
    serial: int
    player: int
    kept: set[int] = field(default_factory=set)
    returned: set[int] = field(default_factory=set)
    closed: bool = False

    def facts(self):
        return dict(choice=list(self.choice), serial=self.serial, player=self.player,
                    kept=sorted(self.kept), returned_to_deck=sorted(self.returned), closed=self.closed)


class PowerLogState:
    """In-memory game state reconstructed strictly from GameState lines in Power.log."""

    def __init__(self):
        self.reset(keep_seq=False)

    def reset(self, keep_seq: bool = True):
        seq = getattr(self, 'game_seq', 0) + 1 if keep_seq else 0
        from uuid import uuid4
        self.incarnation = uuid4().hex
        self.block_depth = 0
        self.rewind_play = None
        self._hero_atk_pending = {}
        self.logic_revision = 0
        self.logic_at = time.monotonic()
        self.game_seq: int = seq
        self.version: int = getattr(self, 'version', 0) + 1
        self.entities: dict[int, Entity] = {}
        self.tracker = CardTracker()
        self.game_type = self.format_type = None
        self.players: dict[int, PlayerInfo] = {}
        self.name_to_pid: dict[str, int] = {}
        self.game_entity_id: int | None = None
        self.local_player_id: int | None = None
        self.identity_source: str | None = None
        self.identity_conflict = False
        self._declared_names: dict[int, str] = {}
        self._choice_stream: ChoiceState | None = None
        self._prompts: dict[int, ChoiceState] = {}
        self.options_id: int = 0
        self.options_stale: bool = False
        self.last_submission = None
        self.last_sub_option = None
        self.submit_serial = 0
        self.last_choice_submission = None
        self.last_choice_entity = None  # (send serial, prompt key, entity) for single-pick receipts
        self.mulligan_proof: MulliganProof | None = None
        self.choice_submit_serial = 0
        self.options: list[LegalOption] = []
        self.choices: ChoiceState | None = None
        self._cur_entity: int | None = None
        self._cur_option: LegalOption | None = None
        self._cur_sub_targets: list[int] | None = None
        self._in_options: bool = False
        self.log_truncated: bool = False
        self.log_truncation_source: str | None = None
        self.log_size_bytes: int = 0
        self._opening_input_stamp = {}
        self._opening_input_at: dict[str, float] = {}
        self.choice_begun = {}
        self._choice_source = {}
        self._draw_server = {}
        self._draw_done = {}
        # PTL-only mirror: never infer a completed animation from GameState.
        self._visual_zones = {}
        self._visual_controllers = {}
        self._ptl_board_ref = None
        self._board_slots = {}    # entity -> (controller, slot, task)
        self._board_pending = {}  # task -> affected rows, including departures
        self._board_ended = {}
        self._board_until = {}
        self._hand_tasks = {}  # entity -> (current HAND position, last PTL task)
        self._hand_finished = {}
        self._draw_tasks = {}
        self._draw_task = None
        self._draw_settle = {}
        self._ptl_game_snapshot = False
        self.visual_synced: bool = False
        self.visual_turn: int = 0
        self.visual_step: str = ''
        self._ptl_options_by_pid: dict[int, int] = {}

    def _bump(self):
        self.version += 1

    def _parse_entity_ref(self, raw: str) -> int | None:
        raw = raw.strip()
        if not raw:
            return None
        if raw.isdigit():
            return int(raw)
        if raw == 'GameEntity':
            return self.game_entity_id
        if raw in self.name_to_pid:
            return self.players[self.name_to_pid[raw]].entity_id
        m = _ID_RE.search(raw)
        if m:
            eid = int(m.group(1))
            ent = self.entities.setdefault(eid, Entity(id=eid))
            if not ent.name:
                nm = _NAME_ATTR_RE.search(raw)
                if nm:
                    ent.name = nm.group(1)
            cm = _CARD_ID_ATTR_RE.search(raw)
            if cm and cm.group(1) and not ent.card_id:
                ent.card_id = cm.group(1)
            # Descriptions can describe the state BEFORE this batch. Only fill missing metadata.
            zm = _ZONE_ATTR_RE.search(raw)
            if zm:
                ent.tags.setdefault('ZONE', zm.group(1))
            zpm = _ZPOS_ATTR_RE.search(raw)
            if zpm:
                ent.tags.setdefault('ZONE_POSITION', int(zpm.group(1)))
            pm = _PLAYER_ATTR_RE.search(raw)
            if pm:
                ent.tags.setdefault('CONTROLLER', int(pm.group(1)))
            return eid
        return None

    def _mulligan_edge(self, eid, raw, tag, value):
        proof=self.mulligan_proof
        if (tag!='ZONE' or value!='DECK' or not proof or proof.closed or self.identity_conflict
                or proof.player!=self.local_player_id):
            return
        ent=self.entities.get(eid)
        zone=_ZONE_ATTR_RE.search(raw)
        if ent and ent.controller==proof.player and (zone[1] if zone else ent.zone)=='HAND':
            proof.returned.add(eid)

    def _set_tag(self, eid: int | None, tag: str, val: str):
        if eid is None:
            return
        ent = self.entities.setdefault(eid, Entity(id=eid))
        parsed: Any = int(val) if tag in _INT_TAGS and val.lstrip('-').isdigit() else val
        proof = self.mulligan_proof
        if (proof and not proof.closed and self.local_player_id == proof.player
                and not self.identity_conflict):
            if (tag == 'MULLIGAN_STATE' and val == 'DONE'
                    and ent is self.player_entity(proof.player)):
                proof.closed = True
        ent.tags[tag] = parsed
        if tag == 'PLAYER_ID' and isinstance(parsed, int):
            self.players.setdefault(parsed, PlayerInfo(entity_id=eid, player_id=parsed))
        if tag == 'CARDTYPE' and val == 'GAME':
            self.game_entity_id = eid

    def _bind_local(self, pid: int | None, source: str):
        """Only client-specific evidence may bind a side. Never flip it mid-match."""
        if self.game_entity_id is None or pid not in self.players or pid not in (1, 2):
            return
        if self.local_player_id is None:
            self.local_player_id, self.identity_source = pid, source
        elif self.local_player_id != pid:
            self.identity_conflict = True
            self.choices = None

    def _roster_identity(self):
        # A two-player opening roster may name only this client and mask the other player,
        # or pair one real GameAccountId BattleTag against an AI seat with GameAccountId [hi=0 lo=0].
        names = self._declared_names
        if set(names) != {1, 2}:
            return
        if list(names.values()).count(_ANON) == 1:
            pid = next(i for i in names if names[i] != _ANON)
            if re.fullmatch(r'.+#\d+', names[pid]):
                self._bind_local(pid, 'opening_roster')
            return
        if all(i in self.players and self.players[i].account_id is not None for i in (1, 2)):
            ai_pids = [i for i in (1, 2) if self.players[i].account_id == (0, 0)]
            if len(ai_pids) == 1:
                apid = ai_pids[0]
                hpid = 3 - apid
                if re.fullmatch(r'.+#\d+', names[hpid]) and not re.fullmatch(r'.+#\d+', names[apid]):
                    self._bind_local(hpid, 'opening_ai_roster')

    def _prompt_owner(self, prompt: ChoiceState) -> int | None:
        if prompt.player_name == _ANON:
            return None
        return self.name_to_pid.get(prompt.player_name)

    def _observe_draw(self, line):
        # Server-side options often arrive seconds ahead of the render task list.
        if 'PowerTaskList.DebugDump() - ID=' in line:
            m = re.search(r'DebugDump\(\) - ID=(\d+)', line)
            self._ptl_board_ref = None
            if m: self._draw_task = int(m[1])
        elif 'PowerProcessor.EndCurrentTaskList()' in line:
            m = re.search(r'm_currentTaskList=(\d+)', line)
            if not m: return
            task = int(m[1])
            for key, expected_task in list(self._hero_atk_pending.items()):
                if expected_task == task:
                    del self._hero_atk_pending[key]
                    self._bump()
            if any(t == task for _, t in self._hand_tasks.values()):
                self._hand_finished[task] = time.monotonic()
            rows = self._board_pending.pop(task, ())
            if rows:
                now = self._board_ended[task] = time.monotonic()
                for pid in rows:
                    self._board_until[pid] = now + BOARD_SETTLE_S
                self._bump()
            for pid, key in self._draw_tasks.pop(task, {}).items():
                self._draw_done[pid] = max(key, self._draw_done.get(pid, (-1, 0)))
                self._draw_settle[pid] = time.monotonic() + DRAW_SETTLE_S
            if self._draw_task == task: self._draw_task = None
        elif ' tag=ATK value=' in line and 'PowerTaskList.DebugPrintPower() - ' in line:
            field = line.split('PowerTaskList.DebugPrintPower() - ', 1)[1].strip()
            change = _TAG_CHANGE_RE.match(field)
            if change and self._draw_task is not None:
                ref, _, value = change.groups()
                match = _ID_RE.search(ref)
                actor = int(match[1]) if match else (int(ref) if ref.isdigit() else None)
                key = (self.turn, actor, value)
                if key in self._hero_atk_pending and self._hero_atk_pending[key] is None:
                    self._hero_atk_pending[key] = self._draw_task
        elif 'tag=NUM_CARDS_DRAWN_THIS_TURN value=' in line:
            m = re.search(r'(GameState|PowerTaskList)\.DebugPrintPower\(\) -\s+TAG_CHANGE Entity=(.*?) tag=NUM_CARDS_DRAWN_THIS_TURN value=(\d+)', line)
            if not m or int(m[3]) == 0: return
            pid = self.name_to_pid.get(m[2])
            if pid is None and m[2].isdigit():
                pid = next((p.player_id for p in self.players.values() if p.entity_id == int(m[2])),None)
            if pid is None: return
            if m[1] == 'GameState':
                self._draw_server[pid] = (self.turn,int(m[3]))
            elif self._draw_task is not None:
                self._draw_tasks.setdefault(self._draw_task,{})[pid] = (self.visual_turn,int(m[3]))

    @property
    def draw_wait(self):
        pid=self.local_player_id
        if not pid: return None
        expected=self._draw_server.get(pid)
        if any(pid in group for group in self._draw_tasks.values()):
            return 'draw_task_in_progress'
        if expected and expected[0]==self.turn and self._draw_done.get(pid,(-1,0))<expected:
            return 'await_draw_task_end'
        if self._draw_settle.get(pid,0)>time.monotonic():
            return 'hand_settling'
        return None

    def _observe_board(self, field):
        """Track client row changes, including summons with no separate slot tag."""
        if field.startswith('tag='):
            if not self._ptl_board_ref: return False
            m = _TAG_LINE_RE.match(field)
            if not m: return False
            ref, (tag, value) = self._ptl_board_ref, m.groups()
        else:
            self._ptl_board_ref = None
            if field.startswith(('SHOW_ENTITY','CHANGE_ENTITY','FULL_ENTITY')):
                m = _FULL_ENTITY_RE.match(field) or _SHOW_OR_CHANGE_RE.match(field)
                if not m: return False
                ref = self._ptl_board_ref = m[2]
                # Only FULL_ENTITY describes a new slot. SHOW_ENTITY may say
                # HAND until the following tag=ZONE value=PLAY.
                z, pos = _ZONE_ATTR_RE.search(ref), _ZPOS_ATTR_RE.search(ref)
                if not (field.startswith('FULL_ENTITY') and z and z[1]=='PLAY'
                        and pos and int(pos[1])): return False
                tag, value = 'ZONE_POSITION', pos[1]
            else:
                if ' tag=ZONE' not in field and ' tag=CONTROLLER ' not in field: return False
                match = _TAG_CHANGE_RE.match(field) or _HIDE_ENTITY_RE.match(field)
                if not match: return False
                ref, tag, value = match.groups()
        if tag not in ('ZONE','ZONE_POSITION','CONTROLLER'): return False
        m = _ID_RE.search(ref)
        eid = int(m[1]) if m else (int(ref) if ref.isdigit() else None)
        if not eid: return False
        # Keep hand evidence independent of board layout and logical state.
        if tag == 'ZONE':
            if value == 'HAND':
                self._hand_tasks[eid] = (0, self._draw_task)
            else:
                self._hand_tasks.pop(eid, None)
        elif tag == 'ZONE_POSITION' and eid in self._hand_tasks and value.isdigit():
            self._hand_tasks[eid] = (int(value), self._draw_task)
        prior = self._board_slots.get(eid)
        if tag == 'ZONE':
            self._visual_zones[eid] = value
            if not prior or value == 'PLAY': return False
            slot = 0
        elif tag == 'CONTROLLER' and value.isdigit():
            self._visual_controllers[eid] = int(value)
            if not prior or prior[0] == int(value): return False
            slot = prior[1]
        elif tag == 'ZONE_POSITION' and value.isdigit():
            z = _ZONE_ATTR_RE.search(ref)
            if field.startswith('FULL_ENTITY'):
                self._visual_zones[eid] = 'PLAY'
            zone = self._visual_zones.get(eid, z[1] if z else None)
            if not prior and zone != 'PLAY': return False
            slot = int(value)
            if not prior and not slot: return False
        else:
            return False
        player = _PLAYER_ATTR_RE.search(ref)
        pid = self._visual_controllers.get(eid) or (int(player[1]) if player else None)
        if not pid and prior: pid = prior[0]
        if not pid: return False
        # A missing task id intentionally cannot be released by another
        # task's completion. The runner will time out without pressing.
        task = self._draw_task
        rows = self._board_pending.setdefault(task, set())
        if prior: rows.add(prior[0])
        rows.add(pid)
        if slot:
            self._board_slots[eid] = (pid, slot, task)
        else:
            self._board_slots.pop(eid, None)
        self._bump()
        return True

    def hand_anchor(self, actor):
        hand = self.hand()
        rows = [(e.id, e.zone_pos, *self._hand_tasks.get(e.id, (0, None))) for e in hand]
        if not rows or [r[1] for r in rows] != list(range(1, len(rows)+1)):
            return dict(ready=False, reason='invalid_slots')
        pending = [eid for eid,pos,slot,t in rows if pos != slot or t not in self._hand_finished]
        task = next((t for eid,_,_,t in rows if eid == actor), None)
        ended = self._hand_finished.get(task)
        return dict(ready=not pending and ended is not None, pending=pending, task=task,
                    task_age_ms=None if ended is None else round(1000*(time.monotonic()-ended),1))

    def board_rows(self, step):
        """Only rows used by geometry.entity_point or a deployment point."""
        if step.get('do') not in ('attack_entity','activate_location','play_card','hero_power','use_ability'):
            return ()
        rows = set()
        for key in ('from_id', 'to_id'):
            e = self.entities.get(step.get(key))
            if not e or e.card_type not in ('MINION', 'LOCATION'): continue
            if e.zone == 'PLAY' or (key == 'from_id' and step['do'] == 'play_card'):
                rows.add(e.controller)
        return tuple(sorted(rows))

    def _row_wait(self, pid):
        board = self._board_for(pid)
        logical = {e.id:e.zone_pos for e in board}
        visual = {eid:slot for eid,(p,slot,_) in self._board_slots.items() if p == pid}
        if not pid or len(board) > 7 or logical != visual or sorted(logical.values()) != list(range(1,len(board)+1)):
            return 'await_board_position'
        if any(pid in rows for rows in self._board_pending.values()):
            return 'board_position_task'
        if time.monotonic() < self._board_until.get(pid,0):
            return 'board_settling'
        return None

    def board_wait(self, step):
        if step.get('do') == 'attack_entity':
            actor = self.entities.get(step.get('from_id'))
            if actor and (self.turn, actor.id, str(actor.atk)) in self._hero_atk_pending:
                return 'await_hero_attack_task'
        for pid in self.board_rows(step):
            reason = self._row_wait(pid)
            if reason: return reason
        return None

    def board_evidence(self, step):
        """Capture compact evidence only when a gate times out."""
        return [dict(controller=pid,
                     logical={e.id:e.zone_pos for e in self._board_for(pid)},
                     visual={eid:slot for eid,(p,slot,_) in self._board_slots.items() if p==pid},
                     tasks=[task for task,rows in self._board_pending.items() if pid in rows],
                     ready_at=self._board_until.get(pid))
                for pid in self.board_rows(step)]

    def attack_wait(self, eid):
        return self.board_wait(dict(do='attack_entity', from_id=eid))

    def attack_layout(self, eid):
        layout = self._board_slots.get(eid)
        if not layout: return None
        pid, slot, task = layout
        return dict(slot=slot,task=task,ended_at=self._board_ended.get(task),
                    row_ready_at=self._board_until.get(pid),settle_s=BOARD_SETTLE_S)

    def feed_line(self, line: str) -> bool:
        line = line.rstrip('\r\n')
        self._observe_draw(line)
        if 'ChoiceCardMgr.WaitThenShowChoices()' in line:
            m=re.search(r' - id=(\d+) (BEGIN|WAIT)\b',line)
            if m:
                pid=int(m[1])
                if m[2]=='BEGIN': self.choice_begun.setdefault(pid,time.monotonic())
                else: self.choice_begun.pop(pid,None)
                self._bump()
                return True
        if _TRUNC_MARKER in line:
            self.log_truncated = True
            self.log_truncation_source = 'Power.log'
            self._bump()
            return True
        m = _LINE_RE.match(line)
        if not m:
            mark = 'PowerTaskList.DebugPrintPower() - '
            if mark in line:
                field = line.split(mark,1)[1].strip()
                if self._observe_board(field):
                    self._ptl_game_snapshot = False
                    return True
                opening = re.fullmatch(r'TAG_CHANGE Entity=(.+?) tag=MULLIGAN_STATE value=(\w+)', field)
                if opening:
                    key, state = opening.groups()
                    if state == 'INPUT':
                        self._opening_input_at.setdefault(key, time.monotonic())
                        stamp=re.match(r'^[DIWE]\s+(\d{2}:\d{2}:\d{2}\.\d+)\s',line)
                        if stamp:self._opening_input_stamp.setdefault(key,stamp[1])
                    else:
                        self._opening_input_at.pop(key, None)
                        self._opening_input_stamp.pop(key,None)
                    self._bump()
                    return True
                if re.fullmatch(r'GameEntity EntityID=\d+', field):
                    self._ptl_game_snapshot = True
                elif not field.startswith('tag='):
                    self._ptl_game_snapshot = False
                elif self._ptl_game_snapshot:
                    item = re.fullmatch(r'tag=(TURN|STEP) value=(\w+)',field)
                    if item and item[1]=='TURN' and item[2].isdigit():
                        self.visual_turn=int(item[2]);self.visual_synced=True;self._bump();return True
                    if item and item[1]=='STEP':
                        self.visual_step=item[2];self.visual_synced=True;self._bump();return True
            pm = _PTL_GAME_TAG_RE.match(line)
            if pm:
                self.visual_synced = True
                tag, val = pm.group(1), pm.group(2)
                if tag == 'TURN' and val.isdigit():
                    self.visual_turn = int(val)
                    self._ptl_options_by_pid.clear()
                elif tag == 'STEP':
                    self.visual_step = val
                self._bump()
                return True
            om = _PTL_OPT_PLAYED_RE.match(line)
            if om:
                raw_ent = om.group(1).strip()
                pid = self.name_to_pid.get(raw_ent)
                if pid is None and raw_ent.isdigit():
                    eid = int(raw_ent)
                    pid = next((p.player_id for p in self.players.values() if p.entity_id == eid), None)
                if pid is not None:
                    self.visual_synced = True
                    self._ptl_options_by_pid[pid] = int(om.group(2))
                    self._bump()
                    return True
            return False
        func, payload = m.group(1), m.group(2)
        # A remote mulligan acknowledgement has no effect on our pending input.
        # Still consume it below to retire the remote prompt.
        remote_ack = False
        if func == 'DebugPrintEntitiesChosen' and self.choices and self.choices.choice_type == 'MULLIGAN':
            ack = re.match(r'\s*id=(\d+)\b', payload)
            if ack:
                remote_ack = int(ack[1]) != self.choices.id
                self._remote_ack = remote_ack
            elif re.match(r'\s*Entities\[',payload):
                remote_ack = getattr(self, '_remote_ack', False)
        else:
            self._remote_ack = False
        if not remote_ack and func in ('DebugPrintPower','DebugPrintOptions','DebugPrintEntityChoices','SendOption','SendChoices','DebugPrintEntitiesChosen','DebugPrintGame'):
            self.logic_at = time.monotonic()
            self.logic_revision += 1
        if func == 'DebugPrintPower':
            if payload.strip().startswith('BLOCK_START '): self.block_depth += 1
            elif payload.strip()=='BLOCK_END': self.block_depth=max(0,self.block_depth-1)
            self._in_options = False
            self._handle_power(payload)
            self._bump()
            return True
        if func == 'DebugPrintOptions':
            self._cur_entity = None
            self._handle_options(payload)
            self._bump()
            return True
        if func == 'DebugPrintEntityChoices':
            self._cur_entity = None
            self._in_options = False
            self._handle_choices(payload)
            self._bump()
            return True
        if func == 'SendOption':
            # Optional late binding in matches without a masked roster/own mulligan.
            # Observe an actual client submission, not merely the printed list of candidates.
            submitted = re.search(r'\bselectedOption=(\d+)\b', payload)
            selected_target = re.search(r'\bselectedTarget=(\d+)\b', payload)
            if submitted and selected_target:
                sub = re.search(r'\bselectedSubOption=(-?\d+)\b', payload)
                self.last_sub_option = int(sub[1]) if sub else None
                self.submit_serial += 1
                self.last_submission = (self.game_seq, self.options_id, int(submitted[1]), int(selected_target[1]))
            if self.local_player_id is None and submitted and not self.options_stale:
                records = [o for o in self.options if o.index == int(submitted[1]) and o.opt_type == 'POWER']
                if len(records) == 1:
                    actor = self.entities.get(records[0].main_entity)
                    if actor and actor.controller == self.current_player_id:
                        self._bind_local(actor.controller, 'client_send_option')
            self.options_stale = True
            self._bump()
            return True
        if func in ('SendChoices', 'DebugPrintEntitiesChosen'):
            if func == 'SendChoices' and self.last_choice_submission:
                chosen = re.match(r'\s*m_chosenEntities\[(\d+)\]=(.+)', payload)
                if chosen:
                    eid = self._parse_entity_ref(chosen[2])
                    if chosen[1] == '0':
                        self.last_choice_entity = (self.choice_submit_serial, self.last_choice_submission, eid)
                    proof = self.mulligan_proof
                    if proof and not proof.closed and proof.serial == self.choice_submit_serial and eid is not None:
                        proof.kept.add(eid)
            cm = re.match(r'\s*id=(\d+)\b', payload)
            if cm:
                if func == "SendChoices":
                    self.choice_submit_serial += 1
                    self.last_choice_submission = (self.game_seq, int(cm.group(1)))
                prompt = self._prompts.pop(int(cm.group(1)), None)
                if prompt is not None:
                    # Both sides receive server acknowledgements; only the client SEND proves ownership.
                    if func == 'SendChoices':
                        self._bind_local(self._prompt_owner(prompt), 'client_send_choices')
                    if self.choices is prompt:
                        self.choices = None
                    if self._choice_stream is prompt:
                        self._choice_stream = None
                if (func == 'SendChoices' and re.search(r'\bChoiceType=MULLIGAN\b', payload)
                        and self.local_player_id and not self.identity_conflict):
                    self.mulligan_proof = MulliganProof(self.last_choice_submission,
                                                       self.choice_submit_serial, self.local_player_id)
            self._bump()
            return True
        if func == 'DebugPrintGame':
            meta=re.fullmatch(r'(GameType|FormatType)=(\w+)',payload.strip())
            if meta:
                setattr(self, 'game_type' if meta[1]=='GameType' else 'format_type', meta[2])
                self._bump()
                return True
            pm = _DEBUG_GAME_PLAYER_RE.search(payload.strip())
            if pm:
                pid = int(pm.group(1))
                pname = pm.group(2).strip()
                if pid in self.players:
                    self.players[pid].name = pname
                self.name_to_pid[pname] = pid
                self._declared_names[pid] = pname
                self._roster_identity()
                self._bump()
                return True
        return False

    def _handle_power(self, payload: str):
        stripped = payload.strip()
        if not stripped:
            return
        if stripped == 'CREATE_GAME':
            self.reset(keep_seq=True)
            return
        if stripped.startswith('GameEntity '):
            m = re.search(r'EntityID=(\d+)', stripped)
            if m:
                eid = int(m.group(1))
                self.game_entity_id = eid
                self.entities.setdefault(eid, Entity(id=eid, tags={'CARDTYPE': 'GAME'}))
                self._cur_entity = eid
            return
        pm = _PLAYER_HDR_RE.match(stripped)
        if pm:
            eid, pid = int(pm.group(1)), int(pm.group(2))
            acct = (int(pm.group(3)), int(pm.group(4))) if pm.group(3) is not None else None
            self.entities.setdefault(eid, Entity(id=eid, tags={'PLAYER_ID': pid, 'CONTROLLER': pid}))
            self.players[pid] = PlayerInfo(entity_id=eid, player_id=pid, account_id=acct)
            self._cur_entity = eid
            return
        fe = _FULL_ENTITY_RE.match(stripped)
        if fe:
            ref_str, card_id = fe.group(2), (fe.group(3) or '').strip()
            eid = self._parse_entity_ref(ref_str)
            if eid is None:
                im = _ID_RE.search(ref_str)
                if im:
                    eid = int(im.group(1))
                    self.entities.setdefault(eid, Entity(id=eid))
            if eid is not None and card_id:
                self.entities[eid].card_id = card_id
            self._cur_entity = eid
            return
        sc = _SHOW_OR_CHANGE_RE.match(stripped)
        if sc:
            eid = self._parse_entity_ref(sc.group(2))
            card_id = (sc.group(3) or '').strip()
            if eid is not None and card_id:
                self.entities[eid].card_id = card_id
                if sc[1]=='SHOW_ENTITY':self.tracker.reveal(eid,card_id)
                else:self.tracker.mutated.add(eid)
            self._cur_entity = eid
            return
        he = _HIDE_ENTITY_RE.match(stripped)
        if he:
            eid = self._parse_entity_ref(he.group(1))
            if eid is not None:
                self._mulligan_edge(eid, *he.groups())
                self.entities[eid].card_id = ''
                self._set_tag(eid, he.group(2), he.group(3))
            self._cur_entity = None
            return
        tc = _TAG_CHANGE_RE.match(stripped)
        if tc:
            self._cur_entity = None
            raw_ent, tag, val = tc.group(1), tc.group(2), tc.group(3)
            eid = self._parse_entity_ref(raw_ent)
            if eid is None and tag in ('CURRENT_PLAYER', 'RESOURCES', 'HERO_ENTITY', 'PLAYSTATE', 'MULLIGAN_STATE'):
                # Bind a revealed opponent BattleTag only to the one explicitly masked slot.
                # Never bind an unknown arbitrary entity to the first unnamed player.
                anon = [p for p in self.players.values() if p.name == _ANON]
                alias = raw_ent.strip()
                if (self.local_player_id and not self.identity_conflict and len(self.players) == 2
                        and len(anon) == 1 and anon[0].player_id != self.local_player_id
                        and re.fullmatch(r'.+#\d+', alias)):
                    info = anon[0]
                    self.name_to_pid[alias] = info.player_id
                    info.name = alias
                    eid = info.entity_id
            # Hero-to-hero attacks do not have a minion row to synchronize.
            # A fresh server ATK can precede the client equip animation by seconds.
            if tag == 'ATK' and val.isdigit() and int(val) and self.local_player_id:
                hero = self.ally_hero()
                if hero and eid == hero.id:
                    self._hero_atk_pending = {(self.turn, eid, val): None}
            if tag == 'USED_REWIND' and val == '1' and eid:
                self.rewind_play = (self.turn, eid)
            self._mulligan_edge(eid,raw_ent,tag,val)
            self.tracker.change(self,self.entities.get(eid),tag,val)
            self._set_tag(eid, tag, val)
            return
        tl = _TAG_LINE_RE.match(stripped)
        if tl and self._cur_entity is not None:
            self._set_tag(self._cur_entity, tl.group(1), tl.group(2))
            return
        if self.tracker.original is None and stripped.startswith('BLOCK_START '):
            self.tracker.freeze_decks(self)
        if stripped.startswith('BLOCK_START BlockType=PLAY Entity='):
            ref=stripped.partition(' Entity=')[2].partition(' EffectCardId=')[0]
            actor = self._parse_entity_ref(ref)
            if self.rewind_play == (self.turn, actor):
                self.rewind_play = None
            self.tracker.play(self,self.entities.get(actor))
        if stripped.startswith(('BLOCK_START', 'BLOCK_END', 'META_DATA', 'SUB_SPELL_START', 'SUB_SPELL_END')):
            self._cur_entity = None

    def _handle_options(self, payload: str):
        stripped = payload.strip()
        if stripped.startswith('id='):
            self.options_id = int(stripped[3:].split()[0])
            self.options_stale = False
            self.options = []
            self._cur_option = None
            self._cur_sub_targets = None
            self._in_options = True
            return
        if not self._in_options:
            return
        om = _OPT_RE.match(stripped)
        if om:
            idx = int(om.group(1))
            otype = om.group(2)
            main_raw = om.group(3).strip()
            err = om.group(4)
            main_eid = self._parse_entity_ref(main_raw) if main_raw else None
            # This is a mixed list of actors; even a legal option is not an identity event.
            if err == 'NONE' or (otype == 'END_TURN' and idx == 0 and not main_raw and err == 'INVALID'):
                opt = LegalOption(index=idx, opt_type=otype, main_entity=main_eid)
                self.options.append(opt)
                self._cur_option = opt
            else:
                self._cur_option = None
            self._cur_sub_targets = None
            return
        sm = _SUBOPT_RE.match(stripped)
        if sm and self._cur_option is not None:
            self._cur_option.sub_count += 1
            if sm.group(3) == 'NONE':
                seid = self._parse_entity_ref(sm.group(2))
                if seid is not None:
                    tlist: list[int] = []
                    self._cur_option.sub_options.append((int(sm.group(1)), seid, tlist))
                    self._cur_sub_targets = tlist
                    return
            self._cur_sub_targets = None
            return
        tm = _TARGET_RE.match(stripped)
        if tm and self._cur_option is not None and tm.group(3) == 'NONE':
            teid = self._parse_entity_ref(tm.group(2))
            if teid is not None:
                if self._cur_sub_targets is not None:
                    self._cur_sub_targets.append(teid)
                else:
                    self._cur_option.targets.append(teid)

    def opening_clock(self):
        """Local PTL INPUT only. Gate age uses ingestion time; wall age assumes the same local TZ."""
        player=self.players.get(self.local_player_id)
        keys=(player.name,str(player.entity_id)) if player else ()
        key=next((k for k in keys if k in self._opening_input_at),None)
        since=self._opening_input_at.get(key)
        stamp=self._opening_input_stamp.get(key)
        elapsed=None
        if stamp:
            h,m,s=stamp.split(':')
            now=time.time();lt=time.localtime(now)
            diff=(lt.tm_hour*3600+lt.tm_min*60+lt.tm_sec+now%1
                  -int(h)*3600-int(m)*60-float(s))%86400
            if diff<600:elapsed=round(diff,3)
        return dict(opening_elapsed_s=elapsed,opening_input_log_clock=stamp,
                    opening_observed_elapsed_s=round(time.monotonic()-since,3) if since is not None else None)

    @property
    def opening_wait(self) -> str | None:
        if not self.choices or self.choices.choice_type != 'MULLIGAN':
            return None
        player = self.players.get(self.local_player_id)
        if player is None:
            return 'await_local_mulligan_input'
        since = self._opening_input_at.get(player.name)
        if since is None:
            since = self._opening_input_at.get(str(player.entity_id))
        if since is None:
            return 'await_local_mulligan_input'
        # PowerTaskList INPUT starts the client presentation; the fan-out has
        # no clickable-ready acknowledgement. Use a conservative settling margin.
        return 'opening_hand_spreading' if time.monotonic() - since < OPENING_SPREAD_S else None

    @property
    def choice_has_gifts(self):
        return bool(self.choices and any(
            i in self.entities and self.entities[i].tags.get('DARK_GIFT_ENTITY') not in (None,0,'0','')
            for i in self.choices.entities))

    @property
    def choice_wait(self):
        ch=self.choices
        if not ch or ch.choice_type=='MULLIGAN': return None
        since=self.choice_begun.get(ch.id)
        if since is None: return 'await_choice_begin'
        # Dark Gift adds its own reveal; ordinary Discover only needs a short settle.
        settle = 2.50 if self.choice_has_gifts else 0.35
        return 'choice_spreading' if time.monotonic()-since<settle else None

    def _handle_choices(self, payload: str):
        stripped = payload.strip()
        hm = _CHOICE_HDR_RE.match(stripped)
        if hm:
            prompt = ChoiceState(
                id=int(hm.group(1)),
                player_name=hm.group(2).strip(),
                choice_type=hm.group(3),
                count_min=int(hm.group(4)),
                count_max=int(hm.group(5)),
            )
            # Rewind can reuse the same choice number with different entities.
            self.choice_begun.pop(prompt.id,None)
            self._choice_source.pop(prompt.id,None)
            self._choice_stream = prompt
            self._prompts[prompt.id] = prompt
            if (self.local_player_id is not None and not self.identity_conflict
                    and self._prompt_owner(prompt) == self.local_player_id):
                self.choices = prompt
            return
        if self._choice_stream is None:
            return
        if stripped.startswith('Source='):
            m=re.search(r'\bcardId=(\w+)',stripped)
            if m: self._choice_source[self._choice_stream.id]=m[1]
        em = _CHOICE_ENT_RE.match(stripped)
        if em:
            eid = self._parse_entity_ref(em.group(2))
            if eid is None or int(em.group(1)) != len(self._choice_stream.entities):
                self._choice_stream.contiguous=False
            if eid is not None:
                self._choice_stream.entities.append(eid)

    # --- Query helpers ---
    @property
    def game(self) -> Entity | None:
        return self.entities.get(self.game_entity_id) if self.game_entity_id else None

    @property
    def turn(self) -> int:
        g = self.game
        return int(g.tags.get('TURN', 0) or 0) if g else 0

    @property
    def step(self) -> str:
        g = self.game
        return str(g.tags.get('STEP', '')) if g else ''

    @property
    def local_options_played(self) -> int:
        pe = self.player_entity(self.local_player_id)
        return int(pe.tags.get('NUM_OPTIONS_PLAYED_THIS_TURN', 0) or 0) if pe else 0

    @property
    def visual_options_played(self) -> int:
        return self._ptl_options_by_pid.get(self.local_player_id, 0) if self.local_player_id else 0

    @property
    def visual_ready(self) -> bool:
        if self.opening_wait or self.draw_wait: return False
        if not self.visual_synced:
            return True
        ph = self.phase
        if ph == 'own':
            return (
                self.visual_turn >= self.turn
                and self.visual_step == 'MAIN_ACTION'
                and self.visual_options_played >= self.local_options_played
            )
        if ph == 'mulligan':
            return self.visual_step == 'BEGIN_MULLIGAN'
        return True

    @property
    def current_player_id(self) -> int | None:
        active = [pid for pid, p in self.players.items()
                  if (e := self.entities.get(p.entity_id)) and e.tags.get('CURRENT_PLAYER') == 1]
        return active[0] if len(active) == 1 else None

    @property
    def phase(self) -> str:
        g = self.game
        if g and g.tags.get('STATE') == 'COMPLETE':
            return 'victory'
        for pinfo in self.players.values():
            ent = self.entities.get(pinfo.entity_id)
            if ent and ent.tags.get('PLAYSTATE') in ('WON', 'LOST', 'TIED'):
                return 'victory'
        if not self.local_player_id or self.identity_conflict or self.game_entity_id is None:
            return 'unknown'
        if self.choices is not None:
            if not self.choices.entities:
                return 'transition'
            if self.choices.choice_type == 'MULLIGAN' and (
                    len(self.choices.entities) < self.choices.count_max
                    or any(not self.entities.get(i) or not self.entities[i].card_id for i in self.choices.entities)):
                return 'transition'
            return 'mulligan' if self.choices.choice_type == 'MULLIGAN' else 'choice'
        if self.step == 'BEGIN_MULLIGAN':
            return 'transition'
        cur = self.current_player_id
        if cur == self.local_player_id:
            if self.options and not self.options_stale and self.step in ('', 'MAIN_ACTION', 'MAIN_READY', 'MAIN_START'):
                return 'own'
            return 'transition'
        if cur is not None:
            return 'enemy'
        return 'unknown'

    def player_entity(self, pid: int | None) -> Entity | None:
        if pid not in self.players:
            return None
        return self.entities.get(self.players[pid].entity_id)

    @property
    def mana(self) -> tuple[int, int] | None:
        pe = self.player_entity(self.local_player_id)
        if not pe:
            return None
        max_m = int(pe.tags.get('RESOURCES', 0) or 0)
        used = int(pe.tags.get('RESOURCES_USED', 0) or 0)
        temp = int(pe.tags.get('TEMP_RESOURCES', 0) or 0)
        avail = max(0, max_m - used + temp)
        return (avail, max_m)

    def _board_for(self, pid: int | None) -> list[Entity]:
        if not pid:
            return []
        items = [
            e for e in self.entities.values()
            if e.controller == pid and e.zone == 'PLAY' and e.card_type in ('MINION', 'LOCATION')
        ]
        items.sort(key=lambda e: (e.zone_pos, e.id))
        return items

    def ally_board(self) -> list[Entity]:
        return self._board_for(self.local_player_id)

    def enemy_board(self) -> list[Entity]:
        if not self.local_player_id:
            return []
        enemies = [pid for pid in self.players if pid != self.local_player_id]
        return self._board_for(enemies[0]) if enemies else []

    def hand(self) -> list[Entity]:
        if not self.local_player_id:
            return []
        items = [e for e in self.entities.values() if e.controller == self.local_player_id and e.zone == 'HAND']
        items.sort(key=lambda e: (e.zone_pos, e.id))
        return items

    def _hero_for(self, pid: int | None) -> Entity | None:
        pe = self.player_entity(pid)
        if pe and 'HERO_ENTITY' in pe.tags:
            he = self.entities.get(int(pe.tags['HERO_ENTITY']))
            if he and he.zone == 'PLAY':
                return he
        for e in self.entities.values():
            if e.controller == pid and e.zone == 'PLAY' and e.card_type == 'HERO':
                return e
        return None

    def ally_hero(self) -> Entity | None:
        return self._hero_for(self.local_player_id)

    def enemy_hero(self) -> Entity | None:
        if not self.local_player_id:
            return None
        enemies = [pid for pid in self.players if pid != self.local_player_id]
        return self._hero_for(enemies[0]) if enemies else None

    def hero_power(self) -> Entity | None:
        if not self.local_player_id:
            return None
        for e in self.entities.values():
            if e.controller == self.local_player_id and e.zone == 'PLAY' and e.card_type == 'HERO_POWER':
                return e
        return None

    def option_for_entity(self, eid: int) -> LegalOption | None:
        for opt in self.options:
            if opt.main_entity == eid:
                return opt
        return None

    def legal_attackers(self) -> list[tuple[Entity, LegalOption]]:
        out = []
        for opt in self.options:
            if opt.opt_type != 'POWER' or not opt.main_entity:
                continue
            ent = self.entities.get(opt.main_entity)
            if ent and ent.controller == self.local_player_id and ent.zone == 'PLAY' and ent.card_type in ('MINION', 'HERO') and opt.targets:
                out.append((ent, opt))
        return out

    def can_entity_act(self, eid: int) -> bool:
        return self.option_for_entity(eid) is not None

    def to_facts(self) -> dict[str, Any]:
        ah = self.ally_hero()
        eh = self.enemy_hero()
        hp = self.hero_power()
        return {
            'source': 'powerlog',
            'game_type': self.game_type, 'format_type': self.format_type,
            'version': self.version,
            'game_seq': self.game_seq,
            'options_id': self.options_id,
            'options_stale': self.options_stale,
            'phase': self.phase,
            'turn': self.turn,
            'step': self.step,
            'visual_ready': self.visual_ready,
            'opening_wait': self.opening_wait,
            'draw_wait': self.draw_wait,
            'choice_wait': self.choice_wait,
            'attack_waits': {str(e.id):why for e in self.ally_board()
                             if (why:=self.attack_wait(e.id))},
            'visual_turn': self.visual_turn,
            'visual_step': self.visual_step,
            'visual_options_played': self.visual_options_played,
            'options_played': self.local_options_played,
            'local_player_id': self.local_player_id,
            'identity_source': self.identity_source,
            'identity_conflict': self.identity_conflict,
            'log_size_bytes': self.log_size_bytes,
            'log_truncated': self.log_truncated,
            'log_truncation_source': self.log_truncation_source,
            'mana': list(self.mana) if self.mana else None,
            'ally_hero': {'id': ah.id, 'hp': ah.remaining_hp, 'armor': ah.armor, 'atk': ah.atk} if ah else None,
            'enemy_hero': {'id': eh.id, 'hp': eh.remaining_hp, 'armor': eh.armor, 'atk': eh.atk} if eh else None,
            'hero_power': {'id': hp.id, 'cost': hp.cost, 'ready': self.can_entity_act(hp.id)} if hp else None,
            'ally_board': [
                {
                    'id': e.id, 'card_id': e.card_id, 'name': e.name, 'pos': e.zone_pos,
                    'atk': e.atk, 'hp': e.remaining_hp, 'taunt': e.has('TAUNT'),
                    'divine_shield': e.has('DIVINE_SHIELD'), 'ready': self.can_entity_act(e.id),
                }
                for e in self.ally_board()
            ],
            'enemy_board': [
                {
                    'id': e.id, 'card_id': e.card_id, 'name': e.name, 'pos': e.zone_pos,
                    'atk': e.atk, 'hp': e.remaining_hp, 'taunt': e.has('TAUNT'),
                    'divine_shield': e.has('DIVINE_SHIELD'),
                }
                for e in self.enemy_board()
            ],
            'hand': [
                {
                    'id': e.id, 'card_id': e.card_id, 'name': e.name, 'pos': e.zone_pos,
                    'cost': e.cost, 'type': e.card_type, 'playable': self.can_entity_act(e.id),
                }
                for e in self.hand()
            ],
            'choices': (
                {
                    'id': self.choices.id,
                    'type': self.choices.choice_type,
                    'min': self.choices.count_min,
                    'max': self.choices.count_max,
                    'entities': [
                        {
                            'slot': idx, 'id': eid,
                            'card_id': self.entities[eid].card_id if eid in self.entities else '',
                            'cost': self.entities[eid].cost if eid in self.entities else 0,
                        }
                        for idx, eid in enumerate(self.choices.entities, 1)
                    ],
                }
                if self.choices else None
            ),
        }


class PowerLogWatcher:
    """Incremental byte-offset tailer for Power.log with automatic session rotation."""

    def __init__(self, path_hint: str | Path = 'auto'):
        self.path_hint = str(path_hint)
        self.state = PowerLogState()
        self.path: Path | None = None
        self._offset: int = 0
        self._partial: bytes = b''
        self._last_scan: float = 0.0
        self._last_trunc_scan: float = 0.0
        self.file_id = None
        self.log_error = None
        self._open_if_needed(force=True)

    def _invalidate(self, reason):
        # Fail closed even if a writer later recreates exactly the same path.
        if self.log_error is None:
            self.state.reset(keep_seq=False)
        self.log_error = reason
        self.file_id = None
        self._offset = 0
        self._partial = b''
        self._last_trunc_scan = 0.0
        return False

    def _open_if_needed(self, force: bool = False):
        import time
        now = time.monotonic()
        if not force and now - self._last_scan < 2.0:
            return
        self._last_scan = now
        try:
            found = discover_latest_power_log(self.path_hint)
        except OSError:
            self._invalidate('log_scan_failed')
            return
        if found is None:
            if self.path is not None:
                self._invalidate('log_unavailable')
            return
        if self.path != found:
            self.path = found
            self.file_id = None
            self._offset = 0
            self._partial = b''
            self._last_trunc_scan = 0.0
            self.state.reset(keep_seq=False)

    def _check_truncation(self, force: bool = False, interval: float = 2.0) -> bool:
        if self.state.log_truncated or self.path is None:
            return False
        import time
        now = time.monotonic()
        if not force and now - self._last_trunc_scan < interval:
            return False
        self._last_trunc_scan = now
        for candidate in (self.path, self.path.parent / 'Zone.log'):
            try:
                sz = candidate.stat().st_size
                if sz == 0:
                    continue
                with candidate.open('rb') as fp:
                    fp.seek(max(0, sz - 512))
                    tail = fp.read(512)
                if _TRUNC_BYTES in tail:
                    self.state.log_truncated = True
                    self.state.log_truncation_source = candidate.name
                    self.state._bump()
                    return True
            except OSError:
                continue
        return False

    def poll(self) -> bool:
        self._open_if_needed(force=False)
        if self.path is None:
            return False
        try:
            with self.path.open('rb') as fp:
                st = os.fstat(fp.fileno())
                identity = (st.st_dev, st.st_ino)
                if self.file_id is not None and self.file_id != identity:
                    self._invalidate('log_replaced')
                elif st.st_size < self._offset:
                    self._invalidate('log_shortened')
                self.file_id = identity
                self.state.log_size_bytes = st.st_size
                if st.st_size == self._offset:
                    return self._check_truncation(
                        force=(self._last_trunc_scan == 0.0),
                        interval=0.5 if 9_500_000 <= st.st_size <= 10_500_000 else 5.0,
                    )
                fp.seek(self._offset)
                chunk = fp.read(st.st_size - self._offset)
                if len(chunk) != st.st_size - self._offset:
                    return self._invalidate('log_short_read')
        except OSError:
            return self._invalidate('log_unavailable')
        self.log_error = None
        self._offset += len(chunk)
        buf = self._partial + chunk
        last_nl = buf.rfind(b'\n')
        if last_nl < 0:
            self._partial = buf
            return False
        complete = buf[: last_nl + 1]
        self._partial = buf[last_nl + 1 :]
        changed = False
        # On a fresh large log (> 128 KB), skip directly to the final CREATE_GAME
        if self._offset == len(chunk) and len(complete) > 131072:
            start = None
            games = 0
            for match in _GAME_START.finditer(complete):
                games += 1
                start = match.start()
            if start is not None:
                self.state.game_seq += games - 1
                complete = complete[start:]
        for raw_line in complete.decode('utf-8', 'replace').splitlines():
            if self.state.feed_line(raw_line):
                changed = True
        self.state.log_size_bytes = st.st_size
        if not self.state.log_truncated:
            if self._check_truncation(force=(self._last_trunc_scan == 0.0)):
                changed = True
        return changed
