"""Editorial workload checks and portable estimates. Never change the predicted grade."""
from items import GRADES, nonblank

VALUES = ('小问', '常规', '多点')


def validate(card):
    x = card['sprint']
    allowed = {'minutes', 'brief', 'brief_minutes', 'value'}
    if (not isinstance(x, dict) or set(x)-allowed
            or type(x.get('minutes')) is not int or not 1 <= x['minutes'] <= 1440
            or x.get('value', '常规') not in VALUES):
        raise ValueError(card['id']+' sprint 需要 1 至 1440 整数分钟和有效得分范围')
    if 'brief' in x or 'brief_minutes' in x:
        if (not nonblank(x.get('brief')) or type(x.get('brief_minutes')) is not int
                or not 0 < x['brief_minutes'] < x['minutes']
                or not nonblank(card.get('answer'))):
            raise ValueError(card['id']+' 精简答法和短于完整练习的正整数用时需同时提供')


def estimate(card):
    """Minutes for recall + checking once, not time to master new material."""
    data = dict(card.get('sprint', {}))
    if not data:
        data.update(minutes=3, estimated=True)
    data.setdefault('value', '常规')
    return data


def time_label(card):
    x = card['sprint']
    text = f"一轮自测约 {x['minutes']} 分钟"
    if x.get('brief'):
        text += f"　·　精简约 {x['brief_minutes']} 分钟"
    if x.get('estimated'):
        text += '（未单独估时，用默认值）'
    return text


def handoff(cid, chapter, cards):
    import json
    stub = json.dumps(dict(course=cid,version=1,chapter=chapter,delta=True,items={}), ensure_ascii=False)
    lines = ['# '+chapter+' · 会话接力',
             '先读根目录 START_HERE.md 和本章教学资料。确认本轮可用时间和学习模式。按 id 与 revision 合并最新进度，优先练仍未掌握的题。这里的分钟数估计一次自测与核对，初学会更久。',
             '本轮结束给出已练题、还欠的答题点、已同意暂缓的范围和建议下一步。另交一个 JSON 增量，只在 items 写本轮练过的条目，其他章不动。请保留余下顶层字段。',
             '```json\n'+stub+'\n```',
             '每个键用下表 id。值含 qid、revision、state（掌握或未掌握）。只有确实要修改时才加 wrong、star 布尔值或 note。可另在顶层 handoff 写一段本章交接。只讲过、未检验的题不能标为掌握。',
             '|题号|级别|id|revision|完整 / 精简分钟|得分范围|','|---|---|---|---|---|---|']
    for x in sorted(cards,key=lambda x:GRADES.index(x['level'])):
        t=x['sprint']
        lines.append(f"|{x['qid']}|{x['level']}|{x['id']}|{x['revision']}|{t['minutes']} / {t.get('brief_minutes','—')}|{t['value']}|")
    return '\n\n'.join(lines[:5])+'\n\n'+'\n'.join(lines[5:])+'\n'
