"""Regression examples for scope, evidence changes and incomplete courses."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
import zipfile

from sample import sample
from course import read, write, digest, init, PROFILE, LESSONS
import evidence
import groups
import operations
import timing
from delivery import canonical
from export import create, load_course
from media import flag
import test_receipts


def database(out):
    html=next(out.glob('*.html')).read_text('utf8')
    return json.loads(html.split('id="db" type="application/json">')[1].split('</script>')[0])


def ziptext(out,name):
    with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
        return z.read(name).decode()


class StudyItems(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.first=self.root/LESSONS/'01.json'
        self.second=self.root/LESSONS/'02.json'

    def change(self,f,i,**kwargs):
        doc=read(f)
        doc['cards'][i].update(kwargs)
        write(f,doc)

    def test_practice_with_unresolved_format(self):
        sample(self.root)
        self.change(self.first,1,pending='题型未定',exam='课堂举例')
        out=create(self.root,formats='html,md,zip')
        card=next(x for x in database(out)['cards'] if x['id']=='K2')
        self.assertEqual((card['level'],card['kind'],card['pending']),('A','练习','题型未定'))
        text=ziptext(out,'复习/SAB综合背诵.md')
        main,extra=text.split('## 附录')
        self.assertIn('课堂举例',main)
        self.assertIn('题型未定',main)
        self.assertNotIn('〔K3〕',main)
        self.assertIn('〔K3〕',extra)
        self.assertIn('〔K6〕',extra)
        bank=ziptext(out,'练习/题库.md')
        self.assertIn('题型未定',bank)
        self.assertNotIn('Q6',bank)
        self.assertIn('题型未定',next(out.glob('*.md')).read_text('utf8'))

    def test_free_text_is_not_a_structured_claim(self):
        sample(self.root)
        for basis in ('教师建议练习','不能说必考','往年必考，本届未定','是否必考？','不是必考','不一定考','本届必考吗','不意味着本届必考'):
            self.change(self.first,1,basis=basis,evidence=[])
            create(self.root)
        self.change(self.first,1,exam='本届分值已定')
        with self.assertRaisesRegex(ValueError,'出处'): create(self.root)
        self.change(self.first,1,evidence=['本学期通知第 3 条'])
        create(self.root)

    def test_untouched_and_changed_visual_claims(self):
        sample(self.root)
        card=load_course(self.root)[2]['K4']
        self.change(self.second,0,title=card['title']+' ',method='看图',detail='别处的补充')
        self.assertEqual(card['revision'],load_course(self.root)[2]['K4']['revision'])
        self.change(self.second,0,evidence=['另一条课堂依据'])
        with self.assertRaisesRegex(ValueError,'原图'): create(self.root)
        evidence.reconcile(self.root,'K4','相符','另一条课堂依据','已重新对照')
        create(self.root)
        self.change(self.second,0,answer='其实反过来')
        with self.assertRaises(ValueError): create(self.root)

    def test_source_aggregation_and_user_edit(self):
        sample(self.root)
        evidence.correction(self.root,'K1','00:10','保留原话','练习适用范围')
        evidence.accept(self.root,'K1','已对照')
        self.change(self.first,0,method='闭卷',detail='新增背景')
        item=read(self.first)['cards'][0]
        doc=read(self.second)
        doc['cards'].append(dict(item,evidence=['第二课另有说明']))
        write(self.second,doc)
        c=load_course(self.root)[2]['K1']
        self.assertEqual(len(c['evidence']),2)
        self.change(self.first,0,evidence=['替换原始来源'])
        with self.assertRaisesRegex(ValueError,'本人核听'): create(self.root)
        evidence.accept(self.root,'K1','核实改动')
        create(self.root)
        self.change(self.first,0,answer='矛盾答案')
        with self.assertRaisesRegex(ValueError,'多份内容'): create(self.root)

    def test_legacy_records_require_only_necessary_checks(self):
        sample(self.root)
        item=read(self.first)['cards'][0]
        path=evidence.where(self.root,'corrections','K1')
        write(path,dict(applied=canonical(item),decision='已处理'))
        create(self.root)
        path=evidence.where(self.root,'checks','K4')
        old=read(path)
        del old['version']
        write(path,old)
        with self.assertRaisesRegex(ValueError,'旧核图'): create(self.root)
        evidence.reconcile(self.root,'K4','仅图','无音频','已复用原图记录')
        create(self.root)

    def test_notices_and_notes_only(self):
        init(self.root,'部分资料')
        with self.assertRaises(ValueError): create(self.root)
        c=read(self.root/PROFILE)
        c['notices']=['考试可带直尺']
        write(self.root/PROFILE,c)
        out=create(self.root,formats='zip,html')
        self.assertEqual(database(out)['cards'],[])
        self.assertIn('考试可带直尺',ziptext(out,'课程总览.md'))
        self.assertIn('考试可带直尺',ziptext(out,'复习/SAB综合背诵.md'))
        c['notices']=[]
        write(self.root/PROFILE,c)
        write(self.first,dict(id='L01',title='第一课',content='仅有课堂文字'))
        out=create(self.root,package='A',formats='html,zip,md')
        self.assertIn('仅有课堂文字',ziptext(out,'章节/01/教学资料.md'))
        self.assertIn('仅有课堂文字',database(out)['supplemental'][0]['text'])
        self.assertIn('仅有课堂文字',next(out.glob('*.md')).read_text('utf8'))

    def test_materials_do_not_become_exercises(self):
        init(self.root,'材料')
        write(self.first,dict(id='L1',title='片段',cards=[
            dict(id='N',kind='通知',title='考试时间',content='见教务通知'),
            dict(id='S',kind='范围线索',title='推导',basis='仅限了解'),
            dict(id='P',title='未知',question='这个条件适用吗？',level='A'),
            dict(id='M',kind='资料',title='资料',content='仅有原图注释')]))
        out=create(self.root,formats='zip,html')
        self.assertEqual(len(database(out)['cards']),4)
        self.assertNotIn('这个条件',ziptext(out,'练习/题库.md'))
        self.assertIn('这个条件',ziptext(out,'复习/SAB综合背诵.md').split('## 附录')[1])
        self.change(self.first,2,kind='练习',qid='P1')
        with self.assertRaisesRegex(ValueError,'完整练习'):create(self.root)


class Tuning(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def test_custom_grouping(self):
        write(self.root/'plan.json',dict(windows=list(range(15))))
        self.assertEqual([len(g) for g in groups.plan(self.root,13)],[13,2])
        d=self.root/'other'
        write(d/'plan.json',dict(windows=list(range(15))))
        for sizes in ([5,7],[0,15],[4,12],[]):
            with self.assertRaises(ValueError):groups.plan(d,sizes=sizes)
        self.assertEqual([len(g) for g in groups.plan(d,sizes=[2,10,3])],[2,10,3])

    def test_tuning_does_not_override_bad_time(self):
        rows=[[0,1000,'话']]
        self.assertTrue(timing.inspect(rows,'话',6000)['check'])
        self.assertFalse(timing.inspect(rows,'话',6000,dict(pause_ms=6000))['check'])
        self.assertEqual(list(flag(rows,6000,6000)),[])
        for cfg in ({'pause_ms':0},{'span_ms':False},{'anchor_ms':-1},{'oops':123}):
            with self.assertRaises(ValueError): timing.inspect(rows,'话',6000,cfg)
        with self.assertRaises(ValueError):
            timing.inspect([[0,101600,'话']],'话',96000,dict(span_ms=120000))

    def test_review_receipt_states(self):
        clips=[]
        for i,fields in enumerate([dict(text='讲解'),dict(speech_state='silent',silence_reason='环境音'),
                    dict(silence_reason='远处声音不明'),dict(nonce_checked=False),None]):
            f=self.root/f'{i}.wav'
            write(f,b'hash check')
            clips.append(dict(start=i*500,end=(i+1)*500,file=f.name,sha=digest(f)))
            if fields is not None:
                write(f.with_suffix('.json'),dict(dict(text='',cues=[],sha=digest(f),nonce_checked=True,heard=True),**fields))
        write(self.root/'selection.json',dict(clips=clips,review_ms=2500))
        report=operations.coverage(self.root)
        self.assertEqual([report[k] for k in ['received_ms','speech_ms','silent_ms','unclear_ms']],[1500,500,500,500])
        self.assertEqual((report['missing'],report['invalid']),(['4.wav'],['3.wav']))
        self.assertEqual(report['needs_check'],['2.wav'])


class GroupSummary(unittest.TestCase):
    setUp=test_receipts.Guards.setUp
    ticket=test_receipts.Guards.ticket

    def test_long_summary_retained(self):
        from delivery import record
        groups.plan(self.d)
        record(self.d,0,self.ticket(group=0))
        note='甲'*610+'末尾的限定'
        groups.finish(self.d,0,note)
        done=groups.collect(self.d)['done'][0]
        self.assertTrue(done['note'].endswith('…'))
        self.assertEqual(read(self.d/done['full_note'])['note'],note)
