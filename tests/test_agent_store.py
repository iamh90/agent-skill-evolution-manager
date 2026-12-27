"""E 组。每个用例只使用私有临时目录。"""
import json
import tempfile
import unittest
from pathlib import Path
from skillevo.agent_store import Vault
from skillevo.core import Block, Store, sha


class PrivateStore(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.v=Vault(self.root/'资料','甲','开发')

    def set_value(self,v,value):
        def handler(db):
            db.put('case','one',value)
            return dict(id='one')
        seal=v.change('set',{'value':value},handler,False,'')['digest']
        return v.change('set',{'value':value},handler,True,seal)

    def test_E01_preview_isolation(self):
        v=self.v
        v.change('x',{},lambda d: d.put('case','one',1) or {},False,'')
        self.assertFalse(v.home.exists())
        self.set_value(v,{'test':'A'})
        for other in [Vault(v.home,'乙','开发'),Vault(v.home,'甲','其他')]:
            with other.open() as d:
                self.assertIsNone(d.get('case','one'))
        with v.open() as d:
            self.assertEqual(d.need('case','one'),{'test':'A'})
        with self.assertRaises(Block):
            v.change('set',{},lambda d:d.put('case','one',2) or {},True,'0'*64)
        with v.open() as d:
            self.assertEqual(d.need('case','one'),{'test':'A'})

    def test_E07_current_only(self):
        v=self.v
        self.set_value(v,{'a':'b'})
        path=self.root/'资料.json'
        p=v.backup(path)
        self.assertFalse(path.exists())
        v.backup(path,True,p['digest'])
        new=Vault(self.root/'新机','甲','开发')
        wrong=Vault(new.home,'乙','开发')
        with self.assertRaises(Block):
            wrong.restore(path,p['epoch'])
        r=new.restore(path,p['epoch'])
        new.restore(path,p['epoch'],True,r['digest'])
        with new.open() as db:
            self.assertEqual(db.need('case','one'),{'a':'b'})
            self.assertEqual(len(list(db.rows('audit'))),2)
        with self.assertRaises(Block):
            new.restore(path,p['epoch'])
        self.set_value(v,{'a':'changed'})
        empty=Vault(self.root/'另一机','甲','开发')
        with self.assertRaises(Block):
            empty.restore(path,v.snapshot()['epoch'])
        path.write_text(path.read_text(encoding='utf8').replace('"b"','"c"'),encoding='utf8')
        with self.assertRaises(Block):
            empty.restore(path,p['epoch'])

    def test_E13_old_database_untouched(self):
        old=self.root/'old'
        s=Store(old)
        s.close()
        db=old/'state.sqlite3'
        before=sha(db.read_bytes())
        with self.assertRaises(Block):
            Vault(old,'甲','开发')
        self.set_value(self.v,{'x':1})
        self.assertEqual(before,sha(db.read_bytes()))
        s=Store(old,True)
        self.assertEqual(s.version,2)
        s.close()

    def test_E13_sparse_preview_and_concurrent_stale_write(self):
        v=self.v
        self.set_value(v,'initial')
        original=v.file.read_bytes()
        def edits(db):
            db.put('case','abc','前')
            db.put('case','zzz','后')
            db.put('case','one','替换')
            db.put('case','missing','待删除')
            db.drop('case','missing')
            self.assertIsNone(db.get('case','missing'))
            self.assertEqual(db.need('case','one'),'替换')
            self.assertEqual(list(db.rows('case')),[('abc','前'),('one','替换'),('zzz','后')])
            return {'items':dict(db.rows('case'))}
        draft=v.change('review',{},edits,False,'')
        self.assertEqual(original,v.file.read_bytes())
        self.set_value(v,'other')
        with self.assertRaises(Block):
            v.change('review',{},edits,True,draft['digest'])
        with v.open() as db:
            self.assertEqual(list(db.rows('case')),[('one','other')])
        fresh=v.change('review',{},edits,False,'')
        saved=v.change('review',{},edits,True,fresh['digest'])
        self.assertEqual(fresh['items'],saved['items'])

    def test_E13_hardlink(self):
        v=self.v
        self.set_value(v,'private')
        alias=self.root/'alias'
        alias.hardlink_to(v.file)
        with self.assertRaises(Block):
            v.snapshot()
        self.assertEqual(alias.read_bytes(),v.file.read_bytes())
