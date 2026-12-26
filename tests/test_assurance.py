import io
import importlib
from unittest.mock import patch
from test_release import Managed
from skillevo.host import *

class Assurance(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.i=self.bind()

    def test_C37_shared_fetch(self):
        b=self.bind(self.live.with_name('b'))
        self.commit(self.body+b'new=yes\n')
        calls=[]
        mod=importlib.import_module('skillevo.merge')
        original=mod.git
        def tracked(*args,**kwargs):
            if 'fetch' in args:
                calls.append(args)
            return original(*args,**kwargs)
        with patch.object(mod,'git',tracked):
            results=batch(self.s,[self.i,b])
            self.assertEqual(len(calls),1)
        self.assertEqual(len(results),2)
        self.assertNotEqual(results[0]['proposal'],results[1]['proposal'])
        approve(self.s,results[0]['proposal'],results[0]['digest'])
        publish(self.s,[results[0]['proposal']])
        self.assertEqual(release(self.s,b)['commit'],self.first)
        self.assertNotEqual(release(self.s,self.i)['commit'],self.first)

    def test_C38_batch_binary_and_duplicate(self):
        for name in ['first.bin','第二 份.bin','empty.dat']:
            (self.repo/name).write_bytes(b'' if name=='empty.dat' else b'\x00\n\r\xff\x00 blob 18\n')
        self.commit(self.body+b'append\n')
        _,tree=upstream(instance(self.s,self.i)['info'],base=self.first)
        self.assertEqual(tree['first.bin'],tree['第二 份.bin'])
        self.assertEqual(tree['empty.dat'][0],b'')
        oid=b'f'*40
        for data in [b'',oid+b' blob 3\nab\n',oid+b' blob 3\nabc\nextra']:
            with self.assertRaises(Block):
                read_blobs(io.BytesIO(data),{oid:3})

    def test_C39_independent_holdout(self):
        for n in range(5):
            case_add(self.s,self.i,dict(family=str(n),kind='option',key='currency',input=str(n),expected='KRW',split='holdout'))
        policy(self.s,[self.i],'auto','auto',True)
        self.commit(self.body+b'currency=KRW\n')
        q=stage(self.s,self.i)
        result=evaluate(self.s,q['proposal'])
        self.assertEqual(result['holdout'],1)
        with self.assertRaises(Block):
            auto(self.s,q['proposal'])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_C40_train_holdout_equivalence(self):
        case_add(self.s,self.i,dict(family='比率',kind='scale',split='train',key='ratio',input=100,expected=110))
        with self.assertRaises(Block):
            case_add(self.s,self.i,dict(family='别名',kind='scale',split='holdout',key='ratio',input='100.0',expected=110))

    def test_C41_reject_invalid_assertions(self):
        for kind,val in [('option',None),('scale','NaN'),('contains',1),('absent','true'),('option',{'metadata':'bad'})]:
            with self.subTest(kind=kind),self.assertRaises(Block):
                case_add(self.s,self.i,dict(family='a',kind=kind,split='train',key='format',expected=val))
        self.assertIsNone(run_case('ratio=1\nstep=0\nround=up',dict(kind='scale',key='ratio',input=100)))
        self.assertIsNone(run_case('ratio=1\nstep=-1\nround=up',dict(kind='scale',key='ratio',input=100)))

    def test_C42_risky_settings_never_automatic(self):
        keys=['allow_network','enableShell','telemetry','grantAccess','run_command']
        for k in keys:
            case_add(self.s,self.i,dict(family=k,kind='option',split='holdout',key=k.lower(),expected='yes'))
        policy(self.s,[self.i],'auto','auto',True)
        self.commit(self.body+''.join(k.lower()+'=yes\n' for k in keys).encode())
        q=stage(self.s,self.i)
        with self.assertRaises(Block):
            auto(self.s,q['proposal'])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_C43_worker_reuses_review_evaluation(self):
        self.commit(self.body+b'awaiting\n')
        a=worker(self.s)[0]
        b=worker(self.s)[0]
        self.assertEqual(a['proposal'],b['proposal'])
        self.assertEqual(self.s.sql('select count(*) from runs').fetchone()[0],1)
        case_add(self.s,self.i,dict(family='keep',kind='contains',split='holdout',key='keep',expected=True))
        c=worker(self.s)[0]
        self.assertNotEqual(b['proposal'],c['proposal'])
        self.assertEqual(self.s.sql('select count(*) from runs').fetchone()[0],2)

    def test_C44_no_silent_diff_truncation(self):
        self.commit(self.body+('行'*6500+'最后一项\n').encode())
        q=stage(self.s,self.i)
        self.assertIn('最后一项',diff(self.s,q['proposal'])['changes']['SKILL.md'])

    def test_C45_preserve_eol_in_two_sided_merge(self):
        path=self.live.with_name('b')
        old=b'\xef\xbb\xbf'+self.body.replace(b'draft',b'polite').replace(b'\n',b'\r\n')
        (path/'SKILL.md').write_bytes(old)
        j=self.bind(path)
        self.commit(self.body.replace(b'term=old',b'term=new'))
        publish(self.s,[self.ready(j)])
        self.assertEqual((path/'SKILL.md').read_bytes(),old.replace(b'term=old',b'term=new'))

    def test_C46_header_multiline(self):
        body='---\nname: glossary\ndescription: >-\n  用术语表\n  做翻译\nmetadata:\n  short-description: 简介\n---\n'.encode()
        parsed=metadata(body)
        self.assertEqual(parsed['description'],'用术语表 做翻译')
        self.assertEqual(parsed['name'],'glossary')
        for text in ['name: demo\nname: second\ndescription: ok','name: &x demo\ndescription: *x','name: f\ndescription: |\n']:
            with self.assertRaises(Block):
                metadata(('---\n'+text+'\n---\n').encode())

    def test_C47_runtime_context_conflict(self):
        self.commit(self.body+b'round=up\nround=down\n')
        with self.assertRaises(Block):
            stage(self.s,self.i)

    def test_C48_legacy_snapshot_isolation(self):
        local=self.live.with_name('b')
        (local/'notes.txt').write_text('manual')
        i=self.bind(local)
        initial=instance(self.s,i)['active']
        (self.repo/'resource.bin').write_bytes(b'\x00\x01')
        self.commit(self.body+b'update\n')
        q=stage(self.s,i)
        evidence=diff(self.s,q['proposal'])
        self.assertNotIn('\x00',evidence['changes']['resource.bin'])
        approve(self.s,q['proposal'],q['digest'])
        result=publish(self.s,[q['proposal']])
        self.assertEqual((local/'notes.txt').read_text(),'manual')
        publish(self.s,rollback={i:initial})
        self.assertEqual(index(read_tree(local)),release(self.s,i,initial)['D'])
        self.assertFalse((local/'resource.bin').exists())
