"""版本保护，使用独立临时目录与离线 Git。"""
import unittest
from unittest.mock import patch
from test_release import Managed
from skillevo.host import *
from skillevo.restore import extract,reconcile
from skillevo.archive import export,restore

class Continuity(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.a=self.bind()

    def proposal_for(self,*ids):
        self.commit(self.body+b'next=yes\n')
        return [self.ready(i) for i in (ids or [self.a])]

    def test_C01_edit_after_rename(self):
        ps=self.proposal_for()
        def fault(step):
            if step=='renamed':
                next((self.home/'staging').glob('*/old/SKILL.md')).write_bytes(self.body+b'external\n')
        with self.assertRaises(Block):
            publish(self.s,ps,inject=fault)
        self.assertTrue(self.live.is_dir(),'原件移走后，外部补写不能留下空缺')
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body+b'external\n')
        self.assertEqual(release(self.s,self.a)['commit'],self.first)
        with self.assertRaises(Block):
            publish(self.s,ps)
        self.assertEqual(reconcile(self.s,self.a)['changed'],['SKILL.md'])

    def test_C02_conflict_does_not_block_group_recovery(self):
        b=self.bind(self.live.with_name('b'))
        ps=self.proposal_for(self.a,b)
        first,second=[Path(instance(self.s,i)['path']) for i in sorted([self.a,b])]
        def fault(step):
            if step=='commit':
                (first/'SKILL.md').write_bytes(b'external')
                raise OSError('aborted')
        with self.assertRaises((Block,OSError)):
            publish(self.s,ps,inject=fault)
        self.assertEqual((first/'SKILL.md').read_bytes(),b'external')
        self.assertEqual((second/'SKILL.md').read_bytes(),self.body)
        self.assertEqual(release(self.s,b)['commit'],self.first)
        self.assertEqual(release(self.s,self.a)['commit'],self.first)
        self.assertTrue(list((self.home/'journal').glob('*.json')))
        (first/'SKILL.md').write_bytes(self.body)
        recover(self.s)
        self.assertFalse(list((self.home/'journal').glob('*.json')))

    def test_C03_partial_staging_never_blocks_retry(self):
        ps=self.proposal_for()
        def incomplete(files,folder):
            folder.mkdir(parents=True)
            (folder/'SKILL.md').write_bytes(files['SKILL.md'][0][:4])
            raise OSError(28,'模拟空间不足')
        with patch('skillevo.release.materialize',side_effect=incomplete):
            with self.assertRaises((OSError,Block)):
                publish(self.s,ps)
        recover(self.s)
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
        publish(self.s,ps)
        self.assertIn(b'next=yes',(self.live/'SKILL.md').read_bytes())

    def test_C04_never_store_sensitive_drift(self):
        original=self.live/'SKILL.md'
        dummy_value = b'X' * 28  # Synthetic payload for the sensitive-file regression test.
        secret = self.body + b'\napi_key=' + dummy_value
        original.write_bytes(secret)
        with self.assertRaises(Block):
            check_live(self.s,instance(self.s,self.a))
        self.assertFalse((self.home/'objects'/sha(secret)).exists())
        with self.assertRaises(Block):
            reconcile(self.s,self.a,'import',True,reconcile(self.s,self.a,'import')['digest'])
        self.assertFalse((self.home/'objects'/sha(secret)).exists())
        self.assertEqual(original.read_bytes(),secret)

    def test_C05_block_overlapping_extract(self):
        rid=instance(self.s,self.a)['active']
        with self.assertRaises(Block):
            extract(self.s,self.a,rid,self.live/'nested')

    def test_C06_old_restore_blocked_when_rule_withdrawn(self):
        s=self.s
        feedback(s,self.a,'task','correction','只用本地术语表',remember=True)
        rule=learn(s)[0]
        decision(s,rule['id'],'selected')
        publish(s,[self.ready(self.a,[rule])])
        rid=instance(s,self.a)['active']
        dest=self.root/'restored'
        seal=extract(s,self.a,rid,dest)['digest']
        decision(s,rule['id'],'revoked')
        with self.assertRaises(Block):
            extract(s,self.a,rid,dest,True,seal)
        self.assertFalse(dest.exists())

    def test_C07_mismatched_source(self):
        self.commit(self.body.replace(b'name: demo',b'name: other'))
        with self.assertRaises(Block):
            adopt(self.s,self.live.with_name('b'),str(self.repo),self.git('rev-parse','HEAD'))

    def test_C08_unknown_live_does_not_freeze_unrelated_instance(self):
        b=self.bind(self.live.with_name('b'))
        p,q=self.proposal_for(self.a,b)
        def fault(step):
            if step=='switched':
                (self.live/'SKILL.md').write_bytes(b'external')
                raise SystemExit(1)
        with self.assertRaises(SystemExit):
            publish(self.s,[p],inject=fault)
        publish(self.s,[q])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),b'external')
        self.assertIn(b'next=yes',(self.live.with_name('b')/'SKILL.md').read_bytes())
        self.assertTrue(list((self.home/'journal').glob('*.json')))

    def test_C09_empty_folder_is_preserved(self):
        empty=self.live.with_name('b')/'素材'/'原件'
        empty.mkdir(parents=True)
        b=self.bind(empty.parents[1])
        rid=instance(self.s,b)['active']
        publish(self.s,self.proposal_for(b))
        self.assertTrue(empty.is_dir())
        publish(self.s,rollback={b:rid})
        self.assertTrue(empty.is_dir())
        self.assertFalse(list(empty.iterdir()))

    def test_C10_abrupt_subprocess_exit(self):
        # No exception unwinding, no finally hooks. Exercise SQLite hot journal recovery.
        ps=self.proposal_for()
        client="""
import os,sys
from skillevo.release import Store,publish
def abort(at):
    if at==sys.argv[3]:
        os._exit(71)
publish(Store(sys.argv[1]),[sys.argv[2]],inject=abort)
"""
        expected=self.s.one('select active from instances where id=?',self.a)['active']
        for phase in ('prepared','renamed','switched','commit'):
            with self.subTest(phase=phase):
                result=subprocess.run([sys.executable,'-B','-X','utf8','-c',client,str(self.home),ps[0],phase],
                                      cwd=ROOT,timeout=30,capture_output=True)
                self.assertEqual(result.returncode,71,result.stderr)
                self.assertEqual(len(list((self.home/'journal').glob('*.json'))),1)
                with contextlib.closing(Store(self.home)) as fresh:
                    recover(fresh)
                    recover(fresh)
                    self.assertEqual(fresh.sql('pragma integrity_check').fetchone()[0],'ok')
                    self.assertEqual(instance(fresh,self.a)['active'],expected)
                    self.assertEqual(index(read_tree(self.live)),release(fresh,self.a)['D'])
                    self.assertFalse(list((self.home/'journal').glob('*.json')))
        publish(self.s,ps)
        self.assertIn(b'next=yes',(self.live/'SKILL.md').read_bytes())

    def test_C11_committed_but_cleanup_interrupted(self):
        ps=self.proposal_for()
        with patch('skillevo.release.restore_journal',side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                publish(self.s,ps)
        active=instance(self.s,self.a)['active']
        recover(self.s)
        self.assertEqual(active,instance(self.s,self.a)['active'])
        self.assertEqual(index(read_tree(self.live)),release(self.s,self.a)['D'])
        self.assertIn(b'next=yes',(self.live/'SKILL.md').read_bytes())

    def test_C12_hardlink_and_duplicate_approval(self):
        ps=self.proposal_for()
        link=self.root/'alias'
        os.link(self.live/'SKILL.md',link)
        with self.assertRaises(Block):
            publish(self.s,ps)
        self.assertEqual(link.read_bytes(),self.body)
        link.unlink()
        with lock(self.s,self.a),self.assertRaises(Block):
            publish(self.s,ps)
        publish(self.s,ps)
        with self.assertRaises(Block):
            publish(self.s,ps)
        self.assertEqual(self.s.sql('select count(*) from releases where i=?',self.a).fetchone()[0],2)
