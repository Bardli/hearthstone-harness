# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Public match observations, keyed by entity and reset at CREATE_GAME."""
from collections import Counter, deque


class CardTracker:
    def __init__(self):
        self.played = Counter()
        self.pending_reveals = {}
        self.original = None
        self.original_names = {}
        self.mutated = set()
        self.tusk_arrivals = {}
        self.recent = deque(maxlen=12)
        self.damage_turn = None
        self.hurt = set()

    def freeze_decks(self,state):
        if self.original is None:
            self.original={e.id:e.controller for e in state.entities.values() if e.zone=='DECK'}
            self.original_names={i:state.entities[i].card_id for i in self.original if state.entities[i].card_id}

    def deck_estimate(self,state,manifest):
        if not manifest:return None
        pid=state.local_player_id
        ids=[i for i,p in (self.original or {}).items() if p==pid]
        if len(ids)!=sum(manifest.values()):return {'status':'starting_size_mismatch'}
        known=Counter(c for i,c in self.original_names.items() if i in ids)
        if known-Counter(manifest):return {'status':'observed_cards_conflict_with_list'}
        remaining=Counter(manifest)
        for i in ids:
            e=state.entities[i]
            if e.zone!='DECK' or e.controller!=pid or i in self.mutated:
                cid=self.original_names.get(i)
                if not cid:return {'status':'unidentified_removed_or_transformed_card'}
                remaining[cid]-=1
        for e in state.entities.values():
            if e.zone=='DECK' and e.controller==pid and (e.id not in ids or e.id in self.mutated):
                if not e.card_id:return {'status':'unidentified_added_card'}
                remaining[e.card_id]+=1
        return {'status':'conditional_on_supplied_list','remaining':dict(+remaining)}

    def play(self, state, e):
        if not e or not e.controller or e.zone!='HAND':
            return
        # An opposing play often has no CardID until the following SHOW_ENTITY.
        if not e.card_id:
            self.pending_reveals[e.id]=(state.turn,e.controller)
            return
        self._play(state.turn,e.controller,e.id,e.card_id)

    def _play(self,turn,pid,eid,cid):
        self.played[pid,cid] += 1
        self.recent.append((turn,'played',pid,eid,cid))

    def reveal(self,eid,cid):
        if eid in (self.original or {}) and eid not in self.mutated:
            self.original_names.setdefault(eid,cid)
        pending=self.pending_reveals.pop(eid,None)
        if pending and cid:self._play(*pending,eid,cid)

    def change(self, state, e, tag, value):
        if not e or not e.controller:
            return
        if tag=='DAMAGE' and value.isdigit() and int(value)>e.damage and e.zone=='PLAY' and e.card_type in ('MINION','HERO'):
            if self.damage_turn!=state.turn:
                self.hurt.clear()
                self.damage_turn=state.turn
            self.hurt.add((e.controller,e.id))
        if tag=='ZONE' and value=='PLAY' and e.zone in ('DECK','HAND') and e.card_id=='JAIL_421':
            self.tusk_arrivals[e.id]=(state.turn,e.controller)
        if tag=='ZONE' and value=='PLAY' and e.zone=='DECK' and e.card_id:
            self.recent.append((state.turn,'entered_from_deck',e.controller,e.id,e.card_id))
