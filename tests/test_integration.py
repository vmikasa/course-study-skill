"""Synthetic text-only publishing and regression checks. No private course media."""
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest.mock import patch

import sample
import course, groups, integrate, media
import adjudicate, operations
from course import read, write, digest
from delivery import issue, record
from export import create


class Integration(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=self.root=Path(tmp.name)
        course.init(root,'测试')
        d=self.d=root/'.cache/L1/test'
        d.mkdir(parents=True)
        f=root/'source.wav'
        with wave.open(str(f),'wb') as out:
            out.setparams((1,2,16000,0,'NONE',''))
            out.writeframes(bytes(96000))
        cfg=read(root/course.PROFILE)
        windows=[]
        for i in range(3):
            key=f'w{i*1000:010}'
            windows.append(dict(id=key,start=max(0,i*1000-100),end=min(3000,i*1000+1100),
                                core=[i*1000,(i+1)*1000]))
            audio=d/(key+'.wav')
            write(audio,f.read_bytes())
            write(audio.with_suffix('.sha256'),digest(audio))
        write(d/'plan.json',dict(course=cfg['id'],key='L1',source=str(f),sha=digest(f),
              settings=dict(cfg['settings'],align='qwen'),windows=windows,ms=3000,track=0))

    def register(self,grouped=True):
        if grouped:groups.plan(self.d,2)
        for i,text in enumerate(['⟦这次⟧不考推导。','老师：这次不考⟦推导。概念要懂。⟧','概念要懂。⟦后面还有例题。⟧']):
            with patch('delivery.challenge',return_value=('123456',b'fixture')):
                t=issue(self.d,i,self.root,group=i//2 if grouped else None)
            record(self.d,i,dict(sha=t['sha'],attempt=t['attempt'],model='fixture',audio_code='123456',
                   heard=True,kind='正课',text=text,cues=['未授权线索'],notes='私人备注'))
        if grouped:
            for i in [0,1]:groups.finish(self.d,i,'完成')
        self.path=integrate.prepare(self.d)
        rev=read(self.path/'review.json')
        rev['seams']={'0-1':dict(drop_left='推导。',drop_right='老师：这次不考',note='保留不考'),
                      '1-2':dict(drop_right='概念要懂。',note='概念要求仅一次')}
        rev.update(no_review_reason='模拟单模型',
                   events=[dict(windows=[0,1],quote='不考推导')])
        return rev

    def test_orthogonal_output(self):
        cfg=read(self.root/course.PROFILE)['settings']
        self.assertEqual((cfg['output_goal'],cfg['listen'],cfg['package'],cfg['depth']),('A','B','B','B'))
        other=self.root/'other'
        course.init(other,'回放','B')
        self.assertEqual(read(other/course.PROFILE)['settings']['output_goal'],'B')
        self.assertEqual(course.DEFAULT['output_goal'],'A')
        with self.assertRaises(ValueError):course.init(other,'错误','X')
        with self.assertRaisesRegex(ValueError,'缺少已核听'):integrate.prepare(self.d)

    def test_transcript_events_reach_exam_review_without_new_audio(self):
        import synthesis
        rev=self.register(False)
        v=integrate.finish(self.d,rev,integrate.preview(self.d,rev).name)
        synthesis.lesson(self.root,'L1',['第一章'])
        self.assertEqual(read(self.root/course.LESSONS/'L1.json')['transcript'],v)
        path=Path(synthesis.prepare(self.root,chapter='第一章')['draft'])
        orig=path.parent/'原文'
        self.assertEqual((orig/'L1-核准全文.txt').read_text('utf8'),integrate.approved(self.root,'L1',v)['text'])
        marks=(orig/'L1-原话标记.txt').read_text('utf8')
        self.assertIn('不考推导',marks)
        self.assertNotIn('私人备注',marks)
        plan=read(path)
        plan['chapters'][0].update(priority='先学',reason='课程目标',focus='写出定义')
        plan['topics']=[dict(id='T1',title='统计',chapters=['第一章'],sources=['L1'],cards=[dict(id='med',qid='q',title='中位数定义',type='模拟简答',
            question='中位数如何定义？',goal='说出排序和两个分支',method='背诵',level='S',
            basis='大纲要求，独立预测',answer='排序后，奇数项取中心，偶数项取两个中心值的均值。',
            points=['先排序','区分奇偶'],evidence=['第一课原文'])])]
        plan.update(overview='只练定义')
        write(path,plan)
        synthesis.publish(self.root,path)
        with zipfile.ZipFile(next(create(self.root,formats='zip,html').glob('*.zip'))) as z:
            self.assertIn('不考推导',z.read('课堂原话/L1.md').decode())
            manual=z.read('复习/SAB考前答题手册.md').decode()
            self.assertIn('中位数如何定义',manual)
            self.assertNotIn('推导',manual)

    def test_all_joins_and_group_audit(self):
        rev=self.register()
        c=groups.collect(self.d)
        self.assertEqual(c['seams'],[[0,1,1000],[1,2,2000]])
        self.assertEqual(c['group_seams'],[[1,2,2000]])
        with self.assertRaisesRegex(ValueError,'0-1'):groups.audit(self.d,dict(groups=c['signature'],seams={'1-2':'有'}))
        del rev['seams']['0-1']
        with self.assertRaisesRegex(ValueError,'相邻'):integrate.preview(self.d,rev)

    def test_drop_twice_and_repetition(self):
        rev=self.register(False)
        rev['seams']['0-1']['drop_left']='不考推导。'
        with self.assertRaisesRegex(ValueError,'双删'):integrate.preview(self.d,rev)
        ws=[dict(text='他重复强调',start=0,end=1200),dict(text='强调，要记住',start=900,end=2000)]
        x={'0-1':dict(note='重复')}
        with self.assertRaisesRegex(ValueError,'重复'):integrate.join(ws,x)
        x['0-1']['exception']='独立复听听到两次强调'
        self.assertEqual(''.join(integrate.join(ws,x)),'他重复强调强调，要记住')
        x['0-1']['drop_right']='完全不存在'
        with self.assertRaisesRegex(ValueError,'匹配'):integrate.join(ws,x)
        x['0-1']['drop_right']=ws[1]['text']
        with self.assertRaisesRegex(ValueError,'整段'):integrate.join(ws,x)
        ws[0]['text']='使用数据库'
        ws[1]['text']='使用数据库管理'
        with self.assertRaisesRegex(ValueError,'重复'):
            integrate.join(ws,{'0-1':dict(drop_left='据库',drop_right='使用',note='待查')})

    def test_release_no_srt_or_alignment(self):
        rev=self.register()
        self.assertIn('私人备注',(self.path/'clues.json').read_text('utf8'))
        self.assertNotIn('私人备注',(self.path/'windows.json').read_text('utf8'))
        p=integrate.preview(self.d,rev)
        self.assertEqual((p/'全文.txt').read_text('utf8'),'这次不考推导。概念要懂。后面还有例题。')
        with self.assertRaises(ValueError):integrate.finish(self.d,rev,'wrong')
        import synthesis
        rev['events'][0]['reading']='不排除概念'
        v=integrate.finish(self.d,rev,integrate.preview(self.d,rev).name)
        synthesis.lesson(self.root,'L1',['第一章'])
        path=Path(synthesis.prepare(self.root,chapter='第一章')['draft'])
        plan=read(path)
        plan['chapters'][0].update(focus='理解概念',reason='课堂要求',priority='先学')
        plan.update(overview='先认识定义',topics=[dict(id='T1',title='概念',sources=['L1'],
                    chapters=['第一章'],pending='尚缺例题')])
        write(path,plan)
        synthesis.publish(self.root,path)
        out=create(self.root)
        self.assertFalse((self.root/'04_正式字幕').exists())
        with zipfile.ZipFile(next(out.glob('*.zip'))) as z:
            self.assertIn('课堂原话/L1.md',z.read('章节/01/教学资料.md').decode())
            body=z.read('课堂原话/L1.md').decode()
            self.assertIn('这次不考推导',body)
            self.assertIn('不排除概念',body)
            for k in ('私人备注','未授权线索',str(self.root),'audio_code'):self.assertNotIn(k,body)
        with zipfile.ZipFile(next(create(self.root,package='A').glob('*.zip'))) as z:
            self.assertNotIn('课堂原话/L1.md',z.namelist())
        rev['edits']=[dict(before='后面还有例题',after='后面还有两道例题',basis='复听末句')]
        newer=integrate.preview(self.d,rev)
        integrate.finish(self.d,rev,newer.name)
        with self.assertRaisesRegex(ValueError,'新版'):create(self.root)

    def test_quotes_preserve_source_sign_case_and_decimal(self):
        rev=self.register(False)
        rev['edits']=[dict(before='后面还有例题',after='例题读数为-1.2mV',basis='复听')]
        event=dict(windows=[2],quote='-1.2mV',reading='例题数值')
        rev['events'].append(event)
        with self.assertRaisesRegex(ValueError,'引文'):integrate.preview(self.d,rev)
        event['basis']='复听修订'
        p=integrate.preview(self.d,rev)
        self.assertTrue(read(p/'核对.json')['contexts'][1]['before'].endswith('例题读数为'))
        for q in ('1.2mV','+1.2mV','-12mV','-1.2MV','不考推导'):
            event['quote']=q
            with self.assertRaisesRegex(ValueError,'引文'):integrate.preview(self.d,rev)

    def test_adopted_visual_meaning_reaches_chapter_and_zip(self):
        import synthesis
        first=self.register(False)
        note=dict(id='v1',kind='visual',source='GPT 查图',start=60,end=1050,text='私人原始观察')
        adjudicate.register(self.d,[note])
        final=read(adjudicate.reconcile(self.d,first)/'final.json')
        row=final['rulings']['note/v1']
        row.update(action='采纳',reason='私有依据',target='不考推导')
        with self.assertRaisesRegex(ValueError,'reading'):
            integrate.preview(self.d,final)
        row['target']='第 7 页圈出的是中位数公式'
        final['events'][0]['reading']=row['target']
        integrate.finish(self.d,final,integrate.preview(self.d,final).name)
        synthesis.lesson(self.root,'L1',['第一章','第二章'])
        path=Path(synthesis.prepare(self.root,chapter='第一章')['draft'])
        self.assertIn(row['target'],(path.parent/'原文/L1-原话标记.txt').read_text('utf8'))
        self.assertNotIn('中位数',(path.parent/'原文/L1-核准全文.txt').read_text('utf8'))
        plan=read(path)
        plan['overview']='第一章先学概念'
        plan['chapters'][0].update(priority='先学',reason='课堂圈画',focus='理解公式')
        plan['topics']=[dict(id='T1',title='中位数',chapters=['第一章'],sources=['L1'],
                             summary='理解概念，不考推导')]
        write(path,plan)
        synthesis.publish(self.root,path)
        with zipfile.ZipFile(next(create(self.root).glob('*.zip'))) as z:
            out=z.read('课堂原话/L1.md').decode()
            self.assertIn(row['target'],out)
            self.assertIn('查图及综合核查 1 条',out)
            self.assertNotIn('私有依据',out)
            self.assertNotIn(note['text'],out)

    def test_second_pass_external_decisions_and_export(self):
        first=self.register(False)
        del first['no_review_reason']
        frozen=integrate.draft(self.d,first)
        self.assertIn('这次不考推导',(frozen/'初稿全文.txt').read_text('utf8'))
        self.assertEqual(read(frozen/'初稿.json'),first)
        with self.assertRaisesRegex(ValueError,'no_review_reason'):
            integrate.preview(self.d,first)
        notes=[dict(id=f's{i}',source='私人复听记录',start=100,end=950,text=t)
               for i,t in enumerate(('下次','下次，可能','此处有异读','在谈例题'))]
        adjudicate.register(self.d,notes)
        with self.assertRaisesRegex(ValueError,'逐条'):
            integrate.preview(self.d,first)
        folder=adjudicate.reconcile(self.d,first)
        self.assertEqual(read(folder/'初稿.json'),first)
        final=read(folder/'final.json')
        for i,action in enumerate(('采纳','部分采纳','存疑','保留原稿')):
            final['rulings'][f'note/s{i}'].update(action=action,reason='上下文限定',target='下次不考',
                                                  pending='适用范围待核')
        with self.assertRaisesRegex(ValueError,'对应区间'):
            integrate.preview(self.d,final)
        final['edits']=[dict(before='这次',after='下次',basis='核对听辨')]
        final['events'][0].update(quote='下次不考推导',basis='核对',reading='限于推导')
        row=final['rulings']['note/s2']
        row['pending']=''
        with self.assertRaisesRegex(ValueError,'仍未确定'):
            integrate.preview(self.d,final)
        row.update(pending='是否指例题待核',reason='')
        with self.assertRaisesRegex(ValueError,'理由'):
            integrate.preview(self.d,final)
        row['reason']='异读'
        p=integrate.preview(self.d,final)
        version=integrate.finish(self.d,final,p.name)
        body=integrate.handout(integrate.approved(self.root,'L1',version))
        self.assertIn('下次不考推导',body)
        self.assertIn('是否指例题待核',body)
        self.assertNotIn('私人复听记录',body)
        self.assertIn('有效收音回执 0 条',body)
        adjudicate.register(self.d,[dict(notes[0],id='other',start=2200,end=2600)])
        with self.assertRaisesRegex(ValueError,'复听证据'):
            integrate.approved(self.root,'L1',version)
        with self.assertRaisesRegex(ValueError,'逐条'):
            integrate.finish(self.d,final,p.name)
        updated=read(adjudicate.reconcile(self.d,final)/'final.json')
        self.assertEqual(updated['rulings']['note/s2'],row)
        updated['rulings']['note/other'].update(action='采纳',reason='核听',target='下次不考')
        with self.assertRaisesRegex(ValueError,'对应区间'):
            integrate.preview(self.d,updated)

    def test_verified_and_missing_results(self):
        first=self.register()
        d=operations.prepare_review(self.d,[[200,600],[1500,1900]])
        p=d/'200-600.json'
        obj=dict(sha=digest(p.with_suffix('.wav')),heard=True,nonce_checked=True,
                 text='不考',model='test',cues=['考查对象'])
        write(p,obj)
        final=read(adjudicate.reconcile(self.d,first)/'final.json')
        ok,missing=d.name+'/200-600',d.name+'/1500-1900'
        final['rulings'][ok].update(action='采纳',reason='相符',target='不考')
        final['rulings'][missing].update(action='保留原稿',reason='未返回')
        with self.assertRaisesRegex(ValueError,'只能存疑'):
            integrate.preview(self.d,final)
        final['rulings'][missing].update(action='存疑',pending='限定不清')
        view=integrate.preview(self.d,final)
        write(p,dict(obj,text='换了一次听辨'))
        with self.assertRaisesRegex(ValueError,'复听记录已变'):
            integrate.finish(self.d,final,view.name)
        write(p,dict(obj,nonce_checked=False))
        fresh=read(adjudicate.reconcile(self.d,final)/'final.json')
        self.assertEqual(fresh['rulings'][ok]['action'],'')
        fresh['rulings'][ok].update(action='采纳',reason='不成立',target='不考')
        with self.assertRaisesRegex(ValueError,'只能存疑'):
            integrate.preview(self.d,fresh)
        write(p,'{"partial":')
        self.assertEqual(adjudicate.collect(self.d)[ok]['state'],'无效')

    def test_stale_and_unverified(self):
        rev=self.register(False)
        integrate.preview(self.d,dict(rev,events=[]))
        rev['events'][0]['quote']='本届必考'
        with self.assertRaisesRegex(ValueError,'引文'):integrate.preview(self.d,rev)
        rev['events'][0]['quote']='不考推导'
        p=integrate.preview(self.d,rev)
        v=integrate.finish(self.d,rev,p.name)
        write(p/'全文.txt','手改')
        with self.assertRaisesRegex(ValueError,'手动'):integrate.preview(self.d,rev)
        with self.assertRaisesRegex(ValueError,'复核'):integrate.finish(self.d,rev,p.name)
        write(self.d/'w0000000000.heard.json',{'text':'另稿'})
        with self.assertRaises(ValueError):integrate.approved(self.root,'L1',v)
        with self.assertRaises(ValueError):integrate.preview(self.d,rev)
