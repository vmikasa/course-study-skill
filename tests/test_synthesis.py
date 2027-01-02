"""Only synthetic sources. Check the delivered artifacts as well as plan validation."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from sample import sample
from course import init,read,write,PROFILE,LESSONS
from export import create,load_course
from test_flexibility import database
import evidence
import synthesis as syn


def question(k='K', **kwargs):
    x=dict(id=k, qid='Q'+k,title='平均数', level='A', goal='会算并解释', method='计算',
           basis='课堂举例',question='二和四的平均数？',answer='三',type='计算',evidence=['第 2 页'])
    return dict(x,**kwargs)


class CourseSynthesis(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.r=Path(tmp.name)/'示例'
        init(self.r,'样本课')

    def doc(self,n,cards,chapter='统计'):
        write(self.r/LESSONS/(n+'.json'),dict(id=n,title=n+' 记录',chapter=chapter,
                                             content='第 '+n+' 次原始笔记',cards=cards))

    def draft(self):
        report=syn.prepare(self.r,preview=True)
        self.d=Path(report['draft'])
        p=read(self.d)
        p['overview']='先看数据，再选合适的指标。'
        for ch in p['chapters']:
            ch.update(focus='解释并计算',priority='先学',reason='有课堂计算示例')
        self.p=p
        return p['topics']

    def approve(self):
        write(self.d,self.p)
        return syn.publish(self.r,self.d)

    def test_same_topic_cross_chapters_and_multiple_questions(self):
        for i in range(1,4):
            self.doc('L'+str(i),[question(evidence=['课次 '+str(i)])], '应用' if i==3 else '统计')
        t=self.draft()[0]
        self.assertEqual(t['chapters'],['统计','应用'])
        t['cards']=[question(),question('B',question='能用来描述异常值吗？',answer='均值易受极端值影响。')]
        self.p['chapters'].append(dict(title='第四章',coverage='缺资料',priority='待定',focus='待补',reason='未收到课件'))
        self.approve()
        out=create(self.r,formats='md,zip,html')
        db=database(out)
        self.assertEqual(len(db['cards']),2)
        self.assertEqual(len(db['roadmap']['topics']),1)
        self.assertEqual(db['cards'][0]['lessons'],['L1','L2','L3'])
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            f=lambda n:z.read(n).decode()
            self.assertEqual(f('章节/01/教学资料.md').count('二和四的平均数？'),1)
            self.assertNotIn('二和四的平均数？',f('章节/02/教学资料.md'))
            self.assertIn('../../章节/01/教学资料.md',f('章节/02/教学资料.md'))
            self.assertIn('缺资料',f('课程总览.md'))
            self.assertIn('L3/K',f('证据/跨课综合.md'))
            self.assertIn('第 L3 次',f('课次资料/L3.md'))
            self.assertEqual(len(json.loads(f('知识点与章节.json'))['topics']),1)
            self.assertEqual(f('练习/题库.md').count('二和四的平均数？'),1)
            self.assertEqual(f('复习/SAB综合背诵.md'),next(out.glob('*.md')).read_text('utf8'))

    def test_scoped_exclusion(self):
        self.assertTrue((self.r/LESSONS).is_dir())
        self.doc('A',[question()])
        self.doc('B',[question()],'读图')
        t=self.draft()[0]
        t['cards']=[question(),dict(id='draw',kind='范围线索',title='不必手绘',chapter='读图',
                       level='D',exclusion='只免手绘',sources=['B/K'],evidence=['通知第 2 条'])]
        self.approve()
        out=create(self.r,formats='zip,html')
        card=next(x for x in database(out)['cards'] if x['id']=='draw')
        self.assertEqual(card['chapters'],['读图'])
        self.assertEqual(card['lessons'],['B'])
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            self.assertNotIn('不必手绘',z.read('章节/01/教学资料.md').decode())
            self.assertIn('不必手绘',z.read('章节/02/教学资料.md').decode())
        t['cards'][-1]['chapter']='另一本教材'
        with self.assertRaisesRegex(ValueError,'条目章节'):self.approve()

    def test_conditional_and_unresolved(self):
        self.doc('A',[question()])
        self.doc('B',[question(level='D',exclusion='只排除证明',evidence=['第 4 页'])])
        t=self.draft()[0]
        with self.assertRaisesRegex(ValueError,'处理理由'): self.approve()
        t['decision']='课件只排除证明，计算仍练。'
        with self.assertRaisesRegex(ValueError,'综合条目'): self.approve()
        t['pending']='录音末句缺失'
        self.approve()
        db=database(create(self.r,formats='zip,html'))
        self.assertEqual(db['cards'][0]['kind'],'待查问题')
        self.assertNotIn('answer',db['cards'][0])
        t['cards']=[question(level='S',exclusion='只排除证明')]
        self.approve()
        self.assertEqual(database(create(self.r,formats='zip,html'))['cards'][0]['pending'],t['pending'])
        t['level']='D'
        with self.assertRaisesRegex(ValueError,'排除范围'): self.approve()

    def test_input_drift_stable_progress_and_notice(self):
        self.doc('A',[question(),question('B',title='总量')])
        self.draft()
        self.approve()
        out=create(self.r)
        c,_,cards,_,progress=load_course(self.r)
        progress['items']['K']=dict(state='掌握',revision=cards['K']['revision'],note='复查')
        write(self.r/'00_课程档案/进度.json',progress)
        self.doc('A',[question(answer='两个数之和除以 2，结果为 3'),question('B',title='总量')])
        self.assertEqual(syn.status(self.r)['changes']['topics'],['K'])
        with self.assertRaisesRegex(ValueError,'来源已变化'): create(self.r)
        self.draft()
        self.approve()
        fresh=create(self.r)
        self.assertNotEqual(out,fresh)
        _,_,updated,_,p=load_course(self.r)
        self.assertNotEqual(updated['K']['revision'],p['items']['K']['revision'])
        self.assertEqual(cards['B']['revision'],updated['B']['revision'])
        self.assertEqual(p,progress)
        cfg=read(self.r/PROFILE)
        cfg['notices']=['考查范围更新']
        write(self.r/PROFILE,cfg)
        self.assertFalse(syn.status(self.r)['current'])
        with self.assertRaises(ValueError): self.approve()
        self.assertTrue(out.exists())

    def test_missing_and_incremental(self):
        self.doc('A',[question()])
        self.draft()
        self.approve()
        self.doc('B',[question('K2',basis='第 2 次补充')])
        change=syn.prepare(self.r,preview=True)['changes']
        self.assertIn('K',change['topics'])
        self.assertEqual(change,syn.status(self.r)['changes'])
        t=self.draft()[0]
        self.p['topics']=self.p['topics'][:1]
        with self.assertRaisesRegex(ValueError,'未归入'): self.approve()
        t.update(sources=['A/K','B/K2'],decision='互补，保留两处证据',cards=[question()])
        self.approve()
        self.assertEqual(len(load_course(self.r)[2]),1)
        self.assertTrue(syn.status(self.r)['current'])
        self.p['chapters'][0].update(coverage='缺资料')
        with self.assertRaises(ValueError): self.approve()
        self.p['chapters'][0].update(coverage='部分')
        t['sources'].append('不存在')
        with self.assertRaises(ValueError): self.approve()

    def test_notes_and_mixed_course(self):
        self.doc('A',[])
        self.doc('B',[question(chapter='第一章'),question('K2',chapter='第二章')])
        ts=self.draft()
        self.assertEqual(ts[0]['sources'],['A'])
        ts[0]['summary']='关于均值的补充资料'
        self.approve()
        db=database(create(self.r,formats='zip,html'))
        self.assertEqual({x['chapter'] for x in db['cards']},{'第一章','第二章','统计'})
        self.assertEqual(len([x for x in db['cards'] if x['kind']=='资料']),1)
        self.assertNotIn('inputs',db['roadmap'])
        self.assertNotIn('inventory',str(db))

    def test_bound_images_and_corrections(self):
        self.r=self.r.parent/'图'
        sample(self.r)
        evidence.correction(self.r,'K4','第三页','第四根','高度对比')
        evidence.accept(self.r,'K4','核对过')
        t=self.draft()[3]
        self.approve()
        create(self.r)
        card=read(self.r/LESSONS/'02.json')['cards'][0]
        t['cards']=[dict(card,answer='最高在第四位置')]
        self.approve()
        with self.assertRaisesRegex(ValueError,'核听'):create(self.r)
        evidence.accept(self.r,'K4','保留原意')
        with self.assertRaisesRegex(ValueError,'原图'):create(self.r)
        evidence.reconcile(self.r,'K4','相符','原始图','核准')
        create(self.r)


if __name__=='__main__':
    unittest.main()
