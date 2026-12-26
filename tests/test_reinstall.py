"""重装、外部更新与发布依据。原文件始终由发布器以外的测试步骤主动改动。"""
from test_release import Managed
from skillevo.cli import *
from skillevo.archive import epoch

class Reinstall(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.f=self.live/'SKILL.md'
        self.extra=self.live/'personal.txt'
        self.local=self.body.replace(b'tone=draft',b'tone=polite')
        self.f.write_bytes(self.local)
        self.extra.write_bytes('个人备注'.encode())
        self.i=self.bind()
        feedback(self.s,self.i,'x','correction','style=short',remember=True)
        self.rule=learn(self.s)[0]
        decision(self.s,self.rule['id'],'selected')
        publish(self.s,[self.ready(self.i,[self.rule])])
        self.rid=instance(self.s,self.i)['active']
        self.original=index(read_tree(self.live))

    def reinstall(self,raw=None):
        self.f.write_bytes(raw or self.body)
        self.extra.unlink()

    def reconcile(self,mode):
        q=reconcile(self.s,self.i,mode)
        return reconcile(self.s,self.i,mode,True,q['digest'])

    def test_C77_same_source_rebuild_proposal(self):
        self.reinstall()
        result=self.reconcile('rebuild')
        self.assertEqual(self.f.read_bytes(),self.body)
        self.assertEqual(result['restore_by_rollback'],self.rid)
        self.assertEqual(result['candidate']['status'],'awaiting_review')
        r=worker(self.s)[0]
        self.assertEqual(r['proposal'],result['candidate']['proposal'])
        self.assertTrue(r['risks'])
        self.assertEqual(self.f.read_bytes(),self.body)
        approve(self.s,r['proposal'],r['digest'])
        publish(self.s,[r['proposal']])
        self.assertEqual(index(read_tree(self.live)),self.original)
        self.assertEqual(stage(self.s,self.i)['status'],'no_change')

    def test_C78_external_new_upstream_merge(self):
        raw=self.body.replace(b'term=old',b'term=new')
        head=self.commit(raw)
        self.reinstall(raw)
        with self.assertRaises(Block):
            self.reconcile('rebuild')
        result=self.reconcile('upstream')
        self.assertEqual(self.f.read_bytes(),raw)
        q=result['candidate']
        self.assertTrue(q['risks'])
        approve(self.s,q['proposal'],q['digest'])
        publish(self.s,[q['proposal']])
        self.assertEqual(release(self.s,self.i)['commit'],head)
        self.assertEqual(self.f.read_bytes().count(b'style=short'),1)
        self.assertIn(b'tone=polite',self.f.read_bytes())
        self.assertIn(b'term=new',self.f.read_bytes())
        self.assertEqual(self.extra.read_bytes(),'个人备注'.encode())
        self.assertEqual(stage(self.s,self.i)['status'],'no_change')

    def test_C79_do_not_claim_unknown_copy(self):
        self.commit(self.body+b'updated\n')
        self.reinstall(self.body+b'unrelated\n')
        for mode in ('upstream','rebuild','import'):
            with self.assertRaises(Block):
                self.reconcile(mode)
        self.assertEqual(instance(self.s,self.i)['active'],self.rid)
        self.assertEqual(self.f.read_bytes(),self.body+b'unrelated\n')

    def test_C80_new_author_conflict(self):
        raw=self.body.replace(b'tone=draft',b'tone=abrupt')
        self.commit(raw)
        self.reinstall(raw)
        with self.assertRaisesRegex(Block,'冲突'):
            self.reconcile('upstream')
        self.assertEqual(instance(self.s,self.i)['active'],self.rid)
        self.assertEqual(index(load(self.s,release(self.s,self.i)['D'])),self.original)
        self.assertEqual(self.f.read_bytes(),raw)

    def test_C81_revoke_after_reinstall(self):
        self.reinstall()
        result=self.reconcile('rebuild')
        q=result['candidate']
        decision(self.s,self.rule['id'],'revoked')
        with self.assertRaises(Block):
            approve(self.s,q['proposal'],q['digest'])
        q=batch(self.s,[self.i])[0]
        approve(self.s,q['proposal'],q['digest'])
        publish(self.s,[q['proposal']])
        self.assertEqual(self.f.read_bytes(),self.local)
        self.assertTrue(self.extra.exists())
        self.assertFalse(release(self.s,self.i)['R'])

    def test_C82_inspect_changed_files(self):
        self.f.write_bytes(self.f.read_bytes().replace(b'term=old',b'term=manual'))
        result=reconcile(self.s,self.i)
        self.assertIn('+term=manual',result['changes']['SKILL.md'])
        self.assertIn('sha256',result['files']['SKILL.md']['before'])
        self.reconcile('import')
        self.assertTrue(self.f.read_bytes().startswith(self.local.replace(b'term=old',b'term=manual')))
        self.assertEqual(self.f.read_bytes().count(b'style=short'),1)

    def test_C83_redact_sensitive_inspection(self):
        secret='sk-'+'z'*30
        self.f.write_bytes(self.f.read_bytes()+secret.encode())
        result=reconcile(self.s,self.i)
        self.assertNotIn(secret,pack(result))
        self.assertTrue(result['redacted'])
        self.assertFalse(result.get('changes'))
        with self.assertRaises(Block):
            self.reconcile('import')
        self.assertNotIn(secret,''.join(self.s.db.iterdump()))

    def test_C84_mismatched_identity_manual(self):
        self.f.write_bytes(self.f.read_bytes().replace(b'name: demo',b'name: stranger'))
        with self.assertRaises(Block):
            self.reconcile('import')
        self.assertEqual(instance(self.s,self.i)['active'],self.rid)

    def test_C85_reinstall_preview_stale(self):
        self.reinstall()
        q=reconcile(self.s,self.i,'rebuild')
        decision(self.s,self.rule['id'],'revoked')
        with self.assertRaises(Block):
            reconcile(self.s,self.i,'rebuild',True,q['digest'])
        self.assertEqual(self.f.read_bytes(),self.body)

    def test_C86_corrupt_approval_report(self):
        self.commit(self.body+b'addition\n')
        p=self.ready(self.i)
        with self.s.db:
            self.s.sql('delete from runs where i=?',self.i)
        with self.assertRaises(Block):
            publish(self.s,[p])
        self.assertEqual(index(read_tree(self.live)),self.original)

    def test_C87_new_baseline_is_pinned(self):
        raw=self.body+b'author=second\n'
        self.commit(raw)
        self.reinstall(raw)
        q=reconcile(self.s,self.i,'upstream')
        self.commit(self.body+b'author=third\n')
        with self.assertRaises(Block):
            reconcile(self.s,self.i,'upstream',True,q['digest'])
        self.assertEqual(instance(self.s,self.i)['active'],self.rid)

    def test_C88_restored_rebuild_queue(self):
        self.reinstall()
        result=self.reconcile('rebuild')
        with contextlib.closing(Store(self.home)) as db:
            q=stage(db,self.i,[])
            self.assertEqual(result['candidate']['proposal'],q['proposal'])
            self.assertTrue(proposal(db,q['proposal'])['new']['R'])
            publish(db,rollback={self.i:result['restore_by_rollback']})
            self.assertEqual(index(read_tree(self.live)),self.original)
            self.assertFalse(db.sql('select 1 from jobs where id=?','rebuild:'+self.i).fetchone())

    def test_C89_no_accidental_downgrade(self):
        self.reinstall()
        self.reconcile('rebuild')
        newer=self.body+b'later=author\n'
        self.commit(newer)
        q=batch(self.s,[self.i],worker=True)[0]
        details=proposal(self.s,q['proposal'])
        self.assertEqual(details['new']['commit'],self.first)
        self.assertEqual(details['new']['D'],self.original)
        self.assertTrue(q['risks'])

    def test_C90_update_off_is_respected(self):
        policy(self.s,[self.i],'review','off',True)
        raw=self.body+b'update\n'
        self.commit(raw)
        self.reinstall(raw)
        with self.assertRaisesRegex(Block,'升级关闭'):
            reconcile(self.s,self.i,'upstream')
        self.assertEqual(self.f.read_bytes(),raw)
