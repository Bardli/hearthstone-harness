# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Deterministic 960x640 Hearthstone board coordinate mapper calibrated to v4.2/v3 frames."""
from __future__ import annotations


ENEMY_HERO = (479, 112)
ALLY_HERO = (479, 496)
HERO_POWER = (589, 491)
END_TURN = (835, 291)
BOARD_DROP = (479, 340)
MULLIGAN_CONFIRM = (480, 505)


def board_slot(pos: int, total: int, ally: bool = True) -> tuple[int, int]:
    """Map 1-based ZONE_POSITION out of `total` board entities to 960x640 center."""
    if total < 1 or pos < 1 or pos > total:
        raise ValueError(f'invalid board slot {pos}/{total}')
    x = round(479.5 + (pos - (total + 1) / 2.0) * 82.5)
    y = 340 if ally else 238
    return (x, y)


def hand_slot(pos: int, total: int) -> tuple[int, int]:
    """Map 1-based ZONE_POSITION out of `total` hand cards to 960x640 center."""
    if total < 1 or pos < 1 or pos > total:
        raise ValueError(f'invalid hand slot {pos}/{total}')
    if total == 1:
        return (456, 584)
    center_x = 456.0 if total == 2 else 459.0
    step = 80.0 if total == 2 else max(34.0, min(72.0, 340.0 / total))
    offset = pos - (total + 1) / 2.0
    x = round(center_x + offset * step)
    # Centers of the exposed right edge measured on archived 960x640 boards.
    if pos == total:
        x = {4: 581, 5: 590, 6: 597}.get(total, x)
    norm = offset / max(1.0, (total - 1) / 2.0)
    y = round(582 + 12.0 * norm * norm)
    return (x, y)


def choice_slot(slot: int, total: int = 3) -> tuple[int, int]:
    """Map 1-based Discover/Choose slot to 960x640 center."""
    if slot < 1 or slot > total:
        raise ValueError(f'invalid choice slot {slot}/{total}')
    if total == 1:
        return (480, 245)
    if total == 2:
        return ((358, 245), (602, 245))[slot - 1]
    if total == 3:
        return ((235, 245), (480, 245), (725, 245))[slot - 1]
    if total == 4:
        return ((200, 245), (387, 245), (573, 245), (760, 245))[slot - 1]
    span = 560.0
    x = round(480.0 + (slot - (total + 1) / 2.0) * (span / (total - 1)))
    return (x, 245)


def mulligan_slot(slot: int, total: int) -> tuple[int, int]:
    """Map 1-based opening mulligan card slot to 960x640 center."""
    if slot < 1 or slot > total:
        raise ValueError(f'invalid mulligan slot {slot}/{total}')
    if total == 3:
        return ((265, 285), (480, 285), (695, 285))[slot - 1]
    if total == 4:
        return ((225, 285), (395, 285), (565, 285), (735, 285))[slot - 1]
    return (round(480.0 + (slot - (total + 1) / 2.0) * 165.0), 285)


def deploy_drop(ally_count: int, side: str = 'right') -> tuple[int, int]:
    """Compute board drop coordinate for placing a minion or location."""
    if ally_count <= 0:
        return BOARD_DROP
    if ally_count >= 7:
        raise ValueError('board_full')
    if side == 'left':
        x = max(180, round(479.5 - ((ally_count + 1) / 2.0) * 82.5))
    elif side == 'center':
        x = BOARD_DROP[0]
    else:
        x = min(780, round(479.5 + ((ally_count + 1) / 2.0) * 82.5))
    return (x, 340)


def play_drop(card_type, board, side='right'):
    # Untargeted spells and weapons don't occupy a board slot.
    if card_type in ('SPELL', 'WEAPON'):
        return BOARD_DROP
    if len(board) > 7 or [e.zone_pos for e in board] != list(range(1, len(board) + 1)):
        raise ValueError('ambiguous_board_slots')
    return deploy_drop(len(board), side)


def entity_point(state, entity_id: int) -> tuple[int, int]:
    """Resolve a live entity ID in `PowerLogState` to its 960x640 screen coordinate."""
    ent = state.entities.get(entity_id)
    if ent is None:
        raise ValueError(f'unknown_entity:{entity_id}')
    local_pid = state.local_player_id
    if not local_pid:
        raise ValueError('local_player_unknown')
    zone = ent.zone
    is_ally = ent.controller == local_pid
    if zone == 'PLAY':
        if ent.card_type == 'HERO':
            return ALLY_HERO if is_ally else ENEMY_HERO
        if ent.card_type == 'HERO_POWER' and is_ally:
            return HERO_POWER
        board = state.ally_board() if is_ally else state.enemy_board()
        if len(board)>7 or [e.zone_pos for e in board] != list(range(1,len(board)+1)):
            raise ValueError('ambiguous_board_slots')
        for idx, e in enumerate(board, 1):
            if e.id == entity_id:
                return board_slot(idx, len(board), ally=is_ally)
        raise ValueError(f'entity_not_on_board:{entity_id}')
    if zone == 'HAND' and is_ally:
        hand = state.hand()
        if [e.zone_pos for e in hand] != list(range(1,len(hand)+1)):
            raise ValueError('ambiguous_hand_slots')
        for idx, e in enumerate(hand, 1):
            if e.id == entity_id:
                return hand_slot(idx, len(hand))
        raise ValueError(f'entity_not_in_hand:{entity_id}')
    raise ValueError(f'entity_offscreen:{entity_id}:{zone}')
