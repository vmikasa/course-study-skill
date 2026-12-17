"""Segment planning, synchronized review clips and auditable subtitle release."""
import argparse
import json
import re
import subprocess
from delivery import issue, record, canonical, verify
from pathlib import Path
from course import PROFILE, LESSONS, probe, digest, read, write, ident, inside

TIME=r'(\d{2,}):([0-5]\d):([0-5]\d)[,.](\d{3})'

def stamp(t):
    return f'{t//3600000:02}:{t//60000%60:02}:{t//1000%60:02},{t%1000:03}'

def parse(text):
    out=[]
    for chunk in re.split(r'\n[ \t]*\n+',text.replace('\r','').strip().lstrip('\ufeff')):
        lines=chunk.strip().splitlines()
        if lines and lines[0].isdigit(): lines=lines[1:]
        if len(lines)<2: raise ValueError('字幕缺少时间或正文')
        m=re.fullmatch(TIME+r'\s*-->\s*'+TIME,lines[0].strip())
        if not m: raise ValueError(lines[0])
        t=list(map(int,m.groups()))
        out.append([sum(a*b for a,b in zip(t[i:i+4],[3600000,60000,1000,1])) for i in [0,4]]+
                   ['\n'.join(lines[1:]).strip()])
    return out

def srt(rows,total):
    if not rows: raise ValueError('无字幕')
    end=0
    blocks=[]
    for i,(a,b,txt) in enumerate(rows,1):
        if (type(a)!=int or type(b)!=int or not end<=a<b<=total or not txt.strip()
            or re.search(r'\n\s*\n|-->|\r|\0',txt)):
            raise ValueError(f'字幕第 {i} 条非法 {a}–{b}')
        blocks.append(f'{i}\n{stamp(a)} --> {stamp(b)}\n{txt.strip()}\n')
        end=b
    return '\n'.join(blocks)

def flag(rows,total,pause_ms=5000):
    if type(pause_ms)!=int or pause_ms<=0: raise ValueError('停顿阈值必须为正整数')
    prev=0
    for i,(a,b,t) in enumerate(rows):
        if a-prev>=pause_ms: yield [prev,a,'空白待查','']
        if a<prev or b<=a or b>total: yield [a,b,'时间异常',t]
        prev=max(prev,b)
    if total-prev>=pause_ms: yield [prev,total,'尾部待查','']

def ff(args,out):
    out.parent.mkdir(parents=True,exist_ok=True)
    tmp=out.with_name(out.stem+'.part'+out.suffix)
    subprocess.run(['ffmpeg','-v','error','-nostdin','-y',*args,'-map_metadata','-1',str(tmp)],check=True)
    tmp.replace(out)

def wav(src,a,b,out,track=0):
    if not 0<=a<b: raise ValueError('区间无效')
    ff(['-ss',str(a/1000),'-i',str(src),'-t',str((b-a)/1000),'-map',f'0:a:{track}',
        '-vn','-ar','16000','-ac','1','-c:a','pcm_s16le'],out)

DEFAULT_STEP = 180_000
DEFAULT_PAD = 3_000
DEFAULT_ADAPTIVE = True


def prepare(root,key,path,step=DEFAULT_STEP,pad=DEFAULT_PAD,track=0,overrides=None,
            adaptive=DEFAULT_ADAPTIVE,batch=None):
    cfg=read(root/PROFILE)
    path=path.resolve()
    meta=probe(path)
    if not 0<=track<meta['audio'] or meta['ms']<=0 or not 1000<=step or not 0<=pad<step:
        raise ValueError('检查音轨、长度及切片配置')
    total=meta['ms']
    opts={**cfg['settings'],**(overrides or {})}
    if opts['align'] not in ('off','qwen'): raise ValueError('检查对齐配置')
    if opts['source'] not in ('audio','local','existing') or opts['listen'] not in ('A','B','C'):
        raise ValueError('请核实转写来源和听音覆盖')
    plan=dict(course=cfg['id'],key=ident(key),source=str(path),sha=digest(path),ms=total,
              track=track,settings={k:opts[k] for k in ('source','primary','listen','reviewer','review','visuals','local','align')},
              windows=[])
    if 'timing_limits' in opts:
        from timing import limits
        plan['settings']['timing_limits']=limits(opts['timing_limits'])
    from segments import windows, levels
    if adaptive: plan['adaptive']=True
    if batch: plan['batch']=ident(batch)
    db=levels(path,track) if adaptive and total>step else None
    plan['windows']=windows(total,step,pad,db)
    import hashlib
    version=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()[:16]
    d=inside(root,Path('.cache')/key/version)
    if (d/'plan.json').exists() and read(d/'plan.json')!=plan:
        raise ValueError('计划被修改，请核查')
    write(d/'plan.json',plan)
    return d

def clip(d,number):
    plan=read(d/'plan.json')
    if not 0<=number<len(plan['windows']): raise ValueError('无效片段编号')
    w=plan['windows'][number]
    f=d/(w['id']+'.wav')
    src=Path(plan['source'])
    checksum=f.with_suffix('.sha256')
    if not f.exists() or not checksum.exists() or checksum.read_text('ascii')!=digest(f):
        wav(src,w['start'],w['end'],f,plan['track'])
        if abs(probe(f)['ms']-(w['end']-w['start']))>120:
            f.unlink()
            raise ValueError('提取音频时长异常，请核查音轨')
        write(checksum,digest(f))
    return {**w,'file':str(f.resolve()),'sha':digest(f)}

def status(d):
    p=read(d/'plan.json')
    gaps=[]
    heard=0
    states=[]
    manifest={}
    plan_hash=canonical(p)
    end=0
    for i,w in enumerate(p['windows']):
        a,b=w['core']
        if not (end==a<b and 0<=w['start']<=a<b<=w['end']<=p['ms'] and w['id']==f'w{a:010}'):
            raise ValueError('分段计划不连续或编号错误')
        end=b
        state=verify(d,p,w,plan_hash)
        states.append(state)
        if state=='recorded':
            heard+=b-a
            manifest[w['id']]=digest(d/(w['id']+'.heard.json'))
        else: gaps.append([i,a,b])
    if end!=p['ms']: raise ValueError('分段计划缺尾段')
    return dict(heard_ms=heard,total_ms=p['ms'],pending=gaps,states=states,receipts=manifest)

def map_ms(t, anchors):
    if not anchors: return t
    if len(anchors)==1: return t+anchors[0][1]-anchors[0][0]
    if any(x>=u or y>=v for (x,y),(u,v) in zip(anchors,anchors[1:])):
        raise ValueError('锚点必须递增，剪辑处请分段')
    for (x,y),(u,v) in zip(anchors,anchors[1:]):
        if x<=t<=u: return round(y+(t-x)*(v-y)/(u-x))
    raise ValueError('片段超出同步锚点，先核实偏移')

def window(d,a,b,screen=None,anchors=None):
    p=read(d/'plan.json')
    if not 0<=a<b<=p['ms']: raise ValueError('复核区间越界')
    src=Path(p['source'])
    pic=screen or src
    x,y=map_ms(a,anchors),map_ms(b,anchors)
    if x<0 or x>=y or y>probe(pic)['ms']: raise ValueError('画面区间越界')
    key=canonical([str(pic.resolve()),pic.stat().st_mtime_ns,p['track'],anchors])[:16]
    name=d/f'review-{a}-{b}-{key}'
    wav(src,a,b,name.with_suffix('.wav'),p['track'])
    if not probe(pic)['video']: return name.with_suffix('.wav')
    out=name.with_suffix('.mp4')
    parts=[a]+[i for i,j in anchors or [] if a<i<b]+[b]
    args=[]
    filters=[]
    for i,(u,v) in enumerate(zip(parts,parts[1:])):
        m,n=map_ms(u,anchors),map_ms(v,anchors)
        args+=['-ss',str(m/1000),'-t',str((n-m)/1000),'-i',str(pic)]
        filters.append(f'[{i}:v]setpts=(PTS-STARTPTS)*{v-u}/{n-m},fps=15[v{i}]')
    count=len(parts)-1
    filters.append(''.join(f'[v{i}]' for i in range(count))+f'concat=n={count}:v=1:a=0[v]')
    ff([*args,'-i',str(name.with_suffix('.wav')),'-filter_complex',';'.join(filters),
        '-map','[v]','-map',f'{count}:a','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-t',str((b-a)/1000)],out)
    write(name.with_suffix('.json'),dict(source=str(pic),start=a,end=b,anchors=anchors))
    return out

def tsv(rows):
    return '开始ms\t结束ms\t类别\t内容\n'+''.join('\t'.join(str(v).replace('\t',' ').replace('\n',' ') for v in row)+'\n' for row in rows)

def publish(d,review):
    p=read(d/'plan.json')
    root=d.resolve().parents[2]
    cfg=read(root/PROFILE)
    if cfg['id']!=p['course'] or digest(p['source'])!=p['sha']: raise ValueError('源文件或课程已变更')
    opts=p['settings']
    cov=status(d)
    if any(x not in ('recorded','pending','generated') for x in cov['states']):
        raise ValueError('试听未完成、旧版未核验或登记失效，请核查 status')
    if cov['pending'] and (opts['listen']!='A' or opts['source']=='audio'):
        raise ValueError('原音覆盖不完整')
    import groups
    cov['groups']=groups.audit(d,review,cov['states'])
    from timing import audit
    cov['alignment']=audit(d,p,cov['states'])
    if not all(review.get(k) is True for k in ['sync_checked','gaps_checked']):
        raise ValueError('需要确认同步和漏句')
    if opts['listen']=='C' and review.get('sentence_checked') is not True: raise ValueError('缺逐句复核')
    if not review.get('timing') or not review.get('source') or not review.get('review_notes'):
        raise ValueError('缺少转写、对齐或复核依据')
    rows=review['rows']
    txt=srt(rows,p['ms'])
    if parse(txt)!=rows: raise ValueError('SRT 回读不一致')
    import adjudicate
    records=adjudicate.collect(d)
    def passages(start,end):
        yield ''.join(t for a,b,t in rows if a<end and b>start)
    cov['notices']=adjudicate.audit(records,review,passages)
    cov['independent']=records
    key=ident(p['key'])
    out=inside(root,Path('04_正式字幕')/(key+'.srt'))
    report=root/LESSONS/'records'/key
    if out.exists() and out.read_text('utf-8-sig')!=txt:
        if review.get('supersedes')!=digest(out): raise ValueError('请合并已有修订并指定前版 SHA256')
        write(report/'history'/(digest(out)+'.srt'),out.read_bytes())
    evidence=dict(review=review,coverage=cov,plan=p)
    import hashlib
    version=hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest()
    write(report/'history'/(version+'.json'),evidence)
    write(report/'复核记录.tsv',tsv(list(flag(rows,p['ms'],opts.get('timing_limits',{}).get('pause_ms',5000)))+review.get('decisions',[])))
    write(report/'latest.json',evidence)
    write(out,txt)
    return out

def main():
    c=argparse.ArgumentParser()
    sub=c.add_subparsers(dest='op',required=True)
    q=sub.add_parser('prepare')
    q.add_argument('root',type=Path)
    q.add_argument('key')
    q.add_argument('path',type=Path)
    q.add_argument('--settings',type=Path)
    q.add_argument('--adaptive',action=argparse.BooleanOptionalAction,default=DEFAULT_ADAPTIVE,
                   help='默认按停顿调整切点，--no-adaptive 使用固定间隔')
    q.add_argument('--batch')
    q.add_argument('--step',type=int,default=DEFAULT_STEP,help='核心目标毫秒数，默认 %(default)s')
    q.add_argument('--pad',type=int,default=DEFAULT_PAD,help='每侧延伸毫秒数，默认 %(default)s')
    q.add_argument('--track',type=int,default=0)
    for cmd in ('clip','present','record','status','window','publish'):
        q=sub.add_parser(cmd)
        q.add_argument('d',type=Path)
        if cmd in ('clip','record','present'): q.add_argument('number',type=int)
        if cmd in ('record','publish'): q.add_argument('input',type=Path)
        if cmd=='present':
            q.add_argument('--digits',type=Path)
            q.add_argument('--group',type=int)
            q.add_argument('--redo',action='store_true')
        if cmd=='window':
            q.add_argument('a',type=int)
            q.add_argument('b',type=int)
            q.add_argument('--screen',type=Path)
            q.add_argument('--anchors',type=Path)
    q=sub.add_parser('inspect')
    q.add_argument('srt',type=Path)
    q.add_argument('ms',type=int)
    q.add_argument('--pause-ms',type=int,default=5000)
    a=c.parse_args()
    if a.op=='prepare': print(prepare(a.root,a.key,a.path,a.step,a.pad,a.track,read(a.settings) if a.settings else None,a.adaptive,a.batch).resolve())
    elif a.op=='window': print(window(a.d,a.a,a.b,a.screen,read(a.anchors) if a.anchors else None))
    elif a.op=='present': print(json.dumps(issue(a.d,a.number,a.digits,a.redo,a.group),ensure_ascii=False))
    elif a.op=='record': record(a.d,a.number,read(a.input))
    elif a.op=='publish': print(publish(a.d,read(a.input)))
    elif a.op=='inspect': print(tsv(flag(parse(a.srt.read_text('utf-8-sig')),a.ms,a.pause_ms)))
    elif a.op=='clip': print(json.dumps(clip(a.d,a.number),ensure_ascii=False))
    else: print(json.dumps(status(a.d)))
if __name__=='__main__': main()
