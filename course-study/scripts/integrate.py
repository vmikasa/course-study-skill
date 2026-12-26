"""Prepare complete window text, apply explicit overlap decisions and release a study transcript."""
import argparse
import re
from difflib import SequenceMatcher
from pathlib import Path

import adjudicate
import groups
from course import PROFILE, LESSONS, digest, ident, inside, read, write
from delivery import canonical, lock
from media import status


def present(x):
    return isinstance(x, str) and bool(x.strip())


def snapshot(d):
    p = read(d/'plan.json')
    root = d.resolve().parents[2]
    if read(root/PROFILE)['id'] != p['course'] or digest(Path(p['source'])) != p['sha']:
        raise ValueError('课程或原音已变更')
    cov = status(d)
    if cov['pending']:
        raise ValueError(f"缺少已核听原稿 {cov['pending']}，可单独整理已有资料，不能声明整课完成")
    handoff = groups.collect(d) if (d/'groups.json').exists() else None
    if handoff and handoff['pending']:
        raise ValueError('分组交接缺失或已过期')
    group_sig = handoff['signature'] if handoff else None
    windows = []
    for i, w in enumerate(p['windows']):
        f = d/(w['id']+'.heard.json')
        h = read(f)
        if digest(f) != cov['receipts'][w['id']]:
            raise ValueError('原稿已变更')
        windows.append(dict(i=i, start=w['start'], end=w['end'], core=w['core'],
                            kind=h['kind'], text=h.get('text',''),
                            silence=h.get('silence_reason',''), cues=h.get('cues',[]), notes=h.get('notes',''),
                            uncertain=h.get('uncertain',[])))
    return dict(source=canonical([p,cov['receipts'],group_sig]), groups=group_sig,
                key=ident(p['key']), windows=windows, receipts=cov['receipts'])


def prepare(d):
    source = snapshot(d)
    path = d/'integration'/source['source']
    windows = source['windows']
    review = dict(source=source['source'], seams={
        f'{i-1}-{i}':dict(drop_left='', drop_right='', note='') for i in range(1,len(windows))},
        edits=[], events=[], no_review_reason='')
    write(path/'windows.json', [{k:v for k,v in w.items() if k not in ('cues','notes','uncertain')} for w in windows])
    write(path/'clues.json', [{k:w[k] for k in ('i','cues','notes','uncertain')} for w in windows])
    if not (path/'review.json').exists():
        write(path/'review.json', review)
    return path


def plain(t):
    return re.sub(r'[\W_]+', '', t.casefold())


def join(windows, decisions):
    """Only remove explicitly identified, verbatim overlap. Never guess a time-to-text ratio."""
    expected = {f'{i-1}-{i}' for i in range(1,len(windows))}
    if not isinstance(decisions,dict) or set(decisions) != expected:
        raise ValueError('请逐一核查所有相邻接缝，含同组内部')
    raw = [w['text'].replace('⟦','').replace('⟧','') for w in windows]
    starts, ends = [0]*len(raw), list(map(len,raw))
    for i in range(1,len(raw)):
        key = f'{i-1}-{i}'
        v = decisions[key]
        if not isinstance(v,dict) or not present(v.get('note')):
            raise ValueError(key+' 缺实际接缝核查说明')
        a,b = v.get('drop_left',''),v.get('drop_right','')
        if not (isinstance(a,str) and isinstance(b,str) and raw[i-1].endswith(a) and raw[i].startswith(b)):
            raise ValueError(key+' 删除内容必须逐字匹配前窗末尾、后窗开头')
        ends[i-1] -= len(a)
        starts[i] = len(b)
        # Overlapping deletions can remove the same qualifier twice.
        left,right=plain(a),plain(b)
        hit=SequenceMatcher(None,left,right,autojunk=False).find_longest_match()
        lost=left[hit.a:hit.a+hit.size]
        ltail=plain(raw[i-1][:ends[i-1]])[-160:]
        rhead=plain(raw[i][starts[i]:])[:160]
        repeated=next((rhead[:n] for n in range(min(len(ltail),len(rhead)),1,-1)
                       if ltail.endswith(rhead[:n])), '')
        # A split word may end in a single duplicated character. Require
        # confirmation from the continuation, rather than flagging every stutter.
        if not repeated and len(rhead)>=3 and ltail.endswith(rhead[0]) and left.startswith(rhead[1:3]):
            repeated=rhead[0]
        if (len(lost)>=2 or lost in set('不没无非考仅未错') or repeated or
                (a or b) and windows[i-1]['end']<=windows[i]['start']):
            if not present(v.get('exception')):
                raise ValueError(f'{key} 疑似双删、重复或无重叠裁剪 {repeated or lost!r}，核查两侧，确有依据请写 exception')
    parts=[]
    for i,(t,a,b) in enumerate(zip(raw,starts,ends)):
        piece=t[a:b]
        if a>b or (plain(t) and not plain(piece)):
            raise ValueError(f'窗口 {i} 的正文被整段裁空或两端相交')
        parts.append(piece)
    return parts


def compose(source, review, records=None):
    if review.get('source') != source['source']:
        raise ValueError('交接、原稿或计划已改变，重新 prepare 并核对修订')
    ws=source['windows']
    parts=join(ws,review.get('seams'))
    text=''.join(parts)
    # Keep source spans through edits so a quote found elsewhere cannot
    # authenticate the wrong window or an unrelated correction.
    origin=[(i,i,False) for i,t in enumerate(parts) for _ in t]
    if not present(text):
        raise ValueError('没有可交付的课堂文字')
    for edit in review.get('edits',[]):
        if not all(present(edit.get(k)) for k in ('before','after','basis')):
            raise ValueError('逐处勘误要有原句、修订及复听或校订依据')
        old=edit['before']
        pos=text.find(old)
        if pos<0 or text.find(old,pos+1)>=0:
            raise ValueError('勘误原句不唯一或已变化，请扩展上下文')
        stop=pos+len(old)
        span=(origin[pos][0],origin[stop-1][1],True)
        origin[pos:stop]=[span]*len(edit['after'])
        text=text.replace(old,edit['after'],1)
    if not isinstance(review.get('events',[]),list):
        raise ValueError('标记应为数组')
    events=[]
    contexts=[]
    # Only ignore whitespace. A minus sign, decimal point, or letter case
    # can change a formula or a unit.
    compact=''.join(text.split())
    indices=[i for i,c in enumerate(text) if not c.isspace()]
    for e in review.get('events',[]):
        ids=e.get('windows') if isinstance(e,dict) else None
        if (not isinstance(ids,list) or not ids or
                any(type(i)!=int or not 0<=i<len(ws) for i in ids) or ids!=sorted(set(ids))):
            raise ValueError('考试线索须定位到有效的有序窗口')
        if not present(e.get('quote')) or not all(isinstance(e.get(k,''),str) for k in ('reading','pending')):
            raise ValueError('标记需要原话，备注和疑点可选')
        q=''.join(e['quote'].split())
        pos=compact.find(q)
        allowed=set(ids)
        while pos>=0:
            spans={origin[i] for i in indices[pos:pos+len(q)]}
            if (all(allowed.issuperset(range(a,b+1)) for a,b,_ in spans) and
                    (not any(edited for _,_,edited in spans) or present(e.get('basis')))):
                break
            pos=compact.find(q,pos+1)
        if pos<0:
            raise ValueError('引文与整合稿或对应来源不一致，检查丢词、定位和勘误依据')
        a,b=indices[pos],indices[pos+len(q)-1]+1
        if re.match(r'\d',q) and pos and compact[pos-1] in '+-−±.0123456789':
            raise ValueError('数值引文可能截去符号或小数，请连同原句引用')
        contexts.append(dict(before=text[max(0,a-90):a],quote=text[a:b],after=text[b:b+90]))
        events.append(dict(start=ws[ids[0]]['start'],end=ws[ids[-1]]['end'],
                           quote=e['quote'],reading=e.get('reading',''),pending=e.get('pending','')))
    data=dict(text=text,events=events,contexts=contexts,source=source['source'],
              groups=source['groups'],seams={k:v['note'] for k,v in review['seams'].items()})
    if records is not None:
        def passages(start,end):
            active=[w['i'] for w in ws if w['start']<end and w['end']>start]
            if active:
                yield ''.join(c for c,(a,b,_) in zip(text,origin) if a<=active[-1] and b>=active[0])
            for event in events:
                if event['start']<end and event['end']>start:
                    yield event['reading']
                    yield event['pending']
        data['notices']=adjudicate.audit(records,review,passages,events)
        data['independent']=records
    return data


def checked(d,review):
    source=snapshot(d)
    records=adjudicate.collect(d)
    opts=read(d/'plan.json')['settings']
    if (not records and opts.get('review','off')!='off'
            and not present(review.get('no_review_reason'))):
        raise ValueError('计划含复听但未发现记录，请登记结果或用 no_review_reason 写明未复听原因')
    return source,compose(source,review,records)


def folder(root,key):
    return inside(root,Path(LESSONS)/'records'/ident(key)/'text')


def draft(d,review):
    """Save the first pass for selecting clips. Cannot be used as a release preview."""
    data=compose(snapshot(d),review)
    path=d/'integration'/data['source']/'drafts'/canonical([review,data])
    write(path/'初稿.json',review)
    write(path/'初稿全文.txt',data['text'])
    write(path/'初稿核对.json',dict(events=data['events'],contexts=data['contexts']))
    return path


def checklist(data,token,review):
    return dict(token=token,events=data['events'],contexts=data['contexts'],
                groups=data['groups'],seams=data['seams'],rulings=review.get('rulings',{}),
                no_review_reason=review.get('no_review_reason',''),notices=data['notices'])


def preview(d,review):
    _,data=checked(d,review)
    token=canonical([review,data])
    path=d/'integration'/data['source']/token
    files={'全文.txt':data['text'],'核对.json':checklist(data,token,review)}
    for name,value in files.items():
        f=path/name
        if f.is_file():
            old=f.read_bytes().decode('utf8') if name=='全文.txt' else read(f)
            if old!=value:
                raise ValueError('已有手动修订，请核实后在 review.json 中更新')
        else:
            write(f,value)
    return path


def finish(d,review,token):
    source,data=checked(d,review)
    path=d/'integration'/data['source']/canonical([review,data])
    if (token!=path.name or not (path/'全文.txt').is_file() or not (path/'核对.json').is_file()
            or read(path/'核对.json')!=checklist(data,token,review)
            or (path/'全文.txt').read_bytes()!=data['text'].encode('utf8')):
        raise ValueError('请先 preview 并复核当前版本全文')
    root=d.resolve().parents[2]
    dest=folder(root,source['key'])
    doc=dict(key=source['key'],course=read(root/PROFILE)['id'],review=review,data=data,
             cache=d.resolve().relative_to(root).as_posix(),receipts=source['receipts'])
    version=canonical(doc)
    with lock(dest/'publish.lock'):
        f=dest/(version+'.json')
        if f.exists() and read(f)!=doc:
            raise ValueError('本地整合记录已手改，请保留修订并核查')
        write(f,doc)
        write(dest/'latest.json',dict(version=version))
    return version


def approved(root,key,version):
    dest=folder(root,key)
    if not isinstance(version,str) or not re.fullmatch('[0-9a-f]{64}',version):
        raise ValueError('缺少已核验的课堂全文版本')
    if read(dest/'latest.json')['version']!=version:
        raise ValueError(key+' 已有新版课堂全文，核对相关条目再更新引用')
    doc=read(dest/(version+'.json'))
    if canonical(doc)!=version or doc['course']!=read(root/PROFILE)['id'] or doc['key']!=key:
        raise ValueError('课堂全文记录与版本不符')
    d=inside(root,doc['cache'])
    if (d/'plan.json').is_file() and adjudicate.collect(d)!=doc['data'].get('independent',{}):
        raise ValueError('复听证据有变化，须重新裁决并更新课次版本')
    # A complete archived version remains usable after deliberate cache cleanup.
    for wid,h in doc['receipts'].items():
        f=d/(wid+'.heard.json')
        if f.exists() and digest(f)!=h:
            raise ValueError('原窗口已更新，须重核关联全文')
        if not f.exists() and (d/(wid+'.receipt.json')).exists():
            raise ValueError('原窗口正在重听或登记不完整')
    return doc['data']


def handout(data):
    def clock(ms):
        t=ms//1000
        return f'{t//3600:02}:{t//60%60:02}:{t%60:02}'
    lines=['# 课堂原话与线索','时间仅供定位，按原窗口给出。存疑处保留原读法。']
    if 'independent' in data:
        records=list(data['independent'].values())
        accepted=sum(r['state'] in ('已接收','需核查') for r in records)
        extra=sum(r['state']=='外部记录' for r in records)
        supplements=sum(map(adjudicate.supplement,records))
        lines.append(f'复听记录按条计，可有重叠。有效收音回执 {accepted} 条，外部听辨记录 {extra-supplements} 条，'
                     f'查图及综合核查 {supplements} 条，缺失或无效 {len(records)-accepted-extra} 条。')
        notices=[]
        for note in sorted(data['notices'],key=lambda n:(n['pending'],n['start'])):
            if notices and notices[-1]['pending']==note['pending'] and note['start']<=notices[-1]['end']:
                notices[-1]['end']=max(notices[-1]['end'],note['end'])
            else:
                notices.append(dict(note))
        for note in sorted(notices,key=lambda n:n['start']):
            lines.append(f"约 {clock(note['start'])}–{clock(note['end'])} 待核　"+note['pending'])
    for e in data['events']:
        lines.extend([f"## 约 {clock(e['start'])}–{clock(e['end'])}",
                      '原话　'+e['quote']])
        if e.get('reading'): lines.append('备注　'+e['reading'])
        if e['pending']: lines.append('待核　'+e['pending'])
    lines.extend(['## 整合全文',data['text']])
    return '\n\n'.join(lines)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ops=ap.add_subparsers(dest='op',required=True)
    for op in ('prepare','draft','register','reconcile','preview','finish'):
        cmd=ops.add_parser(op)
        cmd.add_argument('d',type=Path)
        if op!='prepare':cmd.add_argument('review',type=Path)
        if op=='finish':cmd.add_argument('token')
    args=ap.parse_args()
    if args.op=='prepare':print(prepare(args.d))
    elif args.op=='draft':print(draft(args.d,read(args.review)))
    elif args.op=='register':print(adjudicate.register(args.d,read(args.review)))
    elif args.op=='reconcile':print(adjudicate.reconcile(args.d,read(args.review)))
    elif args.op=='preview':print(preview(args.d,read(args.review)))
    else:print(finish(args.d,read(args.review),args.token))
