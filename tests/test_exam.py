"""Synthetic, course-independent fixtures for the formal exam workflow."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from sample import sample
from course import init,read,write,LESSONS,PROFILE
import synthesis as syn
from export import create,load_course
from test_flexibility import database
from test_synthesis import question


def fixture(root):
    init(root,'示例课')
    src=root/LESSONS/'L.json'
    write(src,dict(id='L',title='示例',chapter='统计',content=
          '## 运算\n平均数、求和和计数三项作业。\n## 讨论\n开放评论题只供讨论。\n## 选读\n不要求手绘。'))
    path=Path(syn.prepare(root)['draft'])
    plan=read(path)
    plan['chapters'][0].update(priority='先学',reason='作业常出现',focus='独立计算')
    questions=[question('K'+g,level=g,title=t,question=q,answer=a,points=[a])
        for g,t,q,a in [('S','平均数','二和四的平均数？','先算和为六，再除以二得三。'),
                        ('A','求和','二和四的和？','六'),('B','计数','二和四共几个数？','两个')]]
    questions[0].update(cue='总数除个数',pitfall='不要漏除',
                        variant=dict(question='一和三呢？',answer='四除以二为二'))
    for card in questions:
        card['forecast']='推断'
    plan['topics']=[dict(id='stats',title='统计',sources=['L'],chapters=['统计'],cards=questions)]
    plan['overview']='先学计算'
    write(path,plan)
    return path


class Exam(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=fixture(self.root)
        self.p=read(self.path)
        self.cards=self.p['topics'][0]['cards']

    def publish(self):
        write(self.path,self.p)
        syn.publish(self.root,self.path)

    def test_tutor_handoff_across_packages(self):
        self.p['teaching']='学生选出统计量后，追问为什么。'
        self.p['chapters'][0]['practice_tip']='用例题.pdf 第 3 页检查分母。'
        self.publish()
        folder=self.root/'02_课件与教材/带学课件'
        write(folder/'复习大纲.md','计算与解释')
        write(folder/'例题.pdf',b'slides')
        write(folder/'我的学习档案.md','PRIVATE-LEARNER')
        with self.assertRaisesRegex(ValueError,'来源已变化'): create(self.root)
        self.path=Path(syn.prepare(self.root)['draft'])
        self.p=read(self.path)
        self.assertEqual(self.p.pop('review_chapters'),['统计'])
        self.publish()
        for size in 'ABC':
            out=create(self.root,package=size)
            with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
                self.assertIsNone(z.testzip())
                self.assertIn('START_HERE.md',z.read('AGENTS.md').decode())
                self.assertIn('本课带学建议.md',z.read('START_HERE.md').decode())
                advice=z.read('本课带学建议.md').decode()
                self.assertIn(self.p['teaching'],advice)
                self.assertIn(self.p['chapters'][0]['practice_tip'],advice)
                self.assertIn('章节/01/教学资料.md',advice)
                self.assertIn('本课带学建议.md',z.read('章节/01/教学资料.md').decode())
                self.assertEqual('课件/复习大纲.md' in z.namelist(),size!='A')
                for n in z.namelist(): self.assertNotIn(b'PRIVATE-LEARNER',z.read(n))
        draft=read(syn.prepare(self.root,chapter='下一章')['draft'])
        self.assertEqual(self.p['teaching'],draft['teaching'])
        old=load_course(self.root)[2]['KS']['revision']
        self.p['teaching']='先让学生画图。'
        self.publish()
        self.assertNotEqual(out,create(self.root,package='C'))
        self.assertEqual(old,load_course(self.root)[2]['KS']['revision'])

    def test_private_record_survives_new_edition(self):
        self.publish()
        c,_,cards,_,state=load_course(self.root)
        private=self.root/'00_课程档案'
        write(private/'我的学习档案.md','PRIVATE-LEARNER')
        state['handoffs']={'统计':'PRIVATE-HANDOFF','另一章':'另一章待练'}
        state['items']={k:dict(state='掌握',revision=x['revision'],note='PRIVATE-NOTE')
                        for k,x in cards.items()}
        write(private/'进度.json',state)
        old=create(self.root)
        self.cards[0]['points'].append('补上单位')
        self.publish()
        fresh=create(self.root)
        self.assertNotEqual(old,fresh)
        with zipfile.ZipFile(next(fresh.glob('*.zip'))) as z:
            self.assertEqual(json.loads(z.read('学习进度.json')),state)
            index={v['id']:v for v in json.loads(z.read('知识点索引.json'))}
            self.assertNotEqual(index['KS']['revision'],state['items']['KS']['revision'])
            self.assertEqual(index['KA']['revision'],state['items']['KA']['revision'])
            self.assertEqual(z.read('个人学习/我的学习档案.md'),b'PRIVATE-LEARNER')
            self.assertEqual(json.loads(z.read('个人学习/进度.json')),state)
        shared=create(self.root,no_progress=True,formats='zip,html')
        with zipfile.ZipFile(next(shared.glob('*.zip'))) as z:
            self.assertEqual(json.loads(z.read('学习进度.json')),dict(version=1,course=c['id'],items={}))
            for n in z.namelist(): self.assertNotIn(b'PRIVATE-',z.read(n))
        self.assertNotIn('PRIVATE-',next(shared.glob('*.html')).read_text('utf8'))
        self.assertEqual(read(private/'进度.json'),state)
        self.assertEqual((private/'我的学习档案.md').read_text('utf8'),'PRIVATE-LEARNER')
        self.assertEqual(fresh,create(self.root))
        with self.assertRaises(ValueError): create(self.root,no_progress=True,personal=True)

    def test_legacy_tutor_has_no_invented_advice(self):
        self.p.pop('teaching',None)
        self.publish()
        with zipfile.ZipFile(next(create(self.root).glob('*.zip'))) as z:
            advice=z.read('本课带学建议.md').decode()
            self.assertIn(self.p['overview'],advice)
            self.assertIn(self.p['chapters'][0]['focus'],advice)
        self.p['teaching']=['private']
        with self.assertRaises(ValueError): self.publish()

    def test_question_diagram_does_not_show_solution(self):
        import sample as fixtures
        p=self.root/'plot.png'
        write(p,fixtures.png())
        data=read(self.root/PROFILE)
        data['settings']['visuals']=False
        write(self.root/PROFILE,data)
        self.cards[0]['images']=[dict(role=k,path='plot.png',caption=t) for k,t in
                                 [('question','已知条件'),('answer','解题批注'),('reference','延伸资料')]]
        self.publish()
        folder=create(self.root,formats='zip,html')
        with zipfile.ZipFile(next(folder.glob('*.zip'))) as z:
            for name in ['练习/题库.md','章节/01/教学资料.md','复习/SAB考前答题手册.md']:
                text=z.read(name).decode()
                self.assertLess(text.index('![已知条件]'),text.index('**参考答案**'))
                self.assertGreater(text.index('![解题批注]'),text.index('**参考答案**'))
            quiz=z.read('练习/闭卷抽查.md').decode()
            self.assertIn('![已知条件](../图片/',quiz)
            self.assertNotIn('解题批注',quiz)
            self.assertNotIn('延伸资料',quiz)
            self.assertIn(quiz.split('](../')[1].split(')')[0],z.namelist())
        self.assertEqual([i['role'] for i in database(folder)['cards'][0]['images']],['question','answer','reference'])

    def test_no_teacher_hints(self):
        self.publish()
        out=create(self.root,formats='zip,html,md')
        db=database(out)
        self.assertTrue(db['formal'])
        self.assertEqual([c['forecast'] for c in db['cards']],['推断']*3)
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            md=z.read('复习/SAB考前答题手册.md').decode()
            self.assertEqual(md,next(out.glob('*.md')).read_text('utf8'))
            self.assertIn(self.cards[0]['variant']['answer'],md)
            self.assertNotIn('评论题',md)
            self.assertNotIn(self.cards[0]['answer'],z.read('练习/闭卷抽查.md').decode())
            self.assertIn('评论题',z.read('课次资料/L.md').decode())

    def test_no_grade_assigned_from_teacher_words(self):
        self.cards[1].update(forecast='支持',teacher_hints=['往年考过求和，老师随后改口了。'])
        self.publish()
        card=load_course(self.root)[2]['KA']
        self.assertEqual(card['level'],'A')
        self.assertEqual(card['teacher_hints'],self.cards[1]['teacher_hints'])
        self.assertEqual(syn.preflight(self.root,self.path)['各档']['A']['题数'],1)

    def test_legacy_notes_carried_forward(self):
        import exam
        self.p['mode']='exam-v2'
        self.p['audit']=[dict(items=['KA'],signal='支持')]
        self.p['hints']=[dict(kind='强',reason='原版意见',items=['KA'])]
        self.cards[1].pop('forecast')
        exam.migrate(self.p,self.p)
        self.assertEqual(self.cards[1]['forecast'],'支持')
        self.assertEqual(self.cards[1]['teacher_hints'],['原版意见'])
        self.assertEqual(self.cards[1]['level'],'A')

    def test_raw_alongside_summary(self):
        f=self.root/LESSONS/'L.json'
        raw='课间的另一种问法。'
        write(f,dict(read(f),exam_text=raw))
        d=Path(syn.prepare(self.root)['draft'])
        self.assertEqual((d.parent/'原文/L-原始字幕.txt').read_text('utf8'),raw)
        self.assertTrue((d.parent/'原文/L-已有资料.txt').exists())
        self.assertNotIn('audit',read(d))
        self.assertNotIn('hints',read(d))
        self.assertFalse((d.parent/'命题线索.json').exists())
        self.path=d
        self.p['inputs']=read(d)['inputs']
        self.publish()
        for mode in 'ABC':
            out=create(self.root,package=mode,formats='zip,html')
            with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
                places=[n for n in z.namelist() if raw.encode() in z.read(n)]
                self.assertEqual(places,[] if mode=='A' else ['课堂原话/L.md'])
            self.assertNotIn(raw,next(out.glob('*.html')).read_text('utf8'))

    def test_chapter_includes_context_only_without_exporting_other_chapters(self):
        for lid,name in [('Extra','统计'),('Next','数列')]:
            write(self.root/LESSONS/(lid+'.json'),dict(id=lid,title=lid,chapters=[name],
                  exam_text='00:03:02\n'+lid+'全文。',marks=lid+'随课批注'))
        self.p['inputs']=syn.inputs(self.root)[2]
        self.p['chapters'][0]['practice_tip']='还可以练一次画图。'
        self.publish()
        out=create(self.root,formats='zip,html')
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            self.assertIn('00:03:02\nExtra全文。',z.read('课堂原话/Extra.md').decode())
            self.assertIn('Extra随课批注',z.read('课堂原话/Extra.md').decode())
            for index in ('课程总览.md','章节/01/教学资料.md'):
                body=z.read(index).decode()
                self.assertIn('课堂原话/Extra.md',body)
                self.assertIn('还可以练一次画图。',body)
            self.assertNotIn('课堂原话/Next.md',z.namelist())
        db=database(out)
        self.assertEqual(db['roadmap']['chapters'][0]['practice_tip'],'还可以练一次画图。')
        self.assertNotIn('Extra全文',str(db))

    def test_free_form_clues_are_local_and_revision_sensitive(self):
        profile=read(self.root/PROFILE)
        profile['profile'].update(exam_context='不确定考哪几种题',teacher_cues=['一句常用语'],private='私有内容')
        write(self.root/PROFILE,profile)
        path=Path(syn.prepare(self.root)['draft'])
        data=read(path.parent/'资料对照.json')['course']
        self.assertEqual(data['teacher_cues'],['一句常用语'])
        self.assertEqual(data['exam_context'],'不确定考哪几种题')
        self.assertNotIn('私有内容',str(data))
        self.p['inputs']=read(path)['inputs']
        self.publish()
        with self.assertWarnsRegex(UserWarning,'exam_info'):
            out=create(self.root)
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            for n in z.namelist():
                for raw in ['一句常用语','私有内容','不确定考哪几种题']:
                    self.assertNotIn(raw.encode(),z.read(n))
        profile['profile']['teacher_cues'].append('新补充')
        write(self.root/PROFILE,profile)
        self.assertIn('统计',syn.prepare(self.root)['changes']['chapters'])

    def test_exam_handoff_is_curated_and_portable(self):
        cfg=read(self.root/PROFILE)
        notice='6 月 8 日课程通知　第一章简答 5 分。'
        cfg['notices']=[notice]
        cfg['profile'].update(exam_context='私人聊天记录：某同学猜会要求画图',teacher_cues='私人口头禅')
        write(self.root/PROFILE,cfg)
        report=syn.prepare(self.root)
        self.p['inputs']=read(Path(report['draft']))['inputs']
        brief='往年有计算题（课堂 00:10）。\n\n学生回忆可能要求画图，待核。'
        self.p['exam_info']=brief
        self.publish()
        for mode in 'ABC':
            out=create(self.root,package=mode)
            with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
                page=z.read('考试信息.md').decode()
                self.assertIn(notice,page)
                self.assertIn(brief,page)
                for file in ('START_HERE.md','课程总览.md','章节/01/教学资料.md'):
                    self.assertIn('考试信息.md',z.read(file).decode())
                for name in z.namelist():
                    for private in ('私人聊天记录','私人口头禅'):
                        self.assertNotIn(private.encode(),z.read(name))
            self.assertIn('考试信息.md',(out/'如何开始学习.txt').read_text('utf8'))
        next_plan=read(Path(syn.prepare(self.root,chapter='后续章')['draft']))
        self.assertEqual(next_plan['exam_info'],brief)
        self.p['exam_info']='6 月 10 日老师更正　画图可选。'
        self.publish()
        revised=create(self.root,package='C')
        self.assertNotEqual(out,revised)
        with zipfile.ZipFile(next(revised.glob('*.zip'))) as z:
            self.assertIn('画图可选',z.read('考试信息.md').decode())
            self.assertNotIn(brief,z.read('考试信息.md').decode())
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            self.assertIn(brief,z.read('考试信息.md').decode())

    def test_exam_handoff_works_with_only_notices_or_legacy_plan(self):
        self.p.pop('exam_info',None)
        self.publish()
        with zipfile.ZipFile(next(create(self.root).glob('*.zip'))) as z:
            self.assertIn('考试信息.md',z.namelist())
            self.assertNotIn('平均数',z.read('考试信息.md').decode())
        r=self.root/'notice'
        init(r,'通知示例')
        cfg=read(r/PROFILE)
        cfg['notices']=['本届闭卷。范围以后续通知为准。']
        write(r/PROFILE,cfg)
        with zipfile.ZipFile(next(create(r).glob('*.zip'))) as z:
            self.assertIn(cfg['notices'][0],z.read('考试信息.md').decode())
            self.assertFalse(any(n.startswith('章节/') for n in z.namelist()))

    def test_chapter_at_a_time(self):
        r=self.root/'new'
        init(r,'新课')
        raw=r/'输入.srt'
        marks=r/'笔记.txt'
        write(raw,'1\n00:00:00,000 --> 00:00:02,000\n我在卷子上喜欢换个问法。')
        write(marks,'00:01 原话待回看')
        syn.lesson(r,'L1',['甲'],text=raw,marks=marks)
        write(raw,'刚才我说错了。接下来讲乙。')
        syn.lesson(r,'L2',['甲','乙'],text=raw)
        with self.assertRaisesRegex(ValueError,'先按章'):create(r)
        report=syn.prepare(r,chapter='甲')
        self.assertEqual(report['lessons'],['L1','L2'])
        self.assertEqual(syn.status(r)['待整理章节'],['甲','乙'])
        path=Path(report['draft'])
        folder=path.parent/'原文'
        self.assertIn('卷子',(folder/'L1-原始字幕.txt').read_text('utf8'))
        self.assertIn('00:01',(folder/'L1-线索.txt').read_text('utf8'))
        self.assertEqual((folder/'L2-原始字幕.txt').read_text('utf8'),raw.read_text('utf8'))
        self.assertFalse((folder/'L2-线索.txt').exists())
        plan=read(path)
        self.assertEqual(plan['topics'],[])
        plan.update(overview='先甲',topics=[dict(id='T1',title='统计',sources=['L1','L2'],
                                             chapters=['甲'],cards=[self.cards[0]])])
        plan['chapters'][0].update(priority='先学',reason='课程目标',focus='计算',coverage='已整理')
        write(path,plan)
        syn.publish(r,path)
        self.assertEqual(syn.status(r)['待整理章节'],['乙'])
        with zipfile.ZipFile(next(create(r).glob('*.zip'))) as z:
            self.assertNotIn('章节/02/教学资料.md',z.namelist())
            self.assertNotIn('课次资料/L1.md',z.namelist())
            self.assertIn('00:00:00,000 --> 00:00:02,000',z.read('课堂原话/L1.md').decode())
            self.assertIn('00:01 原话待回看',z.read('课堂原话/L1.md').decode())
        write(raw,'下半章。')
        syn.lesson(r,'L3',['乙'],text=raw)
        report=syn.prepare(r,chapter='乙')
        self.assertEqual(report['lessons'],['L2','L3'])
        path=Path(report['draft'])
        next_plan=read(path)
        self.assertEqual(next_plan['topics'],plan['topics'])
        next_plan['chapters'][1].update(priority='后学',reason='示例',focus='运算',coverage='已整理')
        next_plan['topics'].append(dict(id='T2',title='计算',sources=['L2','L3'],
                                        chapters=['乙'],cards=[self.cards[1]]))
        write(path,next_plan)
        syn.publish(r,path)
        self.assertEqual(syn.status(r)['待整理章节'],[])
        with zipfile.ZipFile(next(create(r).glob('*.zip'))) as z:
            self.assertIn('章节/02/教学资料.md',z.namelist())
            self.assertEqual(z.namelist().count('课堂原话/L2.md'),1)
            for i in ('01','02'):
                self.assertIn('../../课堂原话/L2.md',z.read('章节/'+i+'/教学资料.md').decode())
            self.assertIn('章节/01/教学资料.md',z.namelist())
        with self.assertRaisesRegex(ValueError,'同名课次'):syn.lesson(r,'L2',['甲','乙'],text=raw)
        syn.lesson(r,'L2',['甲','乙'],text=raw,replace=True)
        self.assertEqual(len(list((r/LESSONS/'history/L2').glob('*.json'))),1)
        self.assertEqual(syn.status(r)['changes']['chapters'],['甲','乙'])
        self.assertEqual(syn.status(r)['待整理章节'],['甲','乙'])
        with self.assertRaisesRegex(ValueError,'来源已变化'):create(r)

    def test_later_lesson_can_revisit_a_chapter(self):
        self.p['chapters'][0]['coverage']='已整理'
        self.publish()
        extra=self.root/'答疑.txt'
        write(extra,'上周举的例题有个地方要更正一下。')
        syn.lesson(self.root,'L4',['统计','新章'],text=extra)
        report=syn.status(self.root)
        self.assertEqual(set(report['待整理章节']),{'统计','新章'})
        self.assertEqual(report['changes']['chapters'],['统计'])
        self.assertEqual(syn.prepare(self.root,chapter='统计')['lessons'],['L','L4'])

    def test_incomplete(self):
        self.cards[0].pop('points')
        with self.assertRaisesRegex(ValueError,'自评'): self.publish()

    def test_false_commitment(self):
        self.cards[0].update(exam='本届明确考',evidence=[])
        with self.assertRaisesRegex(ValueError,'出处'): self.publish()
        self.cards[0]['evidence']=['课程说明']
        self.cards[0]['exam']='本届明确不考'
        with self.assertRaisesRegex(ValueError,'不考'): self.publish()

    def test_revision_and_order(self):
        self.publish()
        c,_,cards,_,progress=load_course(self.root)
        progress['items']['KB']=dict(wrong=True)
        write(self.root/'00_课程档案/进度.json',progress)
        self.cards[0]['points'].append('写出平均数单位')
        self.publish()
        db=database(create(self.root,personal=True,formats='zip,html'))
        self.assertEqual([x['level'] for x in db['cards']],list('SAB'))
        self.assertNotEqual(db['cards'][0]['revision'],cards['KS']['revision'])
        self.assertEqual(read(syn.prepare(self.root)['draft'])['topics'],self.p['topics'])
        src=self.root/LESSONS/'L.json'
        write(src,dict(read(src),content='重新确定范围'))
        self.assertEqual(syn.status(self.root)['changes']['chapters'],['统计'])

    def test_scope_without_training(self):
        self.cards.extend([dict(id='C',level='C',title='讨论背景',content='旧例不推荐'),
                           dict(id='D',level='D',title='免手绘',exclusion='仅此画法',evidence=['第3页'])])
        self.publish()
        out=create(self.root,formats='zip,html,md')
        self.assertEqual(len(database(out)['cards']),3)
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            for name in ['章节/01/教学资料.md','复习/SAB考前答题手册.md','练习/题库.md']:
                self.assertNotIn('免手绘',z.read(name).decode())
            self.assertIn('免手绘',z.read('证据/依据.md').decode())
