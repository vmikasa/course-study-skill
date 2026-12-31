"""Question structure and presentation. Course judgments belong to the agents."""
from collections import Counter
from items import GRADES, classify, major
from sprint import estimate

MODE = 'chapter-v1'
LEGACY = ('exam-v1', 'exam-v2')
LEGEND = 'S 很可能考，A+ 较可能考，A 有一定可能，B 通常不考。分级预测同类考法和答题深度，不保证命题。练习顺序可按时间和基础调整。'


def legacy_notes(plan):
    old, clues = {}, {}
    if plan.get('mode') in LEGACY:
        for row in plan.get('audit', []):
            for key in row.get('items', []):
                old[key] = row.get('signal')
        for row in plan.get('hints', []):
            if row.get('kind') == '强':
                for key in row.get('items', []):
                    clues.setdefault(key, []).append(row['reason'])
    return old, clues


def check(plan, items):
    """Require usable exercises, not annotations for every sentence."""
    old, clues = legacy_notes(plan)
    decisions = {}
    for key, (card, *_rest) in items.items():
        kind, level = classify(card)
        if major(dict(kind=kind, level=level)):
            if not card.get('evidence') or not card.get('points'):
                raise ValueError(key+' 需有可定位出处和自评要点 points')
        decisions[key] = card.get('forecast', old.get(key))
    return dict(decisions=decisions, teacher_hints=clues)


def migrate(plan,prior):
    # Keep the human-written notes from archived editions without re-running scoring rules.
    old, clues = legacy_notes(prior)
    for topic in plan['topics']:
        for x in topic.get('cards', []):
            if x['id'] in old:
                x.setdefault('forecast', old[x['id']])
            if x['id'] in clues:
                x.setdefault('teacher_hints', clues[x['id']])


def summary(items):
    totals = {g:dict(题数=0,完整分钟=0,精简分钟=0) for g in GRADES}
    fallback = []
    for key, (card, *_rest) in items.items():
        kind, level = classify(card)
        if not major(dict(kind=kind, level=level)):
            continue
        t = estimate(card)
        if t.get('estimated'):
            fallback.append(key)
        row = totals[level]
        row['题数'] += 1
        row['完整分钟'] += t['minutes']
        row['精简分钟'] += t.get('brief_minutes', t['minutes'])
    return {'各档':totals,'采用默认分钟':fallback}


def guide(tasks):
    counts = Counter(x['level'] for x in tasks)
    return LEGEND+'\n\n'+'　·　'.join(f'{k} {counts[k]} 题' for k in GRADES)


def figures(x,question=False,links=True):
    for im in x.get('images',[]):
        if (im.get('role')=='question')!=question:
            continue
        yield f"![{im['caption']}](../图片/{im['ref']})" if links else im['caption']
        if im.get('text'):
            yield im['text']


def practice_text(x,links=True):
    body = ['**'+x['type']+' · '+x['qid']+'**　'+x['question'], *figures(x,True,links)]
    if x.get('sprint',{}).get('brief'):
        body.append('**精简答法**\n\n'+x['sprint']['brief'])
    body.extend(['**参考答案**\n\n'+x['answer'],*figures(x,False,links)])
    if x.get('points'):
        body.append('**自评要点**\n\n'+'\n'.join(f'{i}. {p}' for i,p in enumerate(x['points'],1)))
    if x.get('pitfall'):
        body.append('**易失分**　'+x['pitfall'])
    if x.get('cue'):
        body.append('**记忆提示**　'+x['cue'])
    if x.get('variant'):
        v=x['variant']
        body.extend(['**换题再练 · 模拟**　'+v['question'],'**核对**　'+v['answer']])
    return '\n\n'.join(body)


def recall(tasks):
    return '\n\n'.join('\n\n'.join(['**'+x['level']+' · '+x['qid']+'**　'+x['question'],*figures(x,True)])+
        ('\n\n换题　'+x['variant']['question'] if x.get('variant') else '') for x in tasks)
