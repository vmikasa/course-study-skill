"""Receipt-bound timing validation. All public rows are [start_ms,end_ms,text]."""
import argparse
import os
import re
from pathlib import Path
from course import write, read, digest
from delivery import canonical, verify, pcm, lock


def norm(t):
    # Preserve signs, decimal points and operators. Ignore separators, not values.
    return re.sub(r'[\s，。…？！、；：,“”‘’!?;:]','',t).casefold()


DEFAULTS = {'anchor_ms':200,'pause_ms':5000,'span_ms':5000}


def limits(overrides=None):
    overrides={} if overrides is None else overrides
    if not isinstance(overrides,dict) or not overrides.keys()<=DEFAULTS.keys():
        raise ValueError('未知时间检查参数')
    result={**DEFAULTS,**overrides}
    if any(type(n)!=int or n<(0 if k=='anchor_ms' else 1) for k,n in result.items()):
        raise ValueError('时间检查参数须为毫秒整数，停顿和单元时长须为正')
    return result


def plan_limits(d):
    return limits(read(d/'plan.json')['settings'].get('timing_limits'))


def inspect(rows, text, duration, thresholds=None):
    config=limits(thresholds)
    if not rows or not norm(text):
        raise ValueError('空对齐结果或无有效文本')
    prev=0
    checks, safe, waiting = [], [], []
    zero=0
    # Validate the complete timeline before attempting any grouping.
    for i,(a,b,t) in enumerate(rows):
        if (type(a)!=int or type(b)!=int or not isinstance(t,str) or not t.strip()
                or not prev<=a<=b<=duration):
            raise ValueError(f'第 {i+1} 个对齐单元越界、重叠或逆序 {a}–{b} / {duration} ms')
        prev=b
    if norm(text)!=norm(''.join(row[2] for row in rows)):
        raise ValueError('对齐文字与登记稿不一致')
    # Zero-duration units never receive invented durations. Attach to a real
    # neighbouring span, preserving order. Ambiguous anchors require listening.
    for a,b,t in rows:
        if a==b:
            zero+=1
            waiting.append((a,t))
            continue
        prefix=''
        for at,word in waiting:
            before=at-safe[-1][1] if safe else float('inf')
            after=a-at
            if min(before,after)>config['anchor_ms']:
                checks.append(['anchor',at,at])
            if before<=after:
                safe[-1][2]+=word
            else:
                prefix+=word
        waiting.clear()
        safe.append([a,b,prefix+t])
    if not safe: raise ValueError('没有正时长锚点，请重对齐')
    for at,word in waiting:
        if at-safe[-1][1]>config['anchor_ms']: checks.append(['anchor',at,at])
        safe[-1][2]+=word
    prev=0
    for a,b,t in safe:
        if a-prev>=config['pause_ms']: checks.append(['pause',prev,a])
        if b-a>=config['span_ms']: checks.append(['span',a,b])
        prev=b
    if duration-prev>=config['pause_ms']: checks.append(['tail',prev,duration])
    return dict(rows=safe,zero_merged=zero,check=checks)


def context(d,i):
    p=read(d/'plan.json')
    if not 0<=i<len(p['windows']): raise ValueError('片段编号错误')
    w=p['windows'][i]
    if verify(d,p,w)!='recorded': raise ValueError('请先完成原音登记')
    path=d/(w['id']+'.heard.json')
    text=read(path)['text']
    if not text.strip(): raise ValueError('无正文窗口无需对齐')
    duration=round(len(pcm(d/(w['id']+'.wav')))/32)
    return d/(w['id']+'.timing.json'),text,duration,digest(path)


def save(d,i,rows,source,ref,device='manual'):
    path,text,duration,actual=context(d,i)
    if ref!=actual: raise ValueError('登记稿已更新，本次对齐无效')
    with lock(path.with_suffix('.lock')):
        if path.exists():
            from delivery import archive
            archive(d,dict(id=path.name.split('.')[0]),path)
        try:
            config=plan_limits(d)
            result=inspect(rows,text,duration,config)
        except (TypeError,ValueError) as exc:
            write(path,dict(state='invalid',ref=ref,reason=str(exc),raw=rows))
            raise
        data=dict(ref=ref,thresholds=config,source=source,device=device,duration=duration,raw=rows,**result)
        obj=dict(data=data,signature=canonical(data),state='pending' if data['check'] else 'ok')
        write(path,obj)
        return obj


def verify_timing(d,i):
    path,text,duration,ref=context(d,i)
    if not path.is_file(): raise ValueError('缺时间证据')
    obj=read(path)
    if obj.get('state')=='invalid': raise ValueError(obj.get('reason','无效对齐'))
    data=obj['data']
    if (ref!=data['ref'] or duration!=data['duration'] or canonical(data)!=obj['signature']
            or data.get('thresholds',DEFAULTS)!=plan_limits(d)
            or inspect(data['raw'],text,duration,plan_limits(d))!={k:data[k] for k in ('rows','zero_merged','check')}):
        raise ValueError('时间证据过期或损坏')
    if obj['state']!='ok' or (data['check'] and not obj.get('review')):
        raise ValueError('长停顿或拖尾需核实 '+obj['signature'])
    return obj


def approve(d,i,signature,note):
    path,_,_,ref=context(d,i)
    with lock(path.with_suffix('.lock')):
        obj=read(path)
        if (not note.strip() or obj.get('state')!='pending' or obj['signature']!=signature
                or obj['data']['ref']!=ref or canonical(obj['data'])!=signature):
            raise ValueError('缺少本次回听说明或结果已过期')
        write(path,dict(obj,state='ok',review=note))
        verify_timing(d,i)


def audit(d,p,states):
    result={}
    for i,w in enumerate(p['windows']):
        path=d/(w['id']+'.timing.json')
        if states[i]!='recorded': continue
        if not path.exists() and p['settings']['align']=='off': continue
        if not read(d/(w['id']+'.heard.json'))['text'].strip(): continue
        try:
            obj=verify_timing(d,i)
        except (KeyError,TypeError,ValueError,OSError) as exc:
            raise ValueError(f'窗口 {i} 对齐未通过，{exc}') from exc
        result[w['id']]=dict(signature=obj['signature'],device=obj['data']['device'],
                             review=obj.get('review'),zero_merged=obj['data']['zero_merged'])
    return result


def cpu_batch(d,indices,folder,threads=2,language='Chinese'):
    if not folder.is_dir() or not 1<=threads<=8:
        raise ValueError('请检查离线模型目录及线程数')
    os.environ.update(CUDA_VISIBLE_DEVICES='-1',HIP_VISIBLE_DEVICES='-1',
                      HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',OMP_NUM_THREADS=str(threads))
    import torch
    import numpy as np
    from qwen_asr import Qwen3ForcedAligner
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    model=Qwen3ForcedAligner.from_pretrained(str(folder.resolve()),dtype=torch.float32,
            device_map='cpu',local_files_only=True,attn_implementation='eager')
    if any(x.device.type!='cpu' for x in model.model.parameters()):
        raise RuntimeError('对齐器设备异常，停止')
    p=read(d/'plan.json')
    errors=[]
    for i in indices:
        path,text,duration,ref=context(d,i)
        src=d/(p['windows'][i]['id']+'.wav')
        wave=np.frombuffer(pcm(src),dtype='<i2').astype(np.float32)/32768
        try:
            with torch.inference_mode():
                res=model.align(audio=(wave,16000),text=text,language=language)[0]
            rows=[[round(x.start_time*1000),round(x.end_time*1000),x.text] for x in res.items]
            obj=save(d,i,rows,'Qwen3ForcedAligner',ref,'cpu')
            print(i,'cpu',obj['state'],obj['signature'],flush=True)
        except ValueError as exc:
            errors.append((i,str(exc)))
    if errors: raise ValueError(errors)


if __name__=='__main__':
    c=argparse.ArgumentParser()
    sub=c.add_subparsers(dest='op',required=True)
    for op in ('cpu','import','approve'):
        q=sub.add_parser(op)
        q.add_argument('d',type=Path)
        if op=='cpu':
            q.add_argument('folder',type=Path)
            q.add_argument('indices',type=int,nargs='+')
            q.add_argument('--threads',type=int,default=2)
            q.add_argument('--language',default='Chinese')
        else:
            q.add_argument('number',type=int)
            if op=='approve':
                q.add_argument('signature')
                q.add_argument('note')
            else:
                q.add_argument('input',type=Path)
    a=c.parse_args()
    if a.op=='cpu': cpu_batch(a.d,a.indices,a.folder,a.threads,a.language)
    elif a.op=='approve': approve(a.d,a.number,a.signature,a.note)
    else:
        x=read(a.input)
        if not x['source'].strip(): raise ValueError('注明回听时间依据')
        obj=save(a.d,a.number,x['rows'],x['source'],x['ref'])
        print(obj['state'],obj['signature'])
