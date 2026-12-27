import tempfile
import unittest
from pathlib import Path
import json
import shutil
from unittest.mock import patch
from types import SimpleNamespace

import sample
import test_receipts
import groups
import evidence
import operations
import gemini
import gemini_visual
import adjudicate
import subprocess
import segments
from delivery import issue,record
from media import publish,prepare
from course import LESSONS,NOTES,write,read,init
from export import create,load_course


class NewWorkflow(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)

    def test_long_lecture_defaults(self):
        init(self.root,'模拟长课')
        src=self.root/'lecture.wav'
        src.write_bytes(b'fixture')
        total=6239050
        db=[-24]*(total//20)
        db[8600:8660]=[-65]*60
        with patch('media.probe',return_value=dict(ms=total,audio=1)), patch('segments.levels',return_value=db):
            d=prepare(self.root,'L1',src)
            self.assertEqual(d,prepare(self.root,'L1',src,180000,3000,adaptive=True))
        p=read(d/'plan.json')
        ws=p['windows']
        self.assertTrue(p['adaptive'])
        self.assertEqual(len(ws),35)
        self.assertEqual(ws[0]['core'],[0,172600])
        self.assertEqual(ws[0]['end'],175600)
        self.assertEqual(ws[1]['start'],169600)
        self.assertEqual(ws[-1]['core'][1],total)
        self.assertTrue(all(a['core'][1]==b['core'][0] for a,b in zip(ws,ws[1:])))
        dispatch=groups.dispatch(d)
        self.assertEqual(dispatch['mode'],'grouped')
        self.assertEqual(dispatch['workers'],2)
        self.assertEqual(dispatch['queue'],list(range(12)))
        self.assertEqual([len(g) for g in groups.plan(d)],[3]*11+[2])
        self.assertEqual(groups.dispatch(d,solo=True)['workers'],0)
        self.assertEqual(groups.dispatch(d,workers=1)['workers'],1)

    def test_dispatch_does_not_change_existing_audio_tickets(self):
        d=self.root
        p=dict(settings=dict(primary='GPT',source='audio'),windows=[dict(id=f'w{i}') for i in range(6)])
        write(d/'plan.json',p)
        self.assertEqual(groups.dispatch(d,solo=True)['mode'],'single')
        for source,primary in [('existing','GPT'),('audio','Gemini')]:
            write(d/'plan.json',dict(p,settings=dict(primary=primary,source=source)))
            self.assertEqual(groups.dispatch(d)['mode'],'single')
        write(d/'plan.json',dict(p,windows=p['windows'][:3]))
        self.assertEqual(groups.dispatch(d)['mode'],'single')
        write(d/'plan.json',p)
        write(d/'w0.receipt.json',dict(state='issued'))
        self.assertEqual(groups.dispatch(d)['mode'],'single')
        self.assertFalse((d/'groups.json').exists())

    def test_legacy_fixed_resume(self):
        init(self.root,'模拟旧课')
        src=self.root/'legacy.wav'
        src.write_bytes(b'fixture')
        with patch('media.probe',return_value=dict(ms=6239050,audio=1)), patch('segments.levels') as scan:
            old=prepare(self.root,'L1',src,90000,3000,adaptive=False)
            scan.assert_not_called()
            plan=read(old/'plan.json')
            self.assertNotIn('adaptive',plan)
            self.assertEqual(len(plan['windows']),70)
            self.assertEqual(plan['windows'][0]['core'],[0,90000])
            assignment=groups.plan(old,6)
            self.assertEqual(groups.plan(old),assignment)
            with self.assertRaises(ValueError): groups.plan(old,3)
            scan.return_value=[]
            self.assertNotEqual(old,prepare(self.root,'L1',src))
            self.assertEqual(plan,read(old/'plan.json'))
            self.assertEqual(groups.groups(old),assignment)

    def test_moving_cuts(self):
        db=[-24]*11000
        db[4100:4160]=[-65]*60
        segments1=segments.windows(220000,90000,3000,db)
        self.assertEqual(segments1[0]['core'][1],82600)
        self.assertEqual(segments1[1]['core'],[82600,180000])
        self.assertEqual(segments1[-1]['core'][1],220000)
        self.assertEqual(segments.windows(220000,90000,3000,[-5]*11000),
                         segments.windows(220000,90000,3000))
        self.assertEqual(segments.windows(181000,90000,3000,db)[-1]['core'][1],181000)

    def test_round_freeze(self):
        out=sample.sample(self.root)
        frozen=operations.freeze(self.root,'first',out)
        self.assertGreater(operations.verify(frozen),1)
        with self.assertRaises(FileExistsError): operations.freeze(self.root,'first',out)
        write(self.root/LESSONS/'01.json','newer')
        operations.verify(frozen)
        write(frozen/LESSONS/'01.json','tamper')
        with self.assertRaises(ValueError): operations.verify(frozen)

    def test_image_conflict_and_correction(self):
        sample.sample(self.root)
        f=self.root/LESSONS/'02.json'
        doc=read(f)
        doc['cards'][0]['answer']='第二根，待查'
        write(f,doc)
        with self.assertRaises(ValueError): create(self.root)
        doc['cards'][0]['answer']='按图第四根最高'
        write(f,doc)
        evidence.reconcile(self.root,'K4','冲突','录音说第二根','按图第四根最高')
        cards=load_course(self.root)[2]
        self.assertIn('录音说第二根',cards['K4']['basis'])
        evidence.correction(self.root,'K4','00:13','说的是第二根','可能指别页')
        with self.assertRaises(ValueError): create(self.root)
        evidence.accept(self.root,'K4','保留原话，题图另答')
        create(self.root)
        image=self.root/'02_课件与教材/图一.png'
        write(image,image.read_bytes()+b'changed')
        with self.assertRaises(ValueError): create(self.root)

    def test_exam_hint_does_not_change_required_answer(self):
        sample.sample(self.root)
        rev=load_course(self.root)[2]['K1']['revision']
        p=self.root/LESSONS/'01.json'
        doc=read(p)
        doc['cards'][0]['reminder']='过去考过'
        write(p,doc)
        self.assertEqual(rev,load_course(self.root)[2]['K1']['revision'])

    def test_review_limits(self):
        self.assertEqual(operations.merge([[400,500],[100,490],[500,800]],1000),[[100,800]])
        with self.assertRaises(ValueError): operations.merge([[20,1100]],1000)
        budget=self.root/'budget.json'
        write(budget,dict(minutes=1))
        gemini.reserve(budget,55000,'abc','engine')
        with self.assertRaises(ValueError): gemini.reserve(budget,5001,'abc','engine')
        self.assertEqual(len(read(budget)['attempts']),1)
        raw=dict(status='SUCCESS',response=dict(text='老师 0 1 2 3 4 5',audio_code='012345',cues=[]))
        with self.assertRaises(ValueError): gemini.decode(json.dumps(raw),'012345')


class LocalIntegration(unittest.TestCase):
    setUp=test_receipts.Guards.setUp
    ticket=test_receipts.Guards.ticket

    def test_group_stale(self):
        self.assertEqual(groups.plan(self.d),[[0]])
        with self.assertRaises(ValueError): issue(self.d,0,self.root,group=1)
        with self.assertRaises(ValueError): groups.finish(self.d,0,'未完成')
        record(self.d,0,self.ticket(group=0))
        groups.finish(self.d,0,'模拟')
        report=groups.collect(self.d)
        self.assertEqual(report['pending'],[])
        with self.assertRaises(ValueError): publish(self.d,self.review)
        publish(self.d,dict(self.review,groups=report['signature']))
        record(self.d,0,self.ticket(group=0,redo=True))
        self.assertTrue(groups.collect(self.d)['pending'])
        with self.assertRaises(ValueError): publish(self.d,dict(self.review,groups=report['signature']))

    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg required')
    def test_review_receipts(self):
        with self.assertRaises(ValueError): operations.prepare_review(self.d,[[0,9000]])
        with self.assertRaises(ValueError): operations.prepare_review(self.d,[[0,3000]],0.01)
        folder=operations.prepare_review(self.d,[[0,2000],[1500,3000]])
        self.assertEqual(operations.coverage(folder)['missing'],['0-3000.wav'])
        clip=read(folder/'selection.json')['clips'][0]
        response=dict(sha=clip['sha'],heard=True,nonce_checked=True,text='可能不考',uncertain=['背景音干扰'],sent_ms=12000)
        write(folder/'0-3000.json',response)
        report=operations.coverage(folder)
        self.assertEqual(report['received_ms'],3000)
        self.assertEqual(report['needs_check'],['0-3000.wav'])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_gemini_visual_after_audio(self):
        folder=operations.prepare_review(self.d,[[0,2000]])
        key=folder.name+'/0-2000'
        receipt=folder/'0-2000.json'
        args=dict(screen=self.root/'private.mp4',frames=[100],clip=(0,800),consent_visuals=True)
        with self.assertRaises(ValueError): gemini_visual.review(self.d,key)
        with self.assertRaises(ValueError): gemini_visual.review(self.d,key,**args)
        raw=dict(sha=read(folder/'selection.json')['clips'][0]['sha'],model='gemini',heard=True,
                 nonce_checked=True,text='看这里',uncertain=['哪一行？'],cues=[dict(time='00:01',quote='这里')])
        write(receipt,raw)
        with self.assertRaises(ValueError): gemini_visual.review(self.d,key,screen=args['screen'],frames=[100])
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=red:s=64x64:r=10',
                        '-i',str(self.w),'-t','1',str(args['screen'])],check=True)
        calls=[]
        run=subprocess.run
        def local(cmd,**kw):
            if cmd[0]!='mock-agy': return run(cmd,**kw)
            calls.append(cmd)
            self.assertIn(raw['text'],cmd[-1])
            self.assertIn('00:01',cmd[-1])
            self.assertNotIn('private.mp4',cmd[-1])
            files=list(kw['cwd'].iterdir())
            self.assertCountEqual([p.suffix for p in files],['.mp4','.png'])
            self.assertEqual(gemini_visual.probe(next(p for p in files if p.suffix=='.mp4'))['audio'],0)
            return SimpleNamespace(stdout=json.dumps(dict(status='SUCCESS',response=dict(text='核图补充'))))
        with patch('gemini_visual.shutil.which',return_value='mock-agy'),patch('subprocess.run',side_effect=local):
            note=gemini_visual.review(self.d,key,**args)
            self.assertEqual(gemini_visual.review(self.d,key,**args),note)
            self.assertEqual(len(calls),1)
        self.assertEqual(read(receipt),raw)
        self.assertEqual(operations.coverage(folder)['received_ms'],2000)
        link='note/'+note['id']
        self.assertEqual(adjudicate.collect(self.d)[link]['state'],'外部记录')
        with self.assertRaisesRegex(ValueError,'授权'):
            gemini_visual.relisten(self.d,link,self.root)
        budget=self.root/'budget.json'
        write(budget,dict(minutes=0))
        reply=dict(status='SUCCESS',response=dict(text='看这里',comparison='画面只补足对象',audio_code='023456'))
        with patch('gemini.challenge',return_value=('023456',self.w.read_bytes())), \
             patch('gemini.shutil.which',return_value='agy'), \
             patch('gemini.subprocess.run',return_value=SimpleNamespace(stdout=json.dumps(reply).encode())) as call:
            def replay():
                return gemini_visual.relisten(self.d,link,self.root,consent_audio=True,budget=budget)
            with self.assertRaisesRegex(ValueError,'预算'):
                replay()
            write(budget,dict(minutes=1))
            result=replay()
            prompt=call.call_args.args[0][-1]
            for value in ('看这里','核图补充','00:01'): self.assertIn(value,prompt)
            self.assertNotIn('private.mp4',prompt)
            self.assertEqual(result['receipt']['comparison'],'画面只补足对象')
            self.assertEqual(result,replay())
            self.assertEqual(len(read(budget)['attempts']),1)
        self.assertEqual(read(receipt),raw)
        self.assertEqual(operations.coverage(folder)['received_ms'],2000)
        write(receipt,dict(raw,text='已更改'))
        self.assertEqual(adjudicate.collect(self.d)[link]['state'],'无效')
        self.assertEqual(adjudicate.collect(self.d)['note/'+result['id']]['state'],'无效')

    def test_gemini_review_background(self):
        write(self.root/NOTES,'学生个人判断，勿外发')
        context='微机原理，本节介绍可编程定时器。'
        reply=dict(status='SUCCESS',response=dict(text='听辨结果',audio_code='012345'))
        proc=SimpleNamespace(stdout=json.dumps(reply).encode('utf8'))
        with patch('gemini.challenge',return_value=('012345',self.w.read_bytes())), \
                patch('gemini.shutil.which',return_value='agy'),patch('gemini.subprocess.run',return_value=proc) as run:
            for name,kwargs in [('first',dict(background=context)),('next',{})]:
                gemini.listen(self.w,'gemini',self.root,self.root/(name+'.json'),consent=True,**kwargs)
                cmd=run.call_args.args[0]
                prompt=cmd[cmd.index('-p')+1]
                self.assertEqual(context in prompt,name=='first')
                self.assertNotIn('学生个人判断',prompt)
                self.assertNotIn('听辨结果',prompt)

    def test_gemini_mock_primary(self):
        for n in range(10):
            data=self.w.read_bytes()
            write(self.root/f'{n}.wav',data[:-2]+b'xy')
        response=dict(status='SUCCESS',response=dict(text='可能不考',audio_code='000000'))
        proc=SimpleNamespace(stdout=json.dumps(response).encode('utf8'))
        out=self.root/'receipt.json'
        with patch('delivery.secrets.choice',return_value='0'),patch('gemini.shutil.which',return_value='agy'), \
                patch('gemini.subprocess.run',return_value=proc) as run:
            gemini.primary_listen(self.d,0,'gemini',self.root,out,consent=True,effort='xhigh')
            self.assertIn('--effort',run.call_args.args[0])
        self.assertFalse(read(out)['needs_review'])
        self.assertEqual(read(out)['cues'],[])
        self.assertTrue(publish(self.d,self.review).exists())
