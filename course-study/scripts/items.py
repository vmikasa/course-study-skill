"""Separate study priorities, examinable claims, source positions and partial material."""
import hashlib
import json
import re

GRADES = ('S', 'A+', 'A', 'B')
ORDER = [*GRADES, 'C', 'D', '待定']
PRACTICE = '练习'
KINDS = (PRACTICE, '范围线索', '待查问题', '通知', '资料')
FIXED = {'本届明确考', '本届明确不考', '本届题型已定', '本届分值已定'}


def nonblank(x):
    return isinstance(x,str) and bool(x.strip())


def merge_items(items):
    """Coalesce identical claims before validating their combined source list."""
    first=dict(items[0])
    key=first['id']
    sources=[]
    for item in items:
        if any(item.get(k)!=first.get(k) for k in (set(item)|set(first))-{'evidence'}):
            raise ValueError(key+' 多份内容不同，请核实后合并或另设编号')
        refs=item.get('evidence',[])
        if not isinstance(refs,list) or not all(nonblank(r) for r in refs):
            raise ValueError(key+' 证据位置须为非空文字列表')
        sources.extend(r.strip() for r in refs)
    first['evidence']=list(dict.fromkeys(sources))
    return first


def classify(item):
    key=item['id']
    supplied=item.get('kind')
    answer=nonblank(item.get('answer'))
    question=nonblank(item.get('question'))
    kind=supplied or (PRACTICE if question and answer else
                      '待查问题' if question or item.get('pending') else '范围线索')
    level=item.get('level','待定')
    if kind not in KINDS or level not in ORDER:
        raise ValueError(key+' 条目类型或优先级无效')
    if not nonblank(item.get('title')):
        raise ValueError(key+' 缺少标题')
    for field in ('goal','method','exam','basis','pending','answer','question','type',
                  'content','detail','reminder','exclusion','pitfall','cue'):
        if field in item and not isinstance(item[field],str):
            raise ValueError(key+' 字段须为文本 '+field)
    if 'points' in item and (not isinstance(item['points'],list) or not item['points']
                             or not all(nonblank(x) for x in item['points'])):
        raise ValueError(key+' 自评要点应为非空文字列表')
    if 'sprint' in item:
        from sprint import validate
        validate(item)
    if 'compatible_revisions' in item:
        approved=item['compatible_revisions']
        def valid(value):
            return isinstance(value,str) and re.fullmatch('[0-9a-f]{16}',value)
        if not isinstance(approved,dict) or not all(
                valid(current) and isinstance(prior,list) and all(map(valid,prior))
                for current,prior in approved.items()):
            raise ValueError(key+' 的 compatible_revisions 应从当前题目版本映射到已核实的旧版本列表')
    if 'teacher_hints' in item and (not isinstance(item['teacher_hints'],list)
            or not all(nonblank(v) for v in item['teacher_hints'])):
        raise ValueError(key+' 课堂提示应为文字列表')
    v=item.get('variant')
    if 'variant' in item and (not isinstance(v,dict) or set(v)!={'question','answer'}
                              or not all(nonblank(x) for x in v.values())):
        raise ValueError(key+' 变式需要题目和答案')
    if kind==PRACTICE:
        if not all(nonblank(item.get(n)) for n in ('method','goal','basis','question','answer','type')):
            raise ValueError(key+' 完整练习需有目标、方法、依据、题型、问题和答案')
    elif not any(nonblank(item.get(k)) for k in ('content','question','pending','basis','exclusion','answer')):
        raise ValueError(key+' 缺少资料、线索或待核内容')
    exam=item.get('exam','').strip()
    fixed=exam in FIXED
    if level=='D' and (not nonblank(item.get('exclusion')) or item.get('pending')):
        raise ValueError(key+' 明确排除需要具体范围，未决排除请保留待定')
    if (level=='D' or fixed) and not item.get('evidence'):
        raise ValueError(key+' 明确考试断言需补可定位的出处，证据不足时请保留为建议或待核')
    if exam=='本届明确不考' and level in GRADES:
        raise ValueError(key+' 明确不考的对象不能列入 S/A+/A/B')
    if exam=='本届明确考' and level=='D':
        raise ValueError(key+' 本届明确考与明确排除冲突')
    return kind,level


def revision(card, *, legacy=False):
    # What a student has to do can change independently of the forecast.
    keys=('qid','goal','question','answer','images')
    more=('points',)
    if legacy:
        keys=(*keys[:-1],'basis','level','images')
        more=('reminder','pending','exclusion','exam','points','variant','pitfall','cue')
    fields=[card.get(k) for k in keys]
    scope={k:card[k] for k in more if card.get(k)}
    if (card.get('sprint') or {}).get('brief'):
        scope['brief']=card['sprint']['brief']
    if scope: fields.append(scope)
    if card['kind']!=PRACTICE:
        fields.extend([card['kind'],card.get('content')])
    return hashlib.sha256(json.dumps(fields,ensure_ascii=False).encode()).hexdigest()[:16]


def major(card):
    return card['kind']==PRACTICE and card['level'] in GRADES
