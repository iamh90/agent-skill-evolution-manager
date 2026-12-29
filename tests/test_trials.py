"""整版测试只用临时合成文件。"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sesas.core import Block
from sesas.trials import Laboratory


def cases(name,op='notice-last'):
    def one(n):
        a,b='声明：示例'+str(n),'正文'+str(n)
        return dict(root='保留'+str(n),file=name,input=a+'\n'+b,
                    expected=b+'\n'+a if op=='notice-last' else a+'\n'+b)
    return [[one(n) for n in range(start,start+5)] for start in (0,5)]


class Lab(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.source=self.root/'fixture'
        self.files={'AGENTS.md':'[专项](rules/style.md)','rules/style.md':'keep',
                    'skills/a/SKILL.md':'keep','skills/a/run.py':'raise Exception()'}
        for name,text in self.files.items():
            f=self.source/name
            f.parent.mkdir(exist_ok=True,parents=True)
            f.write_bytes(text.encode())
        self.lab=self.fresh()
        self.parent=self.lab.initialize(self.source,list(self.files))
        self.name='rules/style.md'

    def fresh(self,conditions='local',grant='demo',limits=None):
        return Laboratory(self.root/'vault','user','project',grant=grant,
                          conditions=conditions,limits=limits)

    def go(self,op='notice-last',name=None,**overrides):
        n=name or self.name
        args=dict(patch={n:op},rounds=cases(n),parent=self.parent,reason='分段')
        return self.lab.freeze(**dict(args,**overrides))

    def adopt(self,r):
        self.parent=self.lab.adopt(r['id'],review=r['review'])

    def test_W01_sequence(self):
        a=self.go()
        self.assertEqual(a['status'],'通过')
        self.assertEqual(len({x[k]['run'] for x in a['rounds'] for k in x}),4)
        self.assertTrue(self.go()['cached'])
        self.adopt(a)
        extra='skills/a/SKILL.md'
        combined=cases(self.name)
        for i,group in enumerate(cases(extra)):
            combined[i].extend(dict(c,root='附加'+c['root']) for c in group)
        broken=dict(patch={self.name:'notice-first',extra:'notice-last'},rounds=combined)
        bad=self.go(**broken)
        self.assertEqual(bad['status'],'退化或断言失败')
        with self.assertRaises(Block):
            self.adopt(bad)
        self.assertTrue(self.go(**broken)['cached'])
        fixed=dict(broken['patch'])
        fixed[self.name]='notice-last'
        b=self.go(patch=fixed,rounds=combined)
        self.assertEqual(b['status'],'通过')
        self.adopt(b)
        self.assertEqual(len({a['id'],bad['id'],b['id']}),3)
        for r in (a,b):
            key=r['id']
            self.lab.undo(key,digest=self.lab.undo(key)['digest'])
            if r==a:
                self.assertEqual(self.lab.contents()['skills/a/SKILL.md'],'notice-last')
        self.assertEqual(self.lab.contents(),self.files)
        self.assertEqual(self.lab.contents(original=True),self.files)
        self.assertTrue(all((self.source/n).read_bytes()==v.encode() for n,v in self.files.items()))

    def test_W02_concurrent(self):
        with ThreadPoolExecutor(3) as pool:
            rows=list(pool.map(lambda _:self.go(),range(6)))
        self.assertEqual(sum(not r['cached'] for r in rows),1)
        self.assertEqual(self.go()['status'],'通过')

    def test_W03_interrupt(self):
        with patch('sesas.trials._run',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.go()
        job=self.go()
        self.assertTrue(job['cached'])
        self.assertEqual(self.lab.interrupt(job['id']),'中断待核')
        self.assertEqual(self.go()['status'],'中断待核')
        with self.assertRaises(Block):
            self.lab.adopt(job['id'],review='')

    def test_W04_scope(self):
        for key,value in (('../outside.md','x'),('config.toml','x'),('x.txt','@include missing.md'),
                          ('x.md','[ref](../x)'),('x.md','[ref](https://example.org)'),
                          ('x.md','C:/production/file'),('x.txt','密钥'),('a.py','\x00')):
            with self.subTest(key=key), self.assertRaises(Block):
                self.go(patch={key:value})
        for mode in ('link','symlink'):
            copy=self.source/(mode+'.md')
            try:
                (os.link if mode=='link' else os.symlink)(self.source/'AGENTS.md',copy)
            except OSError:
                continue
            with self.assertRaises(Block):
                Laboratory(self.root/mode,'a','b',grant='a',conditions='local').initialize(self.source,[copy.name])
            copy.unlink()

    def test_W05_stale(self):
        r=self.go()
        with self.assertRaises(Block):
            self.fresh('new').adopt(r['id'],review=r['review'])
        with self.assertRaises(Block):
            self.lab.adopt(r['id'],review=r['review'],automatic=True)
        self.assertRaises(Block,self.go,learned=['保留1'])
        self.assertRaises(Block,self.go,protection=[self.name])
        self.assertNotEqual(self.fresh('new').freeze({self.name:'notice-last'},cases(self.name),
                            parent=self.parent,reason='更新')['id'],r['id'])
        self.lab.stop()
        self.assertRaises(Block,self.adopt,r)
        self.assertRaises(Block,self.fresh(grant='other').contents)

    def test_W06_failures(self):
        for i,err in enumerate((PermissionError(),OSError(28,'full'))):
            with patch('sesas.trials._run',side_effect=err):
                self.assertEqual(self.go('notice-last'+' '*i)['status'],'环境错误')
        with patch('sesas.agent_store.Records.put',side_effect=sqlite3.OperationalError()):
            self.assertRaises(sqlite3.OperationalError,self.go,'notice-last  ')
        self.assertEqual(self.lab.contents(),self.files)

    def test_W07_atomic(self):
        r=self.go()
        self.adopt(r)
        preview=self.lab.undo(r['id'])
        self.adopt(self.go(name='skills/a/SKILL.md'))
        with self.assertRaises(Block):
            self.lab.undo(r['id'],digest=preview['digest'])
        self.assertEqual(self.lab.contents()[self.name],'notice-last')
        self.assertRaises(Block,self.adopt,r)

    def test_W35_freeze_invalidate(self):
        a=self.go()
        changed=cases(self.name)
        changed[0][0]['expected']='不同的核对标准'
        b=self.go(rounds=changed)
        self.assertNotEqual(a['id'],b['id'])
        self.assertRaises(Block,self.adopt,a)
        self.assertEqual(self.lab.inspect(b['id'])['diff'][0]['before'],'keep')
        self.assertEqual(self.lab.contents(),self.files)

    def test_W36_withdraw(self):
        x=self.go()
        self.adopt(x)
        preview=self.lab.undo(x['id'],withdraw=True)
        self.assertRaises(Block,self.lab.undo,x['id'],digest=preview['digest'])
        self.lab.undo(x['id'],withdraw=True,digest=preview['digest'])
        self.assertRaises(Block,self.go,patch={self.name:'notice-last','skills/a/SKILL.md':'notice-last'})
        self.assertEqual(self.lab.contents(),self.files)

    def test_W37_inert_program(self):
        r=self.go(patch={self.name:'notice-last','skills/a/run.py':'raise RuntimeError()'})
        self.assertEqual(r['status'],'证据不足')
        self.assertRaises(Block,self.adopt,r)

    def test_W38_one_local_regression(self):
        # 同一变更有九个改善和一个失败，均值不得掩盖唯一的错误。
        rows=cases(self.name)
        rows[1][-1]['expected']=rows[1][-1]['input']
        job=self.go(rounds=rows)
        self.assertEqual(job['status'],'退化或断言失败')
        self.assertRaises(Block,self.adopt,job)
        self.assertEqual(self.lab.contents(),self.files)

    def test_W39_required_protection(self):
        self.lab=Laboratory(self.root/'protected','a','b',grant='demo',conditions='local')
        self.parent=self.lab.initialize(self.source,list(self.files),protected=[self.name])
        self.assertRaises(Block,self.go)
