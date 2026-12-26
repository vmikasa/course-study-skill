"""Link independent review clips and dated external listening notes to final decisions."""
from course import digest, ident, inside, read, write
from delivery import canonical, lock
from operations import coverage


def nonempty(value):
    return isinstance(value,str) and bool(value.strip())


def validate_note(note,total):
    if not isinstance(note,dict):
        raise ValueError('每份外部听辨记录应为对象')
    start,end=note.get('start'),note.get('end')
    if (type(start)!=int or type(end)!=int or not 0<=start<end<=total
            or not all(nonempty(note.get(k)) for k in ('source','text'))):
        raise ValueError('外部听辨记录须注明来源、原话或疑点、有效的原音起止毫秒')
    return ident(note.get('id'))


def register(d,notes):
    """Archive supplementary testimony, never fabricate a verified audio receipt."""
    p=read(d/'plan.json')
    if not isinstance(notes,list) or not notes:
        raise ValueError('请提供非空的外部听辨记录数组')
    dest=inside(d,'review/notes')
    batch={}
    for note in notes:
        key=validate_note(note,p['ms'])
        if key.casefold() in batch:
            raise ValueError('重复的外部听辨编号')
        batch[key.casefold()]=(dest/(key+'.json'),dict(plan=canonical(p),note=note))
    with lock(dest/'register.lock'):
        for path,item in batch.values():
            if path.exists() and read(path)!=item:
                raise ValueError('已有不同的听辨记录，请另取新编号并说明修订关系')
        for path,item in batch.values():
            if not path.exists():
                write(path,item)
    return dest


def collect(d):
    """Discover every selected clip, including missing/invalid results, in this plan."""
    p=read(d/'plan.json')
    fingerprint=canonical(p)
    base=inside(d,'review')
    records={}
    for f in sorted((base/'notes').glob('*.json')):
        item=read(inside(base,f.resolve()))
        note=item['note']
        if item['plan']!=fingerprint or f.stem!=validate_note(note,p['ms']):
            raise ValueError('外部听辨记录与当前课次计划不符')
        records['note/'+f.stem]=dict(state='外部记录',start=note['start'],end=note['end'],result=note)
    for folder in sorted(base.glob('*')):
        if not folder.is_dir() or folder.name=='notes':
            continue
        selection=inside(base,(folder/'selection.json').resolve())
        if not selection.is_file():
            if any(folder.glob('*.json')):
                raise ValueError('复听回执缺少选片清单 '+folder.name)
            continue
        s=read(selection)
        ranges=[[c['start'],c['end']] for c in s['clips']]
        if (s['plan']!=fingerprint or not ranges or canonical([p,ranges])[:16]!=folder.name
                or len(set(map(tuple,ranges)))!=len(ranges)):
            raise ValueError('复听清单与当前课次计划不符')
        for c in s['clips']:
            a,b=c['start'],c['end']
            if not 0<=a<b<=p['ms'] or c['file']!=f'{a}-{b}.wav':
                raise ValueError('复听清单片段错误')
            inside(base,(folder/c['file']).resolve())
            inside(base,(folder/c['file']).with_suffix('.json').resolve())
        receipts={}
        report=coverage(folder,receipts=receipts)
        for c in s['clips']:
            name=c['file']
            result=(folder/name).with_suffix('.json')
            if name in report['missing']:
                state,obj='缺失',None
            elif name in report['invalid']:
                state,obj='无效',dict(digest=digest(result))
            else:
                state='需核查' if name in report['needs_check'] else '已接收'
                obj=receipts[name]
            key=folder.name+'/'+result.stem
            records[key]=dict(state=state,start=c['start'],end=c['end'],sha=c['sha'],result=obj)
    # Resolve in order: blind receipt -> visual note -> contextual replay.
    for link in ('visual_for','after_visual'):
        for item in records.values():
            note=item['result']
            if item['state']=='外部记录' and link in note:
                parent=records.get(note[link])
                if not parent or parent['state']=='无效' or canonical(parent)!=note.get('original'):
                    item['state']='无效'
    return records


def supplement(item):
    note=item.get('result') or {}
    return item['state']=='外部记录' and ('visual_for' in note or note.get('kind') in ('visual','context'))


def reconcile(d,draft):
    """Keep the first pass intact. Only show independent evidence in this second pass."""
    records=collect(d)
    if not records:
        raise ValueError('无复听清单或外部记录。按实际情况在初稿中说明未复听原因即可')
    folder=d/'integration'/'second'/canonical([draft,records])
    decisions={}
    previous=draft.get('rulings',{})
    for key,item in records.items():
        prior=previous.get(key,{})
        decisions[key]=(prior if prior.get('evidence')==canonical(item) else
                        dict(evidence=canonical(item),action='',reason='',target='',pending=''))
    final=dict(draft,rulings=decisions)
    final.pop('no_review_reason',None)
    with lock(folder/'prepare.lock'):
        write(folder/'初稿.json',draft)
        write(folder/'复听证据.json',records)
        if not (folder/'final.json').exists():
            write(folder/'final.json',final)
    return folder


def audit(records,review,local_text,events=None):
    """Validate coverage and trace adopted language. Semantic decisions belong to the reviewer."""
    rulings=review.get('rulings',{})
    if not isinstance(rulings,dict) or set(rulings)!=set(records):
        raise ValueError('复听记录未逐条处理或清单已变，请重新 reconcile')
    if records and review.get('no_review_reason'):
        raise ValueError('已有复听清单，请逐条处理')
    notices=[]
    for key,item in records.items():
        row=rulings[key]
        if not isinstance(row,dict) or row.get('evidence')!=canonical(item):
            raise ValueError(key+' 复听记录已变，请重新 reconcile')
        action=row.get('action')
        if action not in ('采纳','部分采纳','保留原稿','存疑') or not nonempty(row.get('reason')):
            raise ValueError(key+' 缺复听决定或理由')
        if item['state'] in ('缺失','无效') and action!='存疑':
            raise ValueError(key+' 回执缺失或无效，只能存疑')
        start,end=item['start'],item['end']
        if action in ('采纳','部分采纳'):
            target=row.get('target')
            if not nonempty(target) or not any(''.join(target.split()) in ''.join(t.split())
                                               for t in local_text(start,end)):
                raise ValueError(key+' 采纳的文字须能在对应区间的最终稿或考试判断中找到')
            if events is not None and supplement(item) and not any(
                    e['start']<end and e['end']>start and
                    ''.join(target.split()) in ''.join(e['reading'].split()) for e in events):
                raise ValueError(key+' 请把采纳的补充写进对应原话的 reading，target 引用该批注，供后续章节回查')
        if action in ('存疑','部分采纳'):
            if not nonempty(row.get('pending')):
                raise ValueError(key+' 请注明仍未确定的内容及影响')
            notices.append(dict(start=start,end=end,pending=row['pending']))
    return notices
