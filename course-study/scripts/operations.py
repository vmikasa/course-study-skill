"""Local cost estimates, review selection and immutable-by-convention round snapshots."""
import argparse
import json
import math
from pathlib import Path
import shutil
import tempfile
from course import digest, read, write, inside, ident, LESSONS, OUT
from delivery import canonical, lock


def footprint(path):
    return sum(p.stat().st_size for p in path.rglob('*') if p.is_file() and not p.is_symlink())


def merge(ranges,total):
    out=[]
    for a,b in sorted(ranges):
        if type(a)!=int or type(b)!=int or not 0<=a<b<=total:
            raise ValueError('复听范围或单位错误')
        if out and a<=out[-1][1]:
            out[-1][1]=max(b,out[-1][1])
        else: out.append([a,b])
    return out


def estimate(d,ranges=(),limit=None):
    p=read(d/'plan.json')
    total=p['ms']
    if limit is not None and (not math.isfinite(limit) or limit<0): raise ValueError('预算应为非负分钟')
    intervals=merge(ranges,total)
    review=sum(b-a for a,b in intervals)
    audio=sum(w['end']-w['start'] for w in p['windows'])
    size=footprint(d)
    free=shutil.disk_usage(d).free
    return dict(windows=len(p['windows']),media_ms=total,primary_with_pad_ms=audio,
                pcm_bytes=audio*32,cache_bytes=size,workspace_free_bytes=free,
                review_ms=review,review_percent=round(100*review/total,2),
                review_ranges=intervals,limit_minutes=limit,
                within_limit=limit is None or review<=limit*60000,
                warning='复听接近整课，需重新确认' if review>=total*.8 else '',
                quota='unknown')


def prepare_review(d,ranges,limit=None,full=False):
    from media import wav
    p=read(d/'plan.json')
    report=estimate(d,ranges,limit)
    if not report['review_ranges']: raise ValueError('复听清单为空')
    if not report['within_limit']: raise ValueError('超出本次复听原音预算，未切片')
    if report['warning'] and not full: raise ValueError(report['warning'])
    if digest(p['source'])!=p['sha']: raise ValueError('源文件已改变')
    folder=d/'review'/canonical([p,report['review_ranges']])[:16]
    with lock(folder/'prepare.lock'):
        files=[]
        for a,b in report['review_ranges']:
            path=folder/f'{a}-{b}.wav'
            wav(p['source'],a,b,path,p['track'])
            from delivery import pcm
            if abs(len(pcm(path))/32-(b-a))>120: raise ValueError('复听片截断')
            files.append(dict(start=a,end=b,sha=digest(path),file=path.name))
        write(folder/'selection.json',dict(plan=canonical(p),clips=files,review_ms=report['review_ms']))
    return folder


def coverage(folder, *, receipts=None):
    selection=read(folder/'selection.json')
    done,missing,check=[],[],[]
    speech,silent,unclear,invalid=[],[],[],[]
    billed_ms=0
    for c in selection['clips']:
        src=folder/c['file']
        p=src.with_suffix('.json')
        if not p.is_file():
            missing.append(c['file'])
            continue
        try:
            x=read(p)
        except ValueError:
            invalid.append(c['file'])
            continue
        if not isinstance(x,dict) or type(x.get('sent_ms',0))!=int or x.get('sent_ms',0)<0:
            invalid.append(c['file'])
            continue
        billed_ms+=x.get('sent_ms',0)
        if (not src.is_file() or digest(src)!=c['sha'] or x.get('sha')!=c['sha']
                or x.get('heard') is not True or x.get('nonce_checked') is not True
                or not isinstance(x.get('text'),str) or not isinstance(x.get('cues',[]),list)):
            invalid.append(c['file'])
            continue
        if receipts is not None:
            receipts[c['file']]=x
        interval=[c['start'],c['end']]
        done.append(interval)
        state=x.get('speech_state')
        if x['text'].strip():
            speech.append(interval)
            if x.get('uncertain') or state in ('silent','unclear'):
                check.append(c['file'])
        elif (state=='silent' and isinstance(x.get('silence_reason'),str)
              and x['silence_reason'].strip() and not x.get('uncertain') and not x.get('cues')):
            silent.append(interval)
        else:
            # A legacy explanation alone may mean either silence or distant speech.
            unclear.append(interval)
            check.append(c['file'])
    def elapsed(rows):
        return sum(b-a for a,b in rows)
    return dict(selected_ms=selection['review_ms'],received_ms=elapsed(done),
                received=done,missing=missing,invalid=invalid,needs_check=check,
                speech_ms=elapsed(speech),silent_ms=elapsed(silent),unclear_ms=elapsed(unclear),
                speech=speech,silent=silent,unclear=unclear,receipt_input_ms=billed_ms)


def freeze(root,name,delivery):
    root=root.resolve()
    delivery=inside(root,delivery)
    base=inside(root,OUT)
    if not delivery.is_dir() or not delivery.is_relative_to(base) or delivery==base:
        raise ValueError('指定本轮交付子目录')
    target=inside(root,Path('08_轮次封存')/ident(name))
    if target.exists(): raise FileExistsError(target)
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        folder=Path(temp)/'snapshot'
        manifest={}
        for sub in ['00_课程档案','04_正式字幕',LESSONS,'06_分课次复习笔记',delivery]:
            source=inside(root,sub)
            for path in sorted(source.rglob('*')):
                if not path.is_file() or path.is_symlink(): continue
                if path.suffix.lower() not in {'.json','.md','.tsv','.srt','.zip','.html','.txt','.png','.webp','.jpg','.jpeg'}: continue
                path=inside(root,path)
                name=path.relative_to(root).as_posix()
                dest=inside(folder,name)
                dest.parent.mkdir(exist_ok=True,parents=True)
                shutil.copyfile(path,dest)
                manifest[name]=digest(path)
        if not any(k.startswith(OUT+'/') for k in manifest): raise ValueError('缺交付内容')
        write(folder/'SHA256.json',manifest)
        verify(folder)
        folder.rename(target)
    return target


def verify(folder):
    manifest=read(folder/'SHA256.json')
    for name,value in manifest.items():
        if digest(inside(folder,name))!=value: raise ValueError('快照哈希不一致 '+name)
    return len(manifest)


if __name__=='__main__':
    c=argparse.ArgumentParser()
    sub=c.add_subparsers(dest='op',required=True)
    for op in ('estimate','prepare-review','coverage','freeze','verify'):
        q=sub.add_parser(op)
        if op in ('estimate','prepare-review'):
            q.add_argument('d',type=Path)
            q.add_argument('--intervals',type=Path,required=op=='prepare-review')
            q.add_argument('--minutes',type=float)
            if op=='prepare-review': q.add_argument('--full-confirmed',action='store_true')
        elif op=='freeze':
            q.add_argument('root',type=Path)
            q.add_argument('name')
            q.add_argument('delivery',type=Path)
        else: q.add_argument('folder',type=Path)
    a=c.parse_args()
    if a.op=='freeze': print(freeze(a.root,a.name,a.delivery))
    elif a.op=='verify': print(verify(a.folder))
    elif a.op=='coverage': print(json.dumps(coverage(a.folder),ensure_ascii=False))
    elif a.op=='estimate':
        print(json.dumps(estimate(a.d,read(a.intervals) if a.intervals else [],a.minutes),ensure_ascii=False))
    else:
        print(prepare_review(a.d,read(a.intervals),a.minutes,a.full_confirmed))
