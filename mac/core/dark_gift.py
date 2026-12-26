# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Offer a fully paired Dark Gift before BEGIN. A decision ticket is not a click."""
import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from local_cards import rules


def offer(watcher):
    s = watcher.state
    ch = s.choices
    if (not watcher.path or not ch or ch.choice_type != 'GENERAL' or not s.local_player_id
            or s.log_truncated or s.identity_conflict or s.phase != 'choice'
            or s._prompt_owner(ch) != s.local_player_id or ch.count_min != 1 or ch.count_max != 1
            or not s.choice_has_gifts or not 1 <= len(ch.entities) <= 4
            or len(set(ch.entities)) != len(ch.entities)):
        return None
    rows = []
    binding = [str(watcher.path), s.game_seq, s.turn, s.local_player_id, ch.id]
    db = rules()
    for slot, eid in enumerate(ch.entities, 1):
        card = s.entities.get(eid)
        ref = str(card.tags.get('DARK_GIFT_ENTITY', '')) if card else ''
        gift = s.entities.get(int(ref)) if ref.isdecimal() else None
        if not card or not gift or not card.card_id or not gift.card_id:
            return None  # Some log batches split the prompt or gift information.
        cname, text = db.get(card.card_id, (card.card_id, ''))
        gname, gtext = db.get(gift.card_id, (gift.card_id, ''))
        rows.append(dict(slot=slot, entity_id=eid, card_id=card.card_id, name=cname, text=text,
                         gift_entity_id=gift.id, gift_card_id=gift.card_id, gift=gname, gift_text=gtext))
        binding.append([eid, card.card_id, gift.id, gift.card_id])
    token = hashlib.sha256(json.dumps(binding, separators=(',', ':')).encode()).hexdigest()
    return dict(ticket=token, turn=s.turn, choice_id=ch.id, options=rows, animation_wait=s.choice_wait)


def validate_pick(watcher, step):
    current = offer(watcher)
    if not current or current['ticket'] != step.get('gift_ticket'):
        raise ValueError('stale_dark_gift_ticket')
    if not all(type(step.get(k)) is int for k in ('slot', 'total', 'entity_id')):
        raise ValueError('invalid_dark_gift_pick')
    rows = current['options']
    if step['total'] != len(rows) or not any(
        row['entity_id'] == step['entity_id'] and row['slot'] == step['slot'] for row in rows
    ):
        raise ValueError('dark_gift_pick_changed')
