# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Local foreground status, no screenshots or model reasoning."""
import json
import os
import time
from pathlib import Path


class PlayHUD:
    def __init__(self, root):
        self.root = Path(root)
        self.lines = []
        self.status = '准备中'
        self.last = None

    def clear(self):
        try:
            age = time.time() - (self.root/'heartbeat').stat().st_mtime
            return -1 < age < 1 and not (self.root/'stop').exists()
        except OSError:
            return False

    def show(self, status=None, message=None):
        if status:
            self.status = status
        if message:
            self.lines = (self.lines+[time.strftime('%H:%M:%S')+'  '+message[:17]])[-4:]
        obj = dict(status=self.status, lines=self.lines)
        if obj == self.last:
            return
        p = self.root/'view.tmp'
        p.write_text(json.dumps(obj,ensure_ascii=False))
        p.replace(self.root/'view.json')
        self.last = obj

    def state(self, s):
        phase = dict(mulligan='起手换牌',own='我方回合',enemy='对方回合',choice='选择中',
                     transition='结算中',victory='对局结束').get(s.phase,'读取日志')
        self.show(f'第 {(s.turn+1)//2} 回合  ·  {phase}')

    def action(self, s, step, db):
        def name(eid):
            ent = s.entities.get(eid)
            if not ent: return ''
            if ent.card_type=='HERO': return '英雄'
            return db.get(ent.card_id,(ent.name or str(eid),))[0]
        do = step['do']
        msg = dict(play_card='打出 ',attack_entity='攻击 ',hero_power='英雄技能',activate_location='激活 ',
                   choose='选择 ',end='结束回合',mulligan='换牌 ',use_ability='技能 ').get(do,'')
        if do=='mulligan':
            msg += '、'.join(map(str,step['toggle_slots'])) or '全留'
        else:
            msg += name(step.get('from_id') or step.get('entity_id'))
            if step.get('to_id'):msg+=' → '+name(step['to_id'])
        self.show(message=msg)


def configured():
    root=os.getenv('HS_HUD_DIR')
    return PlayHUD(root) if root else None
