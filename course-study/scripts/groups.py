"""Desktop worker dispatch and review of every adjacent pair, including within a group."""
import argparse
import json
from pathlib import Path
from course import read, write, digest
from delivery import canonical, lock, verify


def groups(d):
    manifest=read(d/'groups.json')
    p=read(d/'plan.json')
    flat=[n for ids in manifest['groups'] for n in ids]
    if (manifest['plan']!=canonical(p) or flat!=list(range(len(p['windows'])))
            or not all(manifest['groups'])):
        raise ValueError('分组计划过期、缺段或重叠')
    return manifest['groups']


DEFAULT_SIZE = 3


def plan(d,size=None,sizes=None):
    if size is None:
        if sizes is None and (d/'groups.json').exists():
            return groups(d)
        size=DEFAULT_SIZE
    p=read(d/'plan.json')
    count=len(p['windows'])
    if type(size)!=int or size<1 or not count: raise ValueError('需要正整数窗口数')
    if sizes is None:
        sizes=[min(size,count-a) for a in range(0,count,size)]
    if not sizes or any(type(v)!=int or v<1 for v in sizes) or sum(sizes)!=count:
        raise ValueError('各组必须非空，窗口数合计须与计划一致')
    start=0
    entries=[]
    for n in sizes:
        entries.append(list(range(start,start+n)))
        start+=n
    data=dict(plan=canonical(p),groups=entries)
    with lock(d/'groups.lock'):
        path=d/'groups.json'
        if path.exists() and read(path)!=data:
            raise ValueError('已有不同分组，请完成当前批次或新建独立计划')
        write(path,data)
    return groups(d)


def dispatch(d, solo=False, workers=2):
    """Plan new long GPT batches and report work to the host, without spawning here."""
    if workers not in (1,2):
        raise ValueError('并发组数选 1 或 2')
    cfg=read(d/'plan.json')
    settings=cfg.get('settings',{})
    existing=(d/'groups.json').exists()
    gpt='gpt' in str(settings.get('primary','GPT')).lower()
    if not existing:
        reason=None
        if solo: reason='本次单会话'
        elif not gpt or settings.get('source','audio')!='audio': reason='其他主听或已有材料'
        elif len(cfg['windows'])<=DEFAULT_SIZE: reason='仅一组'
        elif any(d.glob('w*.receipt.json')) or any(d.glob('w*.heard.json')):
            reason='已有未分组工作，沿用原计划'
        if reason:
            return dict(mode='single',reason=reason,workers=0)
        plan(d)
    pending=collect(d)['pending']
    capacity=0 if solo or not gpt else min(len(pending),workers)
    return dict(mode='grouped',workers=capacity,existing=existing,
                queue=[x['group'] for x in pending],groups=len(groups(d)),
                action='主会话按组委派，不重复派发正在处理的组' if capacity else
                       ('主会话沿用组号完成' if pending else '分组已完成，进入全文整合'))


def allowed(d,number,group):
    if not (d/'groups.json').exists() and group is None: return
    entries=groups(d)
    if group is None or not 0<=group<len(entries) or number not in entries[group]:
        raise ValueError('窗口不在指定组，请核对 --group')


def snapshot(d,group):
    entries=groups(d)
    if not 0<=group<len(entries): raise ValueError('无效组号')
    p=read(d/'plan.json')
    pending=[]
    refs={}
    for i in entries[group]:
        w=p['windows'][i]
        if verify(d,p,w)!='recorded':
            pending.append(i)
        else:
            refs[str(i)]=digest(d/(w['id']+'.heard.json'))
    return dict(group=group,indices=entries[group],pending=pending,refs=refs)


def finish(d,group,note):
    data=snapshot(d,group)
    if data['pending']: raise ValueError('组内缺口 '+str(data['pending']))
    if not note.strip(): raise ValueError('请写出按位置标记的交接摘要')
    write(d/'groups'/f'{group}.json',dict(data,note=note))
    return dict(group=group,complete=True)


def adjacent(p):
    return [[i-1,i,w['core'][0]] for i,w in enumerate(p['windows']) if i]


def collect(d):
    p=read(d/'plan.json')
    pending=[]
    done=[]
    seams=[]
    for g,indices in enumerate(groups(d)):
        if g:
            seams.append([indices[0]-1,indices[0],p['windows'][indices[0]]['core'][0]])
        path=d/'groups'/f'{g}.json'
        data=snapshot(d,g)
        v=read(path) if path.exists() else {}
        if not data['pending'] and v and all(v.get(k)==x for k,x in data.items()):
            note=v['note']
            entry=dict(group=g,note=note[:600],fingerprint=canonical(v))
            if len(note)>600:
                entry.update(note=entry['note']+'…',full_note=path.relative_to(d).as_posix())
            done.append(entry)
        else:
            pending.append(dict(group=g,missing=data['pending'],needs_summary=True))
    return dict(done=done,pending=pending,seams=adjacent(p),group_seams=seams,signature=canonical([p,done]))


def audit(d,review,states=None):
    data=None
    if (d/'groups.json').is_file():
        data=collect(d)
        if data['pending'] or review.get('groups')!=data['signature']:
            raise ValueError('分组交接缺失或过期，请重新 collect')
    notes=review.get('seams',{})
    if not isinstance(notes,dict): raise ValueError('接缝核查须按相邻窗口编号填写')
    for left,right,_ in adjacent(read(d/'plan.json')):
        # Existing subtitles with selected spot checks have no continuous ASR join here.
        if states is not None and not data and (states[left]!='recorded' or states[right]!='recorded'):
            continue
        note=notes.get(f'{left}-{right}')
        if not isinstance(note,str) or not note.strip(): raise ValueError(f'缺接缝核查 {left}-{right}')
    return data


if __name__=='__main__':
    c=argparse.ArgumentParser()
    sub=c.add_subparsers(dest='op',required=True)
    for op in ('dispatch','plan','work','finish','collect'):
        q=sub.add_parser(op)
        q.add_argument('d',type=Path)
        if op=='dispatch':
            q.add_argument('--solo',action='store_true')
            q.add_argument('--workers',type=int,choices=[1,2],default=2)
        if op=='plan':
            params=q.add_mutually_exclusive_group()
            params.add_argument('--size',type=int,help=f'新分组默认每组 {DEFAULT_SIZE} 窗，续跑沿用已有分组')
            params.add_argument('--sizes',type=int,nargs='+')
        if op in ('work','finish'): q.add_argument('group',type=int)
        if op=='finish': q.add_argument('note')
    a=vars(c.parse_args())
    op=a.pop('op')
    print(json.dumps(dict(dispatch=dispatch,plan=plan,work=snapshot,finish=finish,collect=collect)[op](**a),ensure_ascii=False))
