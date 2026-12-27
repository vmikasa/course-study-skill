"""Course-wide editorial plan. Agents write the conclusions, code checks lineage and scope."""
import argparse
import exam
import json
from collections import defaultdict
from pathlib import Path

from course import LESSONS, PROFILE, NOTES, NOTES_HEADER, notes_path, read, write, ident, inside, digest
from delivery import canonical
from items import ORDER, PRACTICE, classify, merge_items, nonblank

HOME = Path(LESSONS) / '课程综合'
POINTER = HOME / '当前.json'


def unique(values):
    return list(dict.fromkeys(values))


def texts(values, label):
    if not isinstance(values, list) or not all(nonblank(x) for x in values):
        raise ValueError(label + ' 应为非空文字组成的列表')
    return unique([x.strip() for x in values])


def chapters(item, doc):
    fallback = doc.get('chapter') or doc.get('title')
    names = item.get('chapters', [item['chapter']] if item.get('chapter') else
                     doc.get('chapters', [fallback]))
    names = texts(names, doc['id'] + ' 章节')
    if not names:
        raise ValueError(doc['id'] + ' 缺少章节')
    return names


def course_materials(root, cfg):
    """Private source index. A changed file requests review, never a grade change."""
    folder=inside(root,'02_课件与教材')
    paths=set(folder.rglob('*')) if folder.is_dir() else set()
    for row in cfg.get('inventory',[]):
        if row.get('mode')=='reference' and row.get('path'):
            paths.add(Path(row['path']))
    for p in sorted(paths):
        if p.is_symlink() or p.name.startswith(('~$','.')): continue
        if p.suffix.lower() not in ('.ppt','.pptx','.pdf') and not (
            p.name.endswith('.检索.md') or p.stem=='复习大纲'): continue
        if p.is_relative_to(folder) and not p.resolve().is_relative_to(folder): continue
        yield p, digest(p) if p.is_file() else '未找到'


def inputs(root):
    """Keep source text local. A lesson can supply prose as well as separate cards."""
    c = read(inside(root, PROFILE))
    meta = {k:c.get(k) for k in ('id','name','outline','notices','limitations')}
    # Only these local notes inform chapter preparation. The profile stays out of exports.
    profile=c.get('profile') or {}
    for key in ('exam_context','teacher_cues'):
        if isinstance(profile,dict) and profile.get(key):
            meta[key]=profile[key]
    src = {}
    for path in sorted((root/LESSONS).glob('*.json')):
        d = read(inside(root, path.resolve()))
        lid = ident(d['id'])
        if lid in src or not nonblank(d.get('title')):
            raise ValueError('重复课次编号或缺标题 ' + lid)
        src[lid] = {k:d[k] for k in ('id','title','chapter','chapters','content','transcript','exam_text','marks') if k in d}
        for x in d.get('cards', []):
            ref = lid + '/' + ident(x['id'])
            if not nonblank(x.get('title')):
                raise ValueError(ref+' 缺少标题')
            if ref in src:
                raise ValueError('同课次重复编号 ' + ref)
            src[ref] = x
    sig = {k:canonical(v) for k,v in src.items()}
    sig['@course'] = canonical(meta)
    materials={}
    for path,stamp in course_materials(root,c):
        name=str(path.relative_to(root) if path.is_relative_to(root) else path)
        sig['@资料/'+name]=stamp
        materials[name]=str(path)
    if materials: meta['课件与大纲']=materials
    return meta, src, sig


def active(root):
    p = inside(root, POINTER)
    if not p.exists():
        return None
    h = ident(read(p)['version'])
    obj = read(inside(root, HOME/'版本'/(h+'.json')))
    if canonical(obj) != h:
        raise ValueError('课程综合版本已被改动，请核对原始方案')
    return obj


def changes(plan, sig, src):
    prev = plan.get('inputs',{}) if plan else {}
    added = sorted(sig.keys() - prev.keys())
    removed = sorted(prev.keys() - sig.keys())
    changed = sorted(k for k in sig.keys() & prev.keys() if sig[k] != prev[k])
    delta = set(added + removed + changed)
    touched = [t for t in (plan or {}).get('topics', [])
               if '@course' in delta or any(ref in delta or ref.split('/')[0] in delta
                                            for ref in t['sources'])]
    report = dict(added=added, removed=removed, changed=changed,
                topics=[t['id'] for t in touched],
                chapters=unique(ch for t in touched for ch in t['chapters']))
    if plan and plan.get('mode') == exam.MODE:
        # A later lecture can revisit a completed chapter without citing its old topics.
        scope = {ch['title'] for ch in plan['chapters']}
        if any(k.startswith('@资料/') for k in delta) or '@course' in delta:
            report['chapters']=list(ch['title'] for ch in plan['chapters'] if ch['coverage']!='缺资料')
        for ref in added + changed:
            if ref in src and '/' not in ref:
                report['chapters'] = unique(report['chapters'] + [
                    ch for ch in chapters({}, src[ref]) if ch in scope])
        return report
    return related(report,plan,src)


def seed(meta, src, sig, prior):
    """Copy reviewed decisions, propose unmatched records, never decide on title similarity."""
    plan = dict(course=meta['id'], inputs=sig, chapters=[], topics=[], overview='')
    if prior:
        plan.update(chapters=list(prior['chapters']), topics=list(prior['topics']), overview=prior['overview'])
    used = {ref for t in plan['topics'] for ref in t['sources']}
    named = {ch['title'] for ch in plan['chapters']}
    ids = {t['id'] for t in plan['topics']}
    groups = defaultdict(list)
    with_cards = {k.split('/')[0] for k in src if '/' in k}
    for ref, x in src.items():
        if ref in used or ref in with_cards:
            continue
        groups[x['id'] if '/' in ref else '@'+ref].append(ref)
    for key, refs in groups.items():
        names = unique(n for ref in refs for n in chapters(src[ref], src[ref.split('/')[0]]))
        for name in names:
            if name not in named:
                plan['chapters'].append(dict(title=name, coverage='部分', priority='待定',
                                             focus='', reason=''))
                named.add(name)
        tid = key if not key.startswith('@') else 'L_'+key[1:]
        if tid in ids or len(tid)>80:
            tid = 'T_'+canonical(refs)[:16]
        ident(tid)
        ids.add(tid)
        plan['topics'].append(dict(id=tid, title=src[refs[0]]['title'], chapters=names,
                                   sources=refs, summary='', decision=''))
    return plan


def lesson(root, key, chapter, title=None, text=None, marks=None, replace=False):
    """Link a verified lecture or import an existing transcript, without drafting study material."""
    root=root.resolve()
    read(inside(root,PROFILE))
    dest=inside(root,Path(LESSONS)/(ident(key)+'.json'))
    entry=dict(id=key,title=title or key,chapters=texts(chapter,'章节'))
    if not entry['chapters']:
        raise ValueError('请写章节，未确定可用待定')
    if text:
        entry['exam_text']=text.read_text('utf-8-sig')
        if not nonblank(entry['exam_text']):
            raise ValueError('输入原文为空')
    else:
        from integrate import approved, folder
        version=read(folder(root,key)/'latest.json')['version']
        approved(root,key,version)
        entry['transcript']=version
    if marks:
        entry['marks']=marks.read_text('utf-8-sig')
    if dest.exists() and (old:=read(dest))!=entry:
        if not replace:
            raise ValueError('已有同名课次。请核对变动，明确替换时加 --replace，旧记录自动留档')
        write(inside(root,Path(LESSONS)/'history'/key/(canonical(old)+'.json')),old)
    write(dest,entry)
    return dict(lesson=str(dest),chapters=entry['chapters'])


def material(root, folder, meta, src):
    """Local, unsummarized sources for both agents. Never export this working directory."""
    from integrate import approved
    index={}
    for lid, doc in src.items():
        if '/' in lid:
            continue
        row=dict(title=doc['title'],chapters=chapters({},doc),files=[])
        index[lid]=row
        def put(name, body):
            path=inside(folder,Path('原文')/f'{lid}-{name}.txt')
            write(path,body)
            row['files'].append(path.relative_to(folder).as_posix())
        if doc.get('transcript'):
            data=approved(root,lid,doc['transcript'])
            put('核准全文',data['text'])
            notes=[*data.get('events',[]),*data.get('notices',[])]
            if notes:
                put('原话标记',json.dumps(notes,ensure_ascii=False,indent=2))
        if nonblank(doc.get('exam_text')):
            put('原始字幕',doc['exam_text'])
        if nonblank(doc.get('marks')):
            put('线索',doc['marks'])
        if nonblank(doc.get('content')):
            put('已有资料',doc['content'])
        row['原文可用']=bool(doc.get('transcript') or nonblank(doc.get('exam_text')))
    write(folder/'资料对照.json',dict(course=meta,lessons=index,
          old_cards={r:v for r,v in src.items() if '/' in r}))
    return index


def supplements(root, prior):
    """Local reminders stay separate from the evidence that invalidates a published plan."""
    previous=(prior or {}).get('supplement_stamp', {})
    note=inside(root, NOTES)
    text=note.read_text('utf-8-sig').strip() if note.exists() else ''
    stamp={}
    if text and text!=NOTES_HEADER.strip():
        stamp['notes']=canonical(text)
    folders=[]
    affected=[]
    for name, scope in read(root/PROFILE).get('supplement_dirs', {}).items():
        folder=Path(name)
        files={}
        issue=''
        try:
            if not folder.is_dir():
                issue='目录未建或暂不可用，保留待办'
            else:
                for f in sorted(folder.rglob('*')):
                    rel=f.relative_to(folder)
                    if any(p.startswith('.') for p in rel.parts) or f.is_symlink() or not f.is_file():
                        continue
                    if not f.resolve().is_relative_to(folder.resolve()):
                        continue
                    stat=f.stat()
                    files[rel.as_posix()]=canonical([stat.st_size,stat.st_mtime_ns])
        except OSError:
            issue='目录未能完整读取，保留待办'
        key=canonical(name)
        before=previous.get(key,{})
        prior_files=before.get('files',{})
        stamp[key]=dict(scope=scope,files={canonical(n):v for n,v in files.items()},issue=issue)
        changed=before!=stamp[key]
        if changed:
            affected.extend(scope)
        folders.append(dict(目录=name,章节=scope,变动=changed,提示=issue,文件数=len(files),
                            新增或更新=[n for n,v in files.items() if prior_files.get(canonical(n))!=v]))
    return stamp,dict(文件=NOTES,内容=text,补充目录=folders,有变动=stamp!=previous,涉及章节=unique(affected))


def prepare(root, preview=False, chapter=None):
    root=root.resolve()
    meta,src,sig=inputs(root)
    prior=active(root)
    if preview:
        plan=seed(meta,src,sig,prior)
        plan['mode']='preview'
    else:
        # Preserve previous chapters. Lesson boundaries never generate question candidates.
        plan=dict(course=meta['id'],inputs=sig,mode=exam.MODE,
                  chapters=list((prior or {}).get('chapters',[])),
                  topics=(prior or {}).get('topics',[]),overview=(prior or {}).get('overview',''))
        if prior and prior.get('mode') in exam.LEGACY:
            exam.migrate(plan,prior)
        names=[chapter] if chapter else unique(n for k,d in src.items() if '/' not in k
                                             for n in d.get('chapters',[d.get('chapter')]) if n)
        present={c['title'] for c in plan['chapters']}
        for name in names:
            if name not in present:
                plan['chapters'].append(dict(title=name,coverage='部分',priority='待定',focus='',reason=''))
    # Carry only the reviewed, shareable summary across chapters. Raw student notes stay local.
    plan['exam_info']=(prior or {}).get('exam_info','')
    plan['teaching']=(prior or {}).get('teaching','')
    delta=changes(prior,sig,src)
    if prior and not preview:
        # A new draft inherits the latest inputs, not proof that earlier chapters were reviewed.
        plan['review_chapters']=unique(prior.get('review_chapters',[])+delta['chapters'])
    notes_path(root)
    stamp,info=supplements(root,prior)
    key=[sig,prior,plan['mode'],chapter]
    if stamp:
        meta['用户的补充']=info
        key.append(stamp)
        # Preparing a different chapter must not consume this chapter's new photos.
        reviewed=stamp.copy()
        for row in info['补充目录']:
            if chapter and row['章节'] and chapter not in row['章节']:
                folder_key=canonical(row['目录'])
                previous=(prior or {}).get('supplement_stamp',{})
                if folder_key in previous:
                    reviewed[folder_key]=previous[folder_key]
                else:
                    reviewed.pop(folder_key)
        plan['supplement_stamp']=reviewed
    name=canonical(key)[:16]
    folder=inside(root,HOME/'草稿'/name)
    path=folder/'方案.json'
    if not path.exists():
        write(path,plan)
    index=material(root,folder,meta,src)
    relevant=[k for k,v in index.items() if not chapter or chapter in v['chapters']]
    report=dict(draft=str(path),sources=str(folder/'资料对照.json'),chapter=chapter,
                lessons=relevant,mode=plan['mode'],changes=delta)
    if plan.get('review_chapters'): report['待复核章节']=read(path).get('review_chapters',[])
    if meta.get('exam_context'):
        report['考试信息']='请核对资料对照中的 exam_context，将可分享的要点整理到方案的 exam_info，注明来源和不确定处。'
    if stamp or info['有变动']:
        report['用户的补充']=info
    return report


def related(report, prev, src):
    suggestions = defaultdict(list)
    for ref, item in src.items():
        if '/' in ref:
            suggestions['id '+item['id']].append(ref)
            suggestions['title '+item['title'].strip().casefold()].append(ref)
    report['candidates'] = [list(v) for v in unique(tuple(v) for v in suggestions.values() if len(v)>1)]
    if prev:
        added = set(report['added'])
        paired = {k for refs in report['candidates'] if added.intersection(refs) for k in refs}
        for t in prev['topics']:
            if paired.intersection(t['sources']):
                report['topics'] = unique(report['topics']+[t['id']])
                report['chapters'] = unique(report['chapters']+t['chapters'])
    return report


def references(node, allowed, key):
    refs = texts(node.get('sources'), key+' 来源')
    missing = set(refs) - set(allowed)
    if not refs or missing:
        raise ValueError(key+' 缺少来源或引用无效 '+str(sorted(missing)))
    return refs


def assemble(plan, src):
    """One canonical topic may own several exercises and span multiple chapters."""
    if not all(isinstance(plan.get(k),list) for k in ('chapters','topics')):
        raise ValueError('方案需要章节与知识点数组')
    if not nonblank(plan.get('overview')):
        raise ValueError('请写出课程范围与建议学习顺序')
    chapter_map = {}
    for ch in plan['chapters']:
        name = ch['title']
        if not nonblank(name) or name in chapter_map or name.strip()!=name:
            raise ValueError('章节名缺失、重复或有首尾空格')
        if ch.get('coverage') not in ('部分','已整理','缺资料'):
            raise ValueError(name+' 缺少章节覆盖范围')
        absent = ch['coverage']=='缺资料'
        if absent and ch.get('priority')!='待定':
            raise ValueError(name+' 缺资料不能据此排为低优先级')
        if not all(nonblank(ch.get(k)) for k in ('priority','reason','focus')):
            raise ValueError(name+' 需要学习目标、优先级及理由，缺资料请注明待补内容')
        chapter_map[name] = {k:ch[k] for k in ('title','priority','focus','reason','coverage')}
        if nonblank(ch.get('practice_tip')):
            chapter_map[name]['practice_tip']=ch['practice_tip'].strip()

    topics, items, covered, used_chapters, qids = {}, {}, set(), set(), set()
    for t in plan['topics']:
        tid = ident(t['id'])
        if tid in topics or not nonblank(t.get('title')):
            raise ValueError('知识点编号重复或缺标题 '+tid)
        refs = references(t,src,tid)
        names = texts(t.get('chapters'),tid+' 关联章节')
        if not names or any(n not in chapter_map or chapter_map[n]['coverage']=='缺资料' for n in names):
            raise ValueError(tid+' 关联到缺资料或不存在的章')
        used_chapters.update(names)
        for k in ('decision','summary','pending'):
            if not isinstance(t.get(k,''),str):
                raise ValueError(tid+' 需要文字字段 '+k)
        source_cards = [src[r] for r in refs if '/' in r]
        same = None
        if source_cards:
            try:
                same = merge_items([{k:v for k,v in card.items() if k not in ('chapter','chapters')}
                                    for card in source_cards])
            except ValueError:
                if not nonblank(t.get('decision')):
                    raise ValueError(tid+' 多份内容不同，请写明互补、条件或冲突及处理理由')
        raw = t.get('cards')
        if raw is None:
            if same is not None:
                raw = [dict(same,level=t.get('level',same.get('level','待定')))]
            elif nonblank(t.get('pending')) or not source_cards:
                raw = [dict(id=tid, title=t['title'], kind='待查问题' if t.get('pending') else '资料',
                            content=t.get('summary',''), level=t.get('level','待定'))]
            else:
                raise ValueError(tid+' 请给出综合条目 cards 或保留未决 pending')
        if not isinstance(raw,list) or not raw:
            raise ValueError(tid+' 缺少可交付条目')
        if t.get('level','待定') not in ORDER:
            raise ValueError(tid+' 优先级无效')
        if any(v.get('pending') for v in source_cards) and not (
                t.get('pending') or nonblank(t.get('decision')) or any(x.get('pending') for x in raw)):
            raise ValueError(tid+' 有来源疑点，保留 pending 或记录解除疑点的理由')
        topic = {k:t[k] for k in ('id','title','summary','decision','pending') if t.get(k)}
        topic.update(chapters=names,sources=refs,items=[])
        topics[tid] = topic
        for x in raw:
            key = ident(x['id'])
            if key in items:
                raise ValueError(key+' 题目编号重复，请作为一个知识点交叉引用')
            origin = references(x,refs,key) if 'sources' in x else refs
            card = {k:v for k,v in x.items() if k not in ('sources','chapters','chapter')}
            card.setdefault('level',t.get('level','待定'))
            if t.get('pending'):
                card['pending']='　'.join(unique(v for v in [card.get('pending'),t['pending']] if v))
            ev = texts(card.get('evidence',[]),key+' 出处')
            for ref in origin:
                ev.extend(texts(src[ref].get('evidence',[]),ref+' 出处'))
            card['evidence'] = unique(ev)
            if 'images' not in card:
                card['images'] = []
                for ref in origin:
                    for img in src[ref].get('images',[]):
                        if img not in card['images']:
                            card['images'].append(img)
                if not card['images']:
                    del card['images']
            kind,level = classify(card)
            if plan.get('mode')==exam.MODE and kind==PRACTICE and nonblank(card.get('pending')):
                # Only an explicit judgment can distinguish an exam prediction from a suspect answer.
                if any(nonblank(row.get('pending')) and row.get('pending_scope')!='考试' for row in (x,t)):
                    kind='待查问题'
                    card.update(kind=kind,level='待定')
                    for field in ('answer','points','sprint','detail','cue','pitfall','variant','images'):
                        card.pop(field,None)
            if kind==PRACTICE or card.get('qid'):
                qid=ident(card.get('qid'))
                if qid in qids:
                    raise ValueError('题号重复 '+qid)
                qids.add(qid)
            topic['items'].append(key)
            scope = texts(x['chapters'] if 'chapters' in x else
                          ([x['chapter']] if 'chapter' in x else names), key+' 条目章节')
            if not scope or not set(scope).issubset(names):
                raise ValueError(key+' 条目章节应为知识点关联章的子集')
            items[key] = (card,topic,origin,scope)
        topic['level'] = t.get('level', min((items[k][0]['level'] for k in topic['items']),key=ORDER.index))
        levels = {items[k][0]['level'] for k in topic['items']}
        if (topic['level']=='D' and levels!={'D'}) or (levels=={'D'} and topic['level']!='D'):
            raise ValueError(tid+' 知识点排除范围与条目不符')
        covered.update(refs)
    covered.update(x.split('/')[0] for x in list(covered))
    if plan.get('mode')!=exam.MODE and set(src)-covered:
        raise ValueError('未归入课程的课次或条目 '+', '.join(sorted(set(src)-covered)))
    if any(name not in used_chapters and c['coverage']!='缺资料' for name,c in chapter_map.items()):
        raise ValueError('空章请标注缺资料，或补充知识点')
    course=dict(overview=plan['overview'],chapters=list(chapter_map.values()),topics=list(topics.values()))
    if not isinstance(plan.get('exam_info',''),str):
        raise ValueError('exam_info 须为可分享的考试信息文字')
    if nonblank(plan.get('exam_info')):
        course['exam_info']=plan['exam_info'].strip()
    if not isinstance(plan.get('teaching',''),str):
        raise ValueError('teaching 须为可分享的本课带学建议')
    if nonblank(plan.get('teaching')):
        course['teaching']=plan['teaching'].strip()
    return course,items


def validate(root, plan):
    meta,src,sig = inputs(root)
    if plan.get('course')!=meta['id'] or plan.get('inputs')!=sig:
        raise ValueError('课程来源已变化，请运行 synthesis.py prepare 并复核相关知识点 '+str(changes(plan,sig,src)))
    texts(plan.get('review_chapters',[]),'review_chapters')
    course, items = assemble(plan,src)
    if plan.get('mode') in (exam.MODE,*exam.LEGACY):
        course['exam']=exam.check(plan,items)
    elif plan.get('mode') not in (None,'preview'):
        raise ValueError('未知综合模式')
    return course,items


def preflight(root,path):
    plan=read(path)
    course,items=validate(root,plan)
    if 'exam' not in course:
        raise ValueError('请先准备章节方案')
    report=exam.summary(items)
    if plan.get('review_chapters'): report['待复核章节']=plan['review_chapters']
    return report


def publish(root,path):
    root = root.resolve()
    plan = read(path)
    if plan.get('mode') not in (exam.MODE,'preview'):
        raise ValueError('请重新 prepare，按章制作正式手册或显式选择 --preview')
    course,items = validate(root,plan)
    h = canonical(plan)
    dest = inside(root, HOME/'版本'/(h+'.json'))
    if not dest.exists():
        write(dest,plan)
    if canonical(read(dest))!=h:
        raise ValueError('已有版本内容不符')
    write(inside(root,POINTER),dict(version=h))
    report=dict(version=h, chapters=len(course['chapters']),topics=len(course['topics']), items=len(items))
    if plan.get('review_chapters'): report['待复核章节']=plan['review_chapters']
    if 'exam' in course:
        report['exam']=exam.summary(items)
    return report


def status(root):
    root = root.resolve()
    plan = active(root)
    _,src,sig = inputs(root)
    delta=changes(plan,sig,src)
    finished={c['title'] for c in (plan or {}).get('chapters',[]) if c['coverage']=='已整理'}
    pending=unique(n for k,d in src.items() if '/' not in k
                   for n in d.get('chapters',[d.get('chapter')]) if n and n not in finished)
    notes_path(root)
    _,info=supplements(root,plan)
    review=unique((plan or {}).get('review_chapters',[])+delta['chapters'])
    return dict(version=canonical(plan) if plan else None,
                current=bool(plan and plan['inputs']==sig and not info['有变动'] and not review),
                待复核章节=review,待整理章节=unique(pending+review+info['涉及章节']),
                用户的补充=info,changes=delta)


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    commands=cli.add_subparsers(dest='action',required=True)
    for op in (lesson,prepare,preflight,publish,status):
        cmd=commands.add_parser(op.__name__)
        cmd.add_argument('root',type=Path)
        if op is lesson:
            cmd.add_argument('key')
            cmd.add_argument('--chapter',action='append',required=True)
            cmd.add_argument('--title')
            cmd.add_argument('--text',type=Path)
            cmd.add_argument('--marks',type=Path)
            cmd.add_argument('--replace',action='store_true')
        if op is prepare:
            cmd.add_argument('--chapter')
            cmd.add_argument('--preview',action='store_true')
        if op in (publish,preflight):
            cmd.add_argument('path',type=Path)
        cmd.set_defaults(run=op)
    args=vars(cli.parse_args())
    args.pop('action')
    print(json.dumps(args.pop('run')(**args),ensure_ascii=False,indent=2))
