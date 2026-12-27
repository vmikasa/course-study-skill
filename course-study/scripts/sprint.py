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
             '先看 START_HERE.md 和个人学习目录里的档案、补充需求及最新进度。结合本章交接和教学资料决定先练哪一步。表内分钟只估自测与核对。',
             '有进展时留下接力小结。配合离线手册时才需要 JSON 增量，跨章可分章给出。沿用下方课程、版本、章节和 delta，只在 items 写本轮实际练过的题。',
             '```json\n'+stub+'\n```',
             'items 的键用下表 id。每项照抄 qid 和 revision，state 填“掌握”“未掌握”或空字符串。能按题目要求独立写对才记掌握。只听过、只提问或暂缓的留在小结。部分完成时写清提示点和未验步骤。',
             '顶层 handoff 可用一段话写本章结论与下次第一步。例如“能口述判据，还没独立画图。下次先给空图，不重讲定义。”',
             '每题只有需要更新时才附 note 字符串、wrong 或 star 布尔值。新批注和本章小结会替换旧值，请合并仍有用的内容。交付前核对标识和已练范围。有冲突先说明，保留原进度。']
    table = ['|题号|级别|id|revision|完整 / 精简分钟|得分范围|','|---|---|---|---|---|---|']
    for x in sorted(cards,key=lambda x:GRADES.index(x['level'])):
        t=x['sprint']
        table.append(f"|{x['qid']}|{x['level']}|{x['id']}|{x['revision']}|{t['minutes']} / {t.get('brief_minutes','—')}|{t['value']}|")
    return '\n\n'.join(lines)+'\n\n'+'\n'.join(table)+'\n'
