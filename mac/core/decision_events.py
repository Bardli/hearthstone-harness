# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Logical readiness and immutable tickets; no animation dependency or input."""
from pathlib import Path
import time
import dark_gift

QUIET = .020


def key(w):
    s = w.state
    opening = {}
    if s.phase == 'mulligan' and s.choices:
        opening = dict(local=s.local_player_id, slots=tuple(s.choices.entities),
                       cards=tuple((e.id,e.zone_pos,e.card_id) for e in s.hand()))
    return dict(**opening, **({"control_epoch":w.control_epoch} if hasattr(w,"control_epoch") else {}), match=str(w.path), incarnation=s.incarnation, game_seq=s.game_seq,
                turn=s.turn, phase=s.phase, options_id=s.options_id,
                choices_id=s.choices.id if s.choices else 0, revision=s.logic_revision)


def ready(w):
    s = w.state
    if (not w.path or getattr(w, 'log_error', None) or not s.local_player_id or s.identity_conflict or s.log_truncated
            or getattr(w, '_partial', b'') or time.monotonic()-s.logic_at < QUIET):
        return False
    if s.phase == 'own':
        # A rewind can publish a playable hand before the automatic replay.
        pending = getattr(s, 'rewind_play', None)
        if pending and pending[0] == s.turn and any(e.id == pending[1] for e in s.hand()):
            return False
        return bool(not s.block_depth and not s.options_stale and s.options_id and s.options)
    c=s.choices
    if s.phase not in ('mulligan','choice') or not c or s._prompt_owner(c)!=s.local_player_id:
        return False
    if not c.entities or len(set(c.entities)) != len(c.entities) or not all(
        i in s.entities and s.entities[i].card_id for i in c.entities
    ):
        return False
    if s.phase=='mulligan':
        return len(c.entities)==c.count_max
    if c.choice_type!='GENERAL' or c.count_min!=1 or c.count_max!=1:
        return False
    # CountMax is the number of picks, not the number of displayed cards.
    # Wait for the client to begin presenting the list and for split writes to settle.
    if not c.contiguous or not 1<=len(c.entities)<=4 or c.id not in s.choice_begun:
        return False
    if time.monotonic()-s.logic_at < .100:
        return False
    cards=tuple(s.entities[i].card_id for i in c.entities)
    if 'TIME_000ta' in cards or 'TIME_000tb' in cards:
        return cards==('TIME_000ta','TIME_000tb')
    return not s.choice_has_gifts or dark_gift.offer(w) is not None


def ability_slot(s, step):
    actor = s.entities.get(step.get('from_id'))
    if (not actor or actor.controller != s.local_player_id or
            actor.card_type != 'MINION' or actor.zone != 'PLAY'):
        raise ValueError('invalid_ability_actor')
    options = [o for o in s.options if o.main_entity == actor.id and o.opt_type == 'POWER']
    if len(options) != 1 or options[0].targets:
        raise ValueError('ambiguous_ability_menu')
    opt = options[0]
    rows = opt.sub_options
    # Disabled or missing slots may change placement. Require an intact menu.
    if (opt.sub_count != len(rows) or len(rows) not in (2,3,4) or [r[0] for r in rows] != list(range(len(rows)))
            or len({r[1] for r in rows}) != len(rows)):
        raise ValueError('unsupported_ability_layout')
    for index, entity, targets in rows:
        if entity == step.get('ability_id'):
            target = step.get('to_id')
            if (target not in targets if target is not None else bool(targets)):
                raise ValueError('invalid_ability_target')
            return opt, index
    raise ValueError('ability_not_offered')


def check(w, expect, step):
    s=w.state
    if not ready(w) or key(w)!=expect:
        raise ValueError('stale_expect')
    do=step['do']
    if s.phase != {'mulligan':'mulligan','choose':'choice'}.get(do,'own'):
        raise ValueError('wrong_action_phase')
    if do=='mulligan':
        total=sum(s.entities[i].card_id!='GAME_005' for i in s.choices.entities)
        slots=step.get('toggle_slots',[])
        if (total not in (3,4) or step.get('total')!=total or step.get('confirm') is not True
            or not isinstance(slots,list) or not all(type(x)is int and 1<=x<=total for x in slots)
            or len(set(slots))!=len(slots)):
            raise ValueError('bad_mulligan')
        return
    if do=='choose':
        slot=step.get('slot')
        if (type(slot)is not int or not 1<=slot<=len(s.choices.entities)
            or step.get('total')!=len(s.choices.entities) or step.get('entity_id')!=s.choices.entities[slot-1]):
            raise ValueError('choice_entity_changed')
        if s.choice_has_gifts:
            dark_gift.validate_pick(w,step)
        return
    if do=='use_ability':
        return ability_slot(s,step)[0]
    if do=='end':
        opt=next((o for o in s.options if o.opt_type=='END_TURN'),None)
    else:
        src=s.hero_power() if do=='hero_power' else s.entities.get(step.get('from_id'))
        if not src or src.controller!=s.local_player_id:
            raise ValueError('illegal_actor')
        if not {'attack_entity':src.zone=='PLAY' and src.card_type in ('HERO','MINION'),
                'play_card':src.zone=='HAND','activate_location':src.zone=='PLAY' and src.card_type=='LOCATION',
                'hero_power':src.card_type=='HERO_POWER'}.get(do):
            raise ValueError('wrong_actor_type')
        opt=s.option_for_entity(src.id)
        if opt and opt.opt_type!='POWER':opt=None
    dst=step.get('to_id')
    if not opt or opt.sub_options or getattr(opt,"sub_count",0) or (dst not in opt.targets if dst is not None else bool(opt.targets)):
        raise ValueError('illegal_option_or_target')
    return opt


def mulligan_result(s, original, removed):
    """Only a closed, matching GameState receipt and actual HAND -> DECK edges count."""
    proof=s.mulligan_proof
    if not proof or not proof.closed:
        return None
    if (s.identity_conflict or proof.player != s.local_player_id or proof.choice != s.last_choice_submission
            or proof.serial != s.choice_submit_serial or proof.choice[0] != s.game_seq):
        return None
    originals=set(original)
    kept=originals-removed
    if proof.returned & kept or proof.kept & removed:
        return False  # affirmative evidence of a different choice
    if removed <= proof.returned and kept <= proof.kept:
        return True
    return None  # missing log evidence is unknown, never success or a reason to repeat the click


def closed_opening(w, pending):
    """Return what actually happened. Never infer a return from a missing card."""
    s = w.state
    proof = s.mulligan_proof
    if (getattr(w, 'log_error', None) or s.log_truncated or s.identity_conflict
            or s.incarnation != pending['mulligan_incarnation']
            or (w.path, s.game_seq, s.local_player_id) != pending['match']
            or not proof or not proof.closed or proof.player != s.local_player_id
            or proof.choice != pending['expect_choice']
            or proof.serial != pending['pre_choice_serial'] + 1
            or s.phase not in ('own', 'enemy') or s.choices is not None):
        return None
    original, wanted = pending['mulligan_verify']
    if (proof.returned & proof.kept or proof.returned | proof.kept != set(original)):
        return None
    return {'requested': sorted(wanted), 'matched': proof.returned == wanted,
            'actual': proof.facts()}
