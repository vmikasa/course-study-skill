import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import sample
from course import init, read, write, digest, PROFILE
from delivery import issue, record
from media import status, publish
import timing


class Guards(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root=self.root=Path(folder.name)
        init(root,'测试')
        self.d=root/'.cache/L1/planned'
        src=root/'src.wav'
        self.d.mkdir(parents=True)
        with wave.open(str(src),'wb') as out:
            out.setparams((1,2,16000,0,'NONE',''))
            out.writeframes(bytes(32000*9))
        self.w=self.d/'w0000000000.wav'
        write(self.w,src.read_bytes())
        write(self.w.with_suffix('.sha256'),digest(self.w))
        self.obj=dict(heard=True,model='test',kind='正课',text='可能不考',cues=[])
        c=read(root/PROFILE)
        plan=dict(source=str(src),sha=digest(src),ms=9000,track=0,key='L1',course=c['id'],
                  settings=c['settings'],windows=[dict(id=self.w.stem,start=0,end=9000,core=[0,9000])])
        write(self.d/'plan.json',plan)
        self.review=dict(sync_checked=True,gaps_checked=True,timing='听音',
                         source='合成',review_notes='自测',rows=[[0,650,'可能不考']])

    def ticket(self,**opts):
        with patch('delivery.challenge',return_value=('012345',b'fixture')):
            t=issue(self.d,0,self.root,**opts)
        return dict(self.obj,attempt=t['attempt'],sha=t['sha'],audio_code='012345')

    def test_subtitles_need_review_decision(self):
        import adjudicate
        record(self.d,0,self.ticket())
        adjudicate.register(self.d,[dict(id='r',source='test',text='可能不考',start=0,end=600)])
        with self.assertRaisesRegex(ValueError,'逐条'):
            publish(self.d,self.review)
        final=read(adjudicate.reconcile(self.d,self.review)/'final.json')
        final['rulings']['note/r'].update(action='采纳',reason='一致',target='可能不考')
        self.assertTrue(publish(self.d,final).exists())

    def test_no_audio_no_record(self):
        with self.assertRaises(ValueError): record(self.d,0,dict(self.obj,sha=digest(self.w)))
        t=self.ticket()
        self.assertEqual(status(self.d)['states'],['issued'])
        with self.assertRaises(ValueError): record(self.d,0,dict(t,audio_code='654321'))
        self.assertEqual(status(self.d)['states'],['failed'])
        with self.assertRaises(ValueError): record(self.d,0,t)
        t=self.ticket()
        write(self.w.with_suffix('.listen.wav'),b'fixt')
        with self.assertRaises(ValueError): record(self.d,0,t)
        self.assertEqual(status(self.d)['heard_ms'],0)
        with self.assertRaises(ValueError): publish(self.d,self.review)

    def test_verified_tail_is_not_completed(self):
        t=self.ticket()
        with self.assertRaises(ValueError): record(self.d,0,dict(t,text=''))
        self.assertEqual(status(self.d)['states'],['received'])
        self.assertEqual(status(self.d)['heard_ms'],0)
        with self.assertRaises(ValueError): publish(self.d,self.review)
        record(self.d,0,t)
        self.assertEqual(status(self.d)['states'],['recorded'])

    def test_wrong_source_and_code_in_body(self):
        t=self.ticket()
        with self.assertRaises(ValueError): record(self.d,0,dict(t,text='可能不考。0 1 2 3 4 5'))
        self.assertEqual(status(self.d)['heard_ms'],0)
        with self.assertRaises(ValueError): record(self.d,0,dict(t,sha='other'))
        record(self.d,0,t)
        self.assertEqual(status(self.d)['heard_ms'],9000)
        plan=read(self.d/'plan.json')
        plan['track']=1
        write(self.d/'plan.json',plan)
        with self.assertRaises(ValueError): publish(self.d,self.review)

    def test_replay_mutation_and_restore(self):
        old=self.ticket()
        new=self.ticket()
        with self.assertRaises(ValueError): record(self.d,0,old)
        record(self.d,0,new)
        with self.assertRaises(ValueError): record(self.d,0,new)
        with self.assertRaises(ValueError): self.ticket()
        self.assertEqual(status(self.d)['heard_ms'],9000)
        path=self.w.with_suffix('.heard.json')
        write(path,dict(read(path),text='一定考'))
        with self.assertRaises(ValueError): publish(self.d,self.review)
        record(self.d,0,self.ticket(redo=True))
        self.assertTrue(publish(self.d,self.review).exists())
        self.w.with_suffix('.receipt.json').unlink()
        self.assertEqual(status(self.d)['states'],['legacy'])
        with self.assertRaises(ValueError): publish(self.d,self.review)

    def test_alignment_bounds(self):
        for rows in ([[0,101600,'不考']],[[0,0,'不考']],[[0,70,'不'],[55,100,'考']],
                     [[-10,10,'不考']],[[0,10,'考']],[[1,0,'不考']]):
            with self.assertRaises(ValueError): timing.inspect(rows,'不考',96000)
        self.assertEqual(timing.inspect([[0,0,'不'],[500,980,'考']],'不考',1000)['check'],[['anchor',0,0]])
        with self.assertRaises(ValueError): timing.inspect([[0,300,'3.5']],'−3.5',500)
        self.assertEqual(timing.inspect([[0,0,'不'],[0,200,'考']],'不考',500)['rows'],[[0,200,'不考']])

    def test_publish_requires_evidence(self):
        p=read(self.d/'plan.json')
        p['settings']['align']='qwen'
        write(self.d/'plan.json',p)
        record(self.d,0,self.ticket())
        path,_,_,ref=timing.context(self.d,0)
        with self.assertRaises(ValueError): publish(self.d,self.review)
        with self.assertRaises(ValueError): timing.save(self.d,0,[[0,9001,'可能不考']],'test',ref)
        self.assertEqual(read(path)['state'],'invalid')
        with self.assertRaises(ValueError): publish(self.d,self.review)
        obj=timing.save(self.d,0,[[0,650,'可能不考']],'test',ref)
        with self.assertRaises(ValueError): publish(self.d,self.review)
        with self.assertRaises(ValueError): timing.approve(self.d,0,'stale','核对末尾')
        timing.approve(self.d,0,obj['signature'],'末尾停顿已回听')
        publish(self.d,self.review)
        record(self.d,0,self.ticket(redo=True))
        with self.assertRaises(ValueError): publish(self.d,self.review)
        with self.assertRaises(ValueError): timing.save(self.d,0,[[0,650,'可能不考']],'test',ref)
