"""Separate first visual observations from the later comparison with speech."""
import argparse
from pathlib import Path
from course import LESSONS, read, write, inside, digest, ident
from delivery import canonical, archive
from items import merge_items


def where(root,group,key):
    return inside(root,Path(LESSONS)/'evidence'/group/(ident(key)+'.json'))


def persist(root,group,key,obj):
    path=where(root,group,key)
    if path.exists() and read(path)!=obj:
        archive(path.parent,dict(id=key),path)
    write(path,obj)


def see(root,image,facts):
    sha=digest(inside(root,image))
    if not facts.strip(): raise ValueError('请先独立读图，记录可辨认的事实和局限')
    persist(root,'images',sha,dict(sha=sha,facts=facts))
    return sha


def meaning(item):
    # Text the reviewer actually relied on. Preserve signs, units and negation.
    fields=('id','qid','kind','title','question','answer','content','goal','basis',
            'exam','level','reminder','pending','exclusion','type','points','variant','pitfall','cue')
    # A new answer, even a short one, needs the same review as the full answer.
    if (item.get('sprint') or {}).get('brief'):
        item=dict(item,brief=item['sprint']['brief'])
        fields+=('brief',)
    return {k:(v.strip() if isinstance(v,str) else v)
            for k in fields if (v:=item.get(k)) not in (None,'')}


def binding(root,item):
    observations=[]
    for img in item.get('images',[]):
        h=digest(inside(root,img['path']))
        path=where(root,'images',h)
        if not path.exists(): raise ValueError(item['id']+' 缺独立读图记录 '+img['path'])
        facts=read(path)
        if facts.get('sha')!=h or not facts['facts'].strip():
            raise ValueError('图像记录不匹配')
        observations.append([facts,img['caption'].strip()])
        if 'role' in img:
            observations[-1].append([img['role'],img.get('text','')])
    if not observations: raise ValueError('缺原图')
    return canonical([observations,meaning(item),sorted(set(item.get('evidence',[])))])


def find(root,key):
    ident(key)
    import synthesis
    plan=synthesis.active(root)
    if plan:
        _,items=synthesis.validate(root,plan)
        if key in items:
            return items[key][0]
    items=[c for p in sorted((root/LESSONS).glob('*.json'))
           for c in read(p).get('cards',[]) if c['id']==key]
    if not items: raise ValueError('没有此题号')
    return merge_items([{k:v for k,v in it.items() if k not in ('chapter','chapters')}
                        for it in items])


def reconcile(root,key,outcome,speech,note):
    if outcome not in ('相符','冲突','未决','仅图') or not speech.strip() or not note.strip():
        raise ValueError('需记录口述依据、比较结论和答题处理')
    item=find(root,key)
    persist(root,'checks',key,dict(version=2,binding=binding(root,item),outcome=outcome,speech=speech,note=note))


def verified_note(root,item):
    key=item['id']
    sig=binding(root,item)
    file=where(root,'checks',key)
    if file.is_file() and read(file).get('version')!=2:
        raise ValueError(key+' 旧核图记录未绑定课堂出处，保留读图事实，请核对引用后重新 reconcile')
    if not file.is_file() or (obj:=read(file)).get('binding')!=sig:
        raise ValueError(key+' 请先核对原图、口述及当前答案，记录比较结果')
    outcome=obj['outcome']
    if outcome in ('冲突','未决'):
        if outcome=='未决' and item['level']=='D':
            raise ValueError('图示未决时不能依此排除考点')
        return '图文'+outcome+'　'+obj['speech']+'　'+obj['note']
    if outcome not in ('相符','仅图'): raise ValueError('核图状态错误')
    return ''


def correction(root,key,position,quote,interpretation):
    if not all(v.strip() for v in (position,quote,interpretation)):
        raise ValueError('保留位置、本人听到的内容和理解')
    find(root,key)
    persist(root,'corrections',key,dict(position=position,quote=quote,interpretation=interpretation))


def accept(root,key,note):
    path=where(root,'corrections',key)
    value=read(path)
    if not note.strip(): raise ValueError('写明字幕及学习资料的处理')
    item=find(root,key)
    persist(root,'corrections',key,dict(value,version=2,decision=note,
            applied=canonical(meaning(item)),sources=item['evidence']))


def check_correction(root,item):
    path=where(root,'corrections',item['id'])
    if not path.exists(): return
    expected=read(path)
    if expected.get('version')==2:
        valid=(expected.get('applied')==canonical(meaning(item))
               and set(expected['sources']).issubset(item.get('evidence',[])))
    else:
        # An unchanged legacy card still has its original exact digest.
        valid=expected.get('applied')==canonical(item)
    if not valid or not expected.get('decision'):
        raise ValueError(item['id']+' 有本人核听意见，请保留原意见并核对变动后再 accept')


if __name__=='__main__':
    c=argparse.ArgumentParser()
    sub=c.add_subparsers(dest='op',required=True)
    for op,args in dict(see=['image','facts'],reconcile=['key','outcome','speech','note'],
                        correction=['key','position','quote','interpretation'],accept=['key','note']).items():
        q=sub.add_parser(op)
        q.add_argument('root',type=Path)
        for a in args: q.add_argument(a)
    args=vars(c.parse_args())
    op=args.pop('op')
    print(dict(see=see,reconcile=reconcile,correction=correction,accept=accept)[op](**args) or 'ok')
