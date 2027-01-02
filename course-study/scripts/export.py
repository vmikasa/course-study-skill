"""Render a reviewed, allowlisted course snapshot. Never package the source tree."""
import argparse
import base64
import hashlib
import io
import json
import re
import shutil
import warnings
import zipfile
import synthesis
import exam
import package_check
import sprint
from pathlib import Path
from urllib.parse import quote
from evidence import verified_note, check_correction
from course import PROFILE, LESSONS, OUT, read, write, ident, inside, digest
from items import GRADES, ORDER, PRACTICE, classify, major, merge_items, revision, nonblank

ASSETS=Path(__file__).resolve().parents[1]/'assets'
GUIDE="""Codex 本地使用时，将 ZIP 解压到独立课程目录，以该目录打开新会话。可以直接说“带我复习这门课”。换包时保留旧目录，请导师核对课程后接续你的个人档案和完整进度。

网页端可在一个课程项目里使用。不能读取 ZIP 时，解压后先提供 START_HERE.md、课程资料.md、考试信息.md、个人记录和相关原件，再按需补充其余材料。可用下面这段项目指令。

请按 START_HERE.md 担任我的备考导师。首次备考先从全课资料独立判断考法和深度，再对照包内分析，结合我的目标与时间商量复习安排。续学接着最新进度。实际讲练、查证和节奏由你根据我的表现调整。

换会话请带上最新进度或交接摘要。静态课程包中的进度是导出时的快照。可从离线手册导出最新进度，也可将各章单独产生的进度增量依次导入手册。
"""
def sha(x):
    return hashlib.sha256(x).hexdigest()

def formula_images(content):
    """Render delimited math locally when available. Keep unsupported source intact."""
    expressions=re.compile(r'(?<!\\)(\${1,2})([^$\n]+?)\1|\\\((.+?)\\\)|\\\[(.+?)\\\]')
    images={}
    for m in expressions.finditer(content):
        if m[0] in images: continue
        try:
            from matplotlib import mathtext, rc_context
            buf=io.BytesIO()
            expr=(m[2] or m[3] or m[4]).strip()
            with rc_context({'text.usetex':False}):
                mathtext.math_to_image('$'+expr+'$',buf,dpi=216,format='png')
            images[m[0]]=base64.b64encode(buf.getvalue()).decode()
        except ImportError:
            warnings.warn('本机无可用的 Matplotlib，公式保留原文。请提供可直接阅读的写法或高清原图。')
            break
        except (ValueError,RuntimeError,OverflowError,OSError):
            warnings.warn('有未渲染的公式，请核对手册并改用可读写法或原图。')
    return images


def safe(s):
    return re.sub(r'[\x00-\x1f<>:"/\\|?*]', '_',s)[:74].strip(' .') or '课程'

def validate_progress(p,cid):
    if p.get('delta') is True:
        raise ValueError('请在离线手册先合并章节增量，再导出完整进度。')
    if p.get('course')!=cid or p.get('version')!=1 or not isinstance(p.get('items'),dict):
        raise ValueError('不匹配的课程或进度格式')
    for k,obj in p['items'].items():
        ident(k)
        if not isinstance(obj,dict) or obj.get('state','') not in ('','掌握','未掌握'):
            raise ValueError('进度项格式异常')
    return p

def load_course(root,progress=None,*,no_progress=False):
    root=root.resolve()
    c=read(root/PROFILE)
    plan=synthesis.active(root)
    c.pop('_map',None)
    ident(c['id'])
    docs=[]
    cards={}
    images={}
    seen=set()
    sources={}
    notices=c.get('notices',[])
    if not isinstance(notices,list) or not all(nonblank(x) for x in notices):
        raise ValueError('课程通知须为非空文字列表')
    for f in sorted((root/LESSONS).glob('*.json')):
        doc=read(f)
        key=ident(doc['id'])
        if key in seen: raise ValueError('课次编号重复')
        seen.add(key)
        doc.setdefault('chapter',doc.get('title'))
        if not all(nonblank(doc.get(k)) for k in ('title','chapter')):
            raise ValueError(key+' 缺标题或章节')
        doc.setdefault('content','')
        # Only an explicitly linked edition is eligible. Never scan the private raw archive.
        doc.pop('_handout',None)
        if 'transcript' in doc:
            from integrate import approved, handout
            doc['_handout']=handout(approved(root,key,doc['transcript']))
        if not isinstance(doc['content'],str) or not isinstance(doc.get('cards',[]),list):
            raise ValueError(key+' 讲义或条目格式有误')
        if not doc.get('cards') and not doc['content'].strip() and not doc.get('_handout') and not nonblank(doc.get('exam_text')):
            raise ValueError(key+' 缺材料或可整理的条目')
        doc['linked']=[]
        docs.append(doc)
        for item in doc.get('cards',[]):
            k=ident(item['id'])
            if k in doc['linked']: raise ValueError(k+' 在同一课次重复')
            sources.setdefault(k,[]).append((doc,item))
            doc['linked'].append(k)
    if plan and plan.get('mode')==exam.MODE:
        linked={ref.split('/')[0] for t in plan['topics'] for ref in t['sources']}
        # A lecture need not yield a question. Keep its source if the chapter is in this edition.
        scope={ch['title'] for ch in plan['chapters'] if ch['coverage']!='缺资料'}
        docs=[d for d in docs if d['id'] in linked or
              (scope.intersection(synthesis.chapters({},d)) and
               (d.get('_handout') or nonblank(d.get('exam_text'))))]
    prepared={}
    if plan is not None:
        c['_map'],resolved=synthesis.validate(root,plan)
        if plan.get('review_chapters'):
            raise ValueError('还有待复核章节，请核对后更新方案的 review_chapters 并重新发布。'+'、'.join(plan['review_chapters']))
        by_lesson={doc['id']:doc for doc in docs}
        for doc in docs: doc['linked']=[]
        for k,(item,topic,refs,scope) in resolved.items():
            lessons=synthesis.unique(r.split('/')[0] for r in refs)
            for lid in lessons: by_lesson[lid]['linked'].append(k)
            prepared[k]=(item,dict(chapter=scope[0],chapters=scope,
                                    lessons=lessons,topic=topic['id'],sources=refs))
    else:
        if len(docs)>1:
            c['limitations']=[*c['limitations'],'课次汇编预览，尚未综合全课的重复考点、冲突和章节优先级。']
        for k,records in sources.items():
            names=synthesis.unique(n for d,it in records for n in synthesis.chapters(it,d))
            item=merge_items([{k:v for k,v in it.items() if k not in ('chapter','chapters')}
                              for doc,it in records])
            prepared[k]=(item,dict(chapter=names[0],chapters=names,lessons=[d['id'] for d,_ in records]))
    for k,(item,location) in prepared.items():
        kind,level=classify(item)
        if kind==PRACTICE or item.get('qid'): ident(item.get('qid'))
        card={name:item[name] for name in ('id','qid','title','method','goal','basis','question',
              'answer','type','evidence','reminder','detail','pending','exclusion','exam','content','points','cue','pitfall','variant','sprint') if name in item}
        card.update(kind=kind,level=level,images=[])
        if c.get('_map',{}).get('exam'):
            card['forecast']=c['_map']['exam']['decisions'][k]
            linked=item.get('teacher_hints') or c['_map']['exam']['teacher_hints'].get(k)
            if linked:
                card['teacher_hints']=linked
        check_correction(root,item)
        if item.get('images'):
            note=verified_note(root,item) if c['settings']['visuals'] else '未进行独立核图。'
            if note: card['basis']=(card.get('basis','')+'　'+note).strip()
        for img in item.get('images',[]):
            src=inside(root,img['path'])
            ext=src.suffix.lower()
            if ext not in ('.png','.jpg','.jpeg','.webp') or not img['caption'].strip():
                raise ValueError('请使用有图意说明的 PNG、JPEG 或 WebP')
            data=src.read_bytes()
            if not (data.startswith((b'\x89PNG',b'\xff\xd8')) or data[8:12]==b'WEBP'):
                raise ValueError('图片文件无效')
            ref=sha(data)[:20]+ext
            images[ref]=data
            figure = dict(ref=ref,caption=img['caption'])
            if 'role' in img:
                if img['role'] not in ('question','answer','reference'):
                    raise ValueError(k+' 图片用途须为 question、answer 或 reference')
                figure['role']=img['role']
            if nonblank(img.get('text')):
                figure['text'] = img['text'].strip()
            card['images'].append(figure)
        card['revision']=revision(card)
        if major(card):
            # v0.4.0 included priority in its hash. Recognise unchanged older work.
            legacy=[revision(dict(card,level=g),legacy=True) for g in GRADES]
            # Equivalence is reviewed for one specific version of this exercise.
            prior=item.get('compatible_revisions',{}).get(card['revision'],[])
            card['legacy_revisions']=list(dict.fromkeys(legacy+prior))
        card.update(location)
        cards[k]=card
    if not docs and not notices: raise ValueError('还没有课程材料或通知')
    corrections=root/LESSONS/'evidence'/'corrections'
    if any(p.stem not in cards for p in corrections.glob('*.json')):
        raise ValueError('有核听记录的题目已移除或更名，请先核对关联')
    qids=[v['qid'] for v in cards.values() if v.get('qid')]
    if len(set(qids))!=len(qids): raise ValueError('题号重复')
    progress=progress or root/'00_课程档案/进度.json'
    state=validate_progress(read(progress),c['id']) if not no_progress and progress.exists() else dict(course=c['id'],version=1,items={})
    return c,docs,cards,images,state

def ranked(cards,state,personal):
    def key(v):
        entry=state['items'].get(v['id'],{})
        stale=bool(entry and entry.get('revision') not in [v['revision'],*v.get('legacy_revisions',[])])
        weak=stale or entry.get('wrong') or entry.get('state')=='未掌握'
        return (ORDER.index(v['level']),0 if personal and weak else 1)
    return sorted(cards.values(),key=key)

def describe(x,depth,links=True,*,quick=False):
    label=x['level'] if x['kind']==PRACTICE else x['kind']+' · '+x['level']
    lines=[f"### {label} · {x['title']} 〔{x['id']}〕"]
    if quick and x['kind']==PRACTICE:
        reply=x.get('sprint',{}).get('brief') or x['answer']
        lines.extend([f"**{x['qid']}**　{x['question']}",*exam.figures(x,True,links),
                      '**参考答案**\n\n'+reply,*exam.figures(x,False,links)])
        if x.get('pending'): lines.append('考试信息待核　'+x['pending'])
        return '\n\n'.join(lines)+'\n'
    learning=' · '.join(x[k] for k in ('method','goal') if x.get(k))
    if learning: lines.append(learning)
    if x.get('sprint') and 'minutes' in x['sprint']:
        lines.append(sprint.time_label(x))
    if x.get('content'): lines.append(x['content'])
    if x.get('forecast') in ('支持','推断'): lines.append('**分级依据**　'+('综合推断' if x['forecast']=='推断' else '有出题线索'))
    if x.get('exam'): lines.append('**考试判断**　'+x['exam'])
    if x.get('basis'): lines.append('**依据**　'+x['basis'])
    if x.get('teacher_hints'):
        lines.append('**课堂命题提示**　'+'　'.join(x['teacher_hints']))
    if x.get('exclusion'): lines.append('仅明确排除　'+x['exclusion'])
    if x.get('pending'): lines.append('待核　'+x['pending'])
    if x['kind']!=PRACTICE and x.get('question'): lines.append(x['question'])
    if depth!='A':
        if x['kind']==PRACTICE:
            lines.append(exam.practice_text(x,links))
        elif x.get('answer'): lines.append('已有材料　'+x['answer'])
        if x.get('reminder'): lines.append('教师提醒　'+x['reminder'])
        if x['kind']!=PRACTICE:
            lines.extend(exam.figures(x,True,links))
            lines.extend(exam.figures(x,False,links))
        if depth=='C' and x.get('detail'): lines.append(x['detail'])
    if x.get('decision') and depth!='A': lines.append('综合判断　'+x['decision'])
    if x.get('topic'): lines.append('知识点　'+x['topic']+'　'+' / '.join(x['chapters'])+'　来源课次　'+'、'.join(x['lessons']))
    if x['evidence']: lines.append('依据位置　'+'　/ '.join(x['evidence']))
    return '\n\n'.join(lines)+'\n'


def supplemental(course,docs):
    blocks=[dict(title='课程通知',text=x) for x in course['notices']]
    blocks.extend(dict(title=d['title'],text=d['content']) for d in docs
                  if d['content'].strip() and not d['linked'])
    return blocks



def chapter_heading(section):
    return (f"**{section['title']} · {section['priority']}**　{section['coverage']}\n\n"
            f"{section['focus']}\n\n复习依据　{section['reason']}"+
            ('\n\n练习提示　'+section['practice_tip'] if section.get('practice_tip') else ''))


def exam_brief(c):
    """Only publish the approved summary and notices, never the raw exam_context."""
    summary=(c.get('_map') or {}).get('exam_info')
    lines=['# '+c['name']+' · 考试信息']
    if summary:
        lines+=['## 备考摘要',summary]
    if c['notices']:
        lines+=['## 课程通知',*c['notices']]
    if not summary and not c['notices']:
        lines.append('本包没有单独整理的考试要求。可回查章节依据，未提及的内容不能据此排除。')
    profile=c.get('profile')
    if not summary and isinstance(profile,dict) and profile.get('exam_context'):
        warnings.warn('本地有考试背景，方案未提供 exam_info。请整理可分享的要点后重新发布，私人记录未自动打包。')
    lines.append('往年题、随堂测试和练习题型不能直接当作本届安排。若收到更新的通知，请核对日期和适用范围。')
    lines.append('回到[课程总览](课程总览.md)查看各章依据。')
    return '\n\n'.join(lines)+'\n'


def chapter_files(files,c,docs,cards,package,manual):
    roadmap=c.get('_map')
    topics=roadmap['topics'] if roadmap else []
    formal=bool(roadmap and roadmap.get('exam'))
    def eligible(x):
        return not formal or major(x) or x.get('forecast')=='待核' or x['kind'] in ('待查问题','资料')
    if roadmap:
        sections=roadmap['chapters']
        files['知识点与章节.json']=json.dumps(roadmap,ensure_ascii=False,indent=2)
    else:
        names=synthesis.unique(n for d in docs for n in synthesis.chapters({},d))
        names=synthesis.unique(names+[n for card in cards.values() for n in card['chapters']])
        sections=[dict(title=n) for n in names]
    paths={sec['title']:f'章节/{i:02d}/教学资料.md' for i,sec in enumerate(sections,1)}
    files['考试信息.md']=exam_brief(c)
    advice=[f"# {c['name']} · 本课带学建议",'制作时的观察和建议，供独立备课后对照。以学生实际确认的约定为准。']
    if roadmap and roadmap.get('teaching'):
        advice.append(roadmap['teaching'])
    else:
        advice.append('暂无单独撰写的带学建议。先核对[考试信息](考试信息.md)和已有资料，以下仅沿用已有整理。')
        if roadmap: advice.append(roadmap['overview'])
    advice.append('从[课程总览](课程总览.md)确认实际随包的课件。章节提及的原件可能另交。')
    for sec in sections:
        tip=sec.get('practice_tip') or sec.get('focus')
        if tip:
            name=sec['title']
            advice.append(f"## [{name}]({paths[name]})\n\n{tip}")
    files['本课带学建议.md']='\n\n'.join(advice)
    overview=[f"# {c['name']}",'[考试信息与通知](考试信息.md)','[本课带学建议](本课带学建议.md)',c['outline']]
    if formal and manual:
        overview.append(exam.guide([x for x in cards.values() if major(x)]))
    if roadmap:
        overview.extend(['## 全课分析与依据（供复核）',roadmap['overview']])
    if c['limitations']: overview+=['## 资料边界',*c['limitations']]
    overview+=['## 考试通知',*(c['notices'] or ['未提供独立通知']),'## 章节']
    lectures={}
    recordings={}
    for doc in docs:
        lid=doc['id']
        links=[lid+'　'+doc['title']]
        if package!='A':
            # Export the registered text, never the raw directory or student profile.
            text=doc.get('_handout')
            if not text and nonblank(doc.get('exam_text')):
                text='# '+doc['title']+' · 导入字幕\n\n'+doc['exam_text']
            if text:
                if nonblank(doc.get('marks')):
                    text+='\n\n## 随课标记（与原话分开）\n\n'+doc['marks']
                recording='课堂原话/'+lid+'.md'
                files[recording]=text
                recordings[lid]=recording
                links.append(f'[课堂原话与线索](../../{recording})')
        if roadmap and doc['content'].strip() and (package!='A' or not doc.get('cards')):
            ref='课次资料/'+lid+'.md'
            files[ref]='# '+doc['title']+'\n\n原课次记录。跨课修订及范围以课程总览和综合章节为准。\n\n'+doc['content']
            links.append(f'[原课次资料](../../{ref})')
        lectures[lid]='　'.join(links)

    def show(card):
        return describe(card,'B' if package=='A' else 'C').replace('](../图片/','](../../图片/')
    def link(name):
        return f'[{name}](../../{paths[name]})'
    decisions=[]
    for sec in sections:
        name=sec['title']
        ref=paths[name]
        body=['# '+name,'[全课考试信息](../../考试信息.md) · [本课带学建议](../../本课带学建议.md)']
        if formal and manual:
            scoped=[v for v in cards.values() if major(v) and name in v['chapters']]
            files[ref.replace('教学资料.md','会话接力.md')]=sprint.handoff(c['id'],name,scoped)
            body.append('[本章用时与进度交接](会话接力.md)')
        if roadmap:
            intro=chapter_heading(sec)
            overview.append(intro.replace('**'+name+' ·','**['+name+']('+ref+') ·',1))
            body.append(intro)
            if sec['coverage']=='缺资料':
                body.append('该章资料尚缺，不能据此判断为非重点。')
            for topic in topics:
                names=topic['chapters']
                if name not in names or not any(eligible(cards[k]) for k in topic['items']): continue
                tid=topic['id']
                label=f"{topic['title']} 〔{tid}〕"
                local=[cards[k] for k in topic['items'] if cards[k]['chapter']==name and eligible(cards[k])]
                shared=[f"跨章同题　{v['qid']} · {v['title']}　见 "+link(v['chapter'])
                        for v in (cards[k] for k in topic['items'])
                        if major(v) and name in v['chapters'] and v['chapter']!=name]
                if name!=names[0]:
                    body.append(f"↗ {label}　详见 "+link(names[0]))
                    body.extend(shared)
                    for card in local:
                        body.append(show(card))
                    if local:
                        origins=synthesis.unique(lid for v in local for lid in v['lessons'])
                        body.append('来源课次\n\n'+'\n\n'.join(lectures[lid] for lid in origins))
                    continue
                body.append('## '+label)
                if topic.get('summary') and not any(v.get('content')==topic['summary'] for v in local):
                    body.append(topic['summary'])
                if topic.get('decision'):
                    body.append('综合判断　'+topic['decision'])
                if topic.get('pending'):
                    body.append('待核　'+topic['pending'])
                if len(names)>1:
                    body.append('关联章节　'+'、'.join(link(n) for n in names[1:]))
                body.extend(shared)
                for card in local:
                    body.append(show(card))
                origins=synthesis.unique(r.split('/')[0] for r in topic['sources'])
                body.append('来源课次\n\n'+'\n\n'.join(lectures[lid] for lid in origins))
                decisions.append('\n\n'.join(x for x in [
                    '## '+label,topic.get('decision'),topic.get('pending'),
                    '来源　'+'、'.join(topic['sources']),'关联条目　'+'、'.join(topic['items'])] if x))
        else:
            overview.append(f'- [{name}]({ref})')
            for d in docs:
                if name in synthesis.chapters({},d) or any(name in cards[k]['chapters'] for k in d['linked']):
                    body.append(lectures[d['id']])
                    if name==synthesis.chapters({},d)[0] and d['content'] and (package!='A' or not d['linked']):
                        body.append(d['content'])
            for v in cards.values():
                if name==v['chapter']:
                    body.append(show(v))
                elif name in v['chapters']:
                    body.append(v['title']+'　详见 '+link(v['chapter']))
        sources=[f'[{d["id"]} · {d["title"]}](../../{recordings[d["id"]]})' for d in docs
                 if d["id"] in recordings and name in synthesis.chapters({},d)]
        if sources:
            body+=['## 回查课堂原文','　'.join(sources)]
        files[ref]='\n\n'.join(body)
    if decisions:
        files['证据/跨课综合.md']='\n\n'.join(decisions)
    if recordings:
        overview+=['## 课堂原话与线索',*[f'- [{lid}]({path})' for lid,path in recordings.items()]]
    if package=='A':
        overview.append('精简包不附课堂全文。需要核对时请用标准包或完整包。')
    files['课程总览.md']='\n\n'.join(overview)


def courseware_files(root,c):
    """Only the agent's reviewed handoff directory, never the mixed source folder."""
    folder=root/'02_课件与教材'/'带学课件'
    if folder.resolve()!=folder:
        raise ValueError('带学课件目录不能使用链接')
    decks={'.pdf','.ppt','.pptx'}
    files={}
    if folder.is_dir():
        for p in sorted(folder.iterdir()):
            if p.name.startswith(('.','~$')) or not p.is_file(): continue
            if p.suffix.lower() not in decks and p.name!='复习大纲.md' and not p.name.endswith('.检索.md'): continue
            if p.is_symlink(): raise ValueError('带学课件不能使用文件链接')
            files['课件/'+p.name]=p
    stems={p.stem for p in files.values() if p.suffix.lower() in decks}
    for p in files.values():
        if p.name.endswith('.检索.md') and p.name.removesuffix('.检索.md') not in stems:
            raise ValueError(f'检索稿缺少同名课件 {p.name}')
    if not stems and any(Path(i['path']).suffix.lower() in decks for i in c.get('inventory',[])):
        warnings.warn('档案有 PDF 或演示文稿，带学课件目录为空或仅含文字大纲。请核对是否漏放整套课件。')
    return files


def original_files(root):
    """Only deliberately selected originals. Preserve context and relative links."""
    folder=root/'02_课件与教材'/'随包原件'
    allowed={'.md','.txt','.pdf','.ppt','.pptx','.png','.jpg','.jpeg','.webp','.srt','.vtt','.csv'}
    files={}
    def collect(path):
        if path.is_symlink() or path.resolve()!=path:
            raise ValueError('随包原件不能使用链接 '+path.name)
        if path.is_dir():
            for child in sorted(path.iterdir()):
                if not child.name.startswith(('.','~$')):
                    collect(child)
        elif path.is_file():
            if path.suffix.lower() not in allowed or path.name.lower() in ('agents.md','agents.override.md'):
                raise ValueError('请核对随包原件类型或移出目录 '+path.name)
            name='原件/'+path.relative_to(folder).as_posix()
            if path.suffix.lower() in ('.md','.txt','.srt','.vtt','.csv'):
                check_portable(name,path.read_text('utf-8-sig'))
            files[name]=path
    if folder.exists() and not folder.is_dir(): raise ValueError('随包原件应为目录')
    collect(folder)
    return files


def source_index(files):
    lines=['# 课程资料','先从[考试信息](考试信息.md)核对通知和出处。留意摘要、随课标记与原话的区别。']
    for prefix in ('课堂原话','课件','原件','附录','课次资料'):
        names=sorted((k for k in files if k.startswith(prefix+'/')), key=lambda k:(k!='原件/索引.md',k))
        if not names: continue
        lines.append('## '+prefix)
        for name in names:
            label=name.split('/',1)[1].replace('[',r'\[').replace(']',r'\]')
            lines.append(f'- [{label}]({quote(name)})')
    if not any(k.startswith('课堂原话/') for k in files):
        lines.append('未附课堂全文。可查课程总览和章节资料，说明判断局限。')
    return '\n'.join(lines)+'\n'


def check_portable(name, text):
    """Catch common local paths in the handoff. Never rewrite the learner's words."""
    # A one-letter quantity followed by a TeX command and a ratio can resemble a drive.
    text=re.sub(r'([a-zA-Z]):(?=\\[a-zA-Z]+[ \t]*=[ \t]*\d+(?:\.\d+)?[ \t]*:[ \t]*\d)',r'\1 ',text)
    local=re.search(r'(?i)\bfile://|(?<![a-z0-9_])[a-z]:[\\/]|\\\\[^\\/\s]+\\|(?<![\w./])/(?:home|Users|mnt)/',text)
    if local:
        line=text.count('\n',0,local.start())+1
        raise ValueError(f'{name} 第 {line} 行疑似本机路径，请在交付副本中改用包内相对位置或资料名和页码')


def learner_notes(folder, reviewed=False):
    """Only an explicitly selected, curated learner folder can supply extra files."""
    notes={}
    paths=(folder/'我的学习档案.md',folder/'我的补充需求.md')
    if reviewed:
        if (folder/'START_HERE.md').exists() or (folder/'course.json').exists():
            raise ValueError('请指定整理好的个人学习目录，不能把整包或课程档案作为附件')
        paths=sorted(folder.rglob('*'))
    for p in paths:
        rel=p.relative_to(folder)
        if not p.is_file() or any(v.startswith(('.','~$')) for v in rel.parts):
            continue
        if rel.as_posix()=='进度.json': continue
        if p.name.lower() in ('agents.md','agents.override.md','course.json','用户的补充.md'):
            warnings.warn(f'{rel} 请提取仍有效的学习约定，未直接打包')
            continue
        if p.resolve()!=folder.resolve()/rel:
            raise ValueError(f'个人学习目录不支持文件链接 {rel}')
        ext=p.suffix.lower()
        key='个人学习/'+rel.as_posix()
        if ext in ('.md','.txt','.json','.csv','.tsv'):
            text=p.read_text('utf-8-sig')
            check_portable(key,text)
            if text.strip(): notes[key]=text
        elif ext in ('.png','.jpg','.jpeg','.webp','.pdf'):
            notes[key]=p
        else:
            warnings.warn(f'{rel} 未自动迁移，请核对是否需要转换或保留其内容')
    return notes


def create(root,depth=None,package=None,formats='zip',progress=None,personal=False,prompt=None,extras=(),no_courseware=False,no_progress=False,learner_dir=None,same_learner=False):
    root=root.resolve()
    if no_progress and (personal or progress or prompt or learner_dir):
        raise ValueError('空白分享版不接受个人目录、进度、私人提示词或个性化排序')
    folder=learner_dir or root/'00_课程档案'
    if learner_dir and not folder.is_dir(): raise NotADirectoryError(folder)
    # Never fall back to the producer's progress for a different learner.
    saved=inside(folder,'进度.json') if learner_dir else None
    if saved and saved.is_file() and not progress:
        progress=saved
    if progress and not progress.exists(): raise FileNotFoundError(progress)
    c,docs,cards,images,state=load_course(root,progress,no_progress=no_progress or (learner_dir is not None and not progress))
    if saved and saved.is_file() and progress!=saved:
        validate_progress(read(saved),c['id'])
    _,supplement=synthesis.supplements(root,synthesis.active(root))
    if supplement['有变动']:
        warnings.warn('用户的补充或指定目录有变化。请运行 synthesis.py status 核对，本次导出沿用已有整理结果。')
    if not c.get('_map') and docs and not cards and all(
            d.get('transcript') or d.get('exam_text') for d in docs):
        raise ValueError('课次原文已归档。制作学习包请先按章整理并发布章节方案。')
    depth=depth or c['settings']['depth']
    package=package or c['settings']['package']
    targets=set(formats.split(','))
    if not targets or not targets<={'md','zip','html'} or depth not in ['A','B','C'] or package not in ['A','B','C']:
        raise ValueError('检查导出配置')
    title=c['name']
    manual=bool(targets & {'md','html'})
    originals=original_files(root) if 'zip' in targets and package!='A' else {}
    decks=courseware_files(root,c) if 'zip' in targets and package!='A' and not no_courseware else {}
    roadmap=c.get('_map')
    formal=bool(roadmap and roadmap.get('exam'))
    reviewed=learner_dir is not None and folder.resolve()!=(root/'00_课程档案').resolve()
    notes=learner_notes(folder,reviewed) if 'zip' in targets and not no_progress else {}
    if progress and not same_learner and progress.resolve()!=(folder/'进度.json').resolve():
        if notes or prompt or (folder/'进度.json').exists():
            raise ValueError('进度与个人记录来自不同来源。优先用 --learner-dir 整组接续，核对同一学习者后才可加 --same-learner')
    if learner_dir and not progress and not notes:
        raise ValueError('指定目录没有学习档案、补充需求或进度，请核对个人学习目录')
    if prompt and 'zip' in targets:
        notes['导师偏好.md']=prompt.read_text('utf-8-sig')
        check_portable('导师偏好.md',notes['导师偏好.md'])
    snapshot=json.dumps(state,ensure_ascii=False,indent=2)
    if targets.intersection({'zip','html'}): check_portable('进度.json',snapshot.replace('\\\\','\\'))
    edition='分享版' if no_progress else '个人版'
    prefix=safe(title)+'_'+edition+('_弱项优先' if personal else '')
    items=ranked(cards,state,personal)
    suffix='_SAB考前答题手册' if formal else '_SAB综合复习'
    main=[x for x in items if major(x)]
    if formal and manual:
        for card in main:
            card['sprint']=sprint.estimate(card)
    appendix=[x for x in items if not major(x)]
    extras_text=supplemental(c,docs)
    if formal:
        appendix=[x for x in appendix if x['forecast']=='待核' or x['kind']=='待查问题']
        extras_text=[t for t in extras_text if t['title']=='课程通知']
    visible=main+appendix if formal else items
    math=formula_images('\n'.join(text for x in visible for text in (
        x.get('question',''),x.get('answer',''),x.get('detail',''),(x.get('sprint') or {}).get('brief',''),
        *x.get('points',[]),*(x.get('variant') or {}).values()
    ))) if 'html' in targets else {}
    version=sha(json.dumps([title,roadmap,items,state,depth,package,docs,c['outline'],c['notices'],c['limitations'],personal,sorted(targets),
          edition,{k:digest(v) if isinstance(v,Path) else v for k,v in notes.items()},
          [(str(f),digest(inside(root,f))) for f in extras],
          [(name,digest(p)) for name,p in {**decks,**originals}.items()],
          math,
          digest(sprint.__file__),digest(ASSETS/'sprint.js'),digest(exam.__file__),digest(synthesis.__file__),digest(ASSETS/'review.html'),digest(ASSETS/'start.md'),digest(ASSETS/'tutor-entry.md'),digest(__file__)],sort_keys=True,ensure_ascii=False).encode())[:12]
    out=inside(root,Path(OUT)/('版本-'+version))
    deliver={}
    def put(name,data):
        deliver[name]=data.encode('utf-8') if isinstance(data,str) else data
    if 'md' in targets or (manual and 'zip' in targets):
        base='# '+title+(' · 个性化复习' if personal else ' · SAB 综合复习')+'\n\n'
        if formal:
            base='# '+title+' · '+('个性化' if personal else '')+'考前答题手册\n\n'+exam.guide([x for x in items if major(x)])+'\n\n'
            if roadmap.get('exam_info') or c['notices']:
                base+='## 本次考试须知\n\n'+'\n\n'.join(filter(None,[roadmap.get('exam_info'),*c['notices']]))+'\n\n'
        elif cards:
            base+='课次资料或旧版预览。分级尚未按考到的可能性逐项复核。\n\n'
        if c['limitations']: base+='资料边界　'+'；'.join(c['limitations'])+'\n\n'
        if roadmap:
            base+='## 课程复习顺序\n\n'+roadmap['overview']+'\n\n'
            for section in roadmap['chapters']:
                base+=chapter_heading(section)+'\n\n'
        if formal and not main:
            base+='可用材料与范围依据见学习包。当前没有已核准的练习。\n\n'
        sab=base+('## S / A+ / A / B 复习正文\n\n' if main else '当前只有材料或其他范围，暂无可直接背诵的 SAB 练习。\n\n')
        topics={t['id']:t for t in roadmap['topics']} if roadmap else {}
        def review(x):
            t=topics.get(x.get('topic'),{})
            return describe(dict(x,decision=t.get('decision')),depth,quick=formal and depth=='A')
        if formal:
            for level,label in zip(GRADES,('先练 · 很可能考','优先补练 · 较可能考','再补 · 有一定可能','备选 · 通常不考')):
                group=[x for x in main if x['level']==level]
                if group:
                    sab+='\n## '+level+'　'+label+'\n\n'+'\n'.join(review(x) for x in group)
            if main:
                sab+='\n## 闭卷抽查\n\n'+exam.recall(main)+'\n'
        else:
            sab+='\n'.join(review(x) for x in main)
        if appendix or (extras_text and not formal):
            sab+='\n\n## 附录 · 其他范围、通知与待核事项\n\n'
            if not formal: sab+=''.join('### '+z['title']+'\n\n'+z['text']+'\n\n' for z in extras_text)
            sab+='\n'.join(review(x) for x in appendix)
    selected={im['ref'] for x in visible for im in x['images']}
    if 'md' in targets:
        put(prefix+suffix+'.md',sab.replace('](../图片/','](图片/'))
        for name in sorted(selected): put('图片/'+name,images[name])
    if 'html' in targets:
        public_map=roadmap
        if formal:
            ids={x['id'] for x in visible}
            public_map={**roadmap,'topics':[dict(t,items=[k for k in t['items'] if k in ids])
                        for t in roadmap['topics'] if ids.intersection(t['items'])]}
            public_map.pop('exam')
        data=dict(name=title,id=c['id'],grades=GRADES,roadmap=public_map,cards=visible,formal=formal,limitations=c['limitations'],depth=depth,
                  progress=state,personal=personal,shared=no_progress,images={},formulas=math,supplemental=extras_text)
        for key in sorted(selected):
            b=images[key]
            ext=key.split('.')[-1].replace('jpg','jpeg')
            data['images'][key]='data:image/'+ext+';base64,'+base64.b64encode(b).decode()
        raw=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
        put(prefix+suffix+'.html',(ASSETS/'review.html').read_text('utf8').replace('@@SPRINT@@',(ASSETS/'sprint.js').read_text('utf8')).replace('@@COURSE@@',raw))
    if 'zip' in targets:
        files={'START_HERE.md':(ASSETS/'start.md').read_text('utf8'),
               'AGENTS.md':(ASSETS/'tutor-entry.md').read_text('utf8'),**originals}
        if manual:
            files['复习/SAB考前答题手册.md' if formal else '复习/SAB综合背诵.md']=sab
            if formal and main: files['练习/闭卷抽查.md']=exam.recall(main)
        if no_progress:
            intro='分享版从空白进度开始，可在学习时建立自己的档案。'
        else:
            notes['个人学习/进度.json']=snapshot
            files.update(notes)
            links=[]
            for name,record in notes.items():
                if isinstance(record,Path): continue
                label=name.replace('[',r'\[').replace(']',r'\]')
                links.append(f'- [{label}]({quote(name)})')
            intro='个人版。先接续已有记录。\n\n'+'\n'.join(links)
        files['START_HERE.md']=files['START_HERE.md'].replace('## 第一次带学和续学',intro+'\n\n## 第一次带学和续学')
        chapter_files(files,c,docs,cards,package,manual)
        if decks:
            links=[]
            for name,p in decks.items():
                label=p.name.replace('[',r'\[').replace(']',r'\]')
                links.append(f'- [{label}]({quote(name)})')
            files['课程总览.md']+='\n\n## 随包课件\n\n'+'\n'.join(links)
            files.update(decks)
        else:
            files['课程总览.md']+='\n\n本包未附课件目录。如需核对原页，请查看另附资料或向用户索取相关页。'
        files['证据/依据.md']='\n\n'.join(describe(x,'A') for x in items)
        if manual and main:
            files['练习/题库.md']='\n\n'.join(
                '## '+x['level']+' · '+x['title']+'\n\n'+exam.practice_text(x)+
                ('\n\n待核　'+x['pending'] if x.get('pending') else '') for x in main)
        elif manual:
            files['练习/题库.md']='暂无可直接练习的 SAB 题目，请先查看课程总览和已有资料。'
        # Older tools read the immutable export snapshot at the root.
        files['学习进度.json']=snapshot
        files['知识点索引.json']=json.dumps([{k:x[k] for k in
            ['id','qid','kind','revision','legacy_revisions','title','chapter','chapters','lessons','topic','sources','level','type','exam','pending','forecast','teacher_hints','sprint'] if k in x}
            for x in items],ensure_ascii=False,indent=2)
        for name,data in images.items(): files['图片/'+name]=data
        if extras and package!='C': raise ValueError('完整包才接受附加资料')
        for f in extras:
            src=inside(root,f)
            if src.suffix.lower() not in ['.srt','.pdf','.ppt','.pptx','.vtt']: raise ValueError('附加文件类型不允许')
            dest='附录/'+src.name
            if dest in files: raise ValueError('附录重名')
            if src not in decks.values(): files[dest]=src
        files['课程资料.md']=source_index(files)
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for name,value in files.items():
                info=zipfile.ZipInfo(name)
                info.compress_type=zipfile.ZIP_DEFLATED
                if isinstance(value,Path):
                    info.file_size=value.stat().st_size
                    with value.open('rb') as src,z.open(info,'w') as dest:
                        shutil.copyfileobj(src,dest)
                else:
                    z.writestr(info,value)
        with zipfile.ZipFile(buf) as z:
            package_check.check(z)
        put(prefix+'_AI学习包.zip',buf.getvalue())
        put('如何开始学习.txt',edition+' · '+('空白进度' if no_progress else '随包记录以 START_HERE.md 所列为准')+'\n\n'+GUIDE)
    for rel,value in deliver.items():
        dest=inside(out,rel)
        if dest.exists() and dest.read_bytes()!=value: raise ValueError(f'已有不同内容，保留手动修订 {dest}')
    for rel,value in deliver.items():
        dest=inside(out,rel)
        if not dest.exists(): write(dest,value)
    return out

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('root',type=Path)
    for k in ['depth','package']: cli.add_argument('--'+k,choices=list('ABC'))
    cli.add_argument('--formats',default='zip')
    cli.add_argument('--progress',type=Path)
    cli.add_argument('--learner-dir',type=Path,help='采用已核对的个人学习目录，含自定义记录和相关附件')
    cli.add_argument('--same-learner',action='store_true',help='已核实另行指定的进度与档案属于同一位学生')
    cli.add_argument('--share','--no-progress',dest='no_progress',action='store_true',help='分享版，不附个人记录和私人提示词')
    cli.add_argument('--personal',action='store_true',help='同级弱项优先。个人版默认已带档案，无需此参数')
    cli.add_argument('--no-courseware',action='store_true',help='不附带学课件目录中的整套课件和检索稿')
    cli.add_argument('--prompt',type=Path)
    cli.add_argument('--extra',dest='extras',type=Path,action='append',default=[])
    print(create(**vars(cli.parse_args())))
