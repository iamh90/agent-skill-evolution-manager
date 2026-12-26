"""可读清单、撤回后的有效内容恢复、原项目及来源搬迁。"""
from unittest.mock import patch
from test_release import Managed
from skillevo.host import *
from skillevo.archive import export,restore,zipfile,VIEWS
from skillevo.restore import extract,rebind,bind_source
from skillevo.report import overview

class Portable(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.zip=self.root/'saved.zip'
        self.copy=self.root/'another-home'
        self.dest=self.root/'recovered'
        self.project=self.root/'skills'
        self.new_project=self.root/'moved'
        self.item=dict(kind='经验',stage='验证有效',causes=['缺失'],scene='选择',line=1,source='材料')

    def prepare(self):
        i=self.bind()
        for value in ['保留说明','排除这项']:
            feedback(self.s,i,value,'correction',value,remember=True)
        rules=learn(self.s)
        for r in rules:
            decision(self.s,r['id'],'selected')
        publish(self.s,[self.ready(i,rules)])
        case_add(self.s,i,dict(family='约束',kind='contains',key='保留说明',expected=True,split='train'))
        decision(self.s,rules[1]['id'],'revoked')
        self.i,self.rules=i,rules
        self.active=instance(self.s,i)['active']

    def archive(self):
        proof=export(self.s,self.zip)
        restore(self.copy,self.zip,True,proof['digest'],current=self.home)
        return proof

    def test_C162_views_roundtrip(self):
        self.prepare()
        self.archive()
        with zipfile.ZipFile(self.zip) as f:
            rules=json.loads(f.read(VIEWS[0]))
            self.assertEqual([r['text'] for r in rules],['保留说明'])
            cases=json.loads(f.read(VIEWS[1]))
            self.assertEqual(cases[0]['case']['key'],'保留说明')
            self.assertFalse(cases[0]['retired'])
        self.assertFalse((self.copy/'rules').exists())
        with contextlib.closing(Store(self.copy)) as restored:
            self.assertEqual(restored.one("select count(*) n from rules")['n'],2)
            self.assertEqual(release(restored,self.i),release(self.s,self.i))

    def repack(self,legacy):
        other=self.root/'changed.zip'
        with zipfile.ZipFile(self.zip) as old,zipfile.ZipFile(other,'x') as new:
            meta=json.loads(old.read('manifest.json'))
            for name in list(meta):
                if legacy and name in VIEWS:
                    del meta[name]
                    continue
                data=old.read(name)
                if not legacy and name==VIEWS[0]:
                    data=b'[]'
                    meta[name]=sha(data)
                new.writestr(name,data)
            new.writestr('manifest.json',pack(meta))
        return other,sha(meta)

    def test_C163_legacy_without_derived_views(self):
        self.prepare()
        export(self.s,self.zip)
        path,digest=self.repack(True)
        restore(self.copy,path,True,digest,current=self.home)
        with contextlib.closing(Store(self.copy)) as restored:
            self.assertEqual(release(restored,self.i),release(self.s,self.i))

    def test_C164_stale_view_rejected_before_disk(self):
        self.prepare()
        export(self.s,self.zip)
        path,digest=self.repack(False)
        with patch('skillevo.archive.atomic',side_effect=AssertionError('不可落盘')),self.assertRaises(Block):
            restore(self.copy,path,True,digest,current=self.home)
        self.assertFalse(self.copy.exists())

    def test_C165_effective_restore(self):
        self.prepare()
        self.archive()
        with contextlib.closing(Store(self.copy)) as r:
            args=r,self.i,self.active,self.dest
            with self.assertRaises(Block):
                extract(*args)
            current_count=len(list((self.copy/'objects').iterdir()))
            q=extract(*args,filtered=True)
            self.assertEqual(q['excluded'],[self.rules[1]['id']])
            self.assertEqual(current_count,len(list((self.copy/'objects').iterdir())))
            extract(*args,True,q['digest'],filtered=True)
            raw=(self.dest/'SKILL.md').read_text(encoding='utf8')
            self.assertIn('保留说明',raw)
            self.assertNotIn('排除这项',raw)
            with self.assertRaises(Block):
                rebind(r,self.i,self.dest)
            q=rebind(r,self.i,self.dest,filtered=True)
            done=rebind(r,self.i,self.dest,True,q['digest'],filtered=True)
            self.assertNotEqual(done['release'],self.active)
            self.assertEqual(release_history(r,self.i)[0]['parent'],self.active)
            self.assertEqual(release_history(r,self.i)[0]['action'],'filtered_restore')
            self.assertEqual(overview(r,self.i)['status'],'已恢复')
            self.assertFalse((self.copy/'restored').exists())
            self.assertEqual(index(read_tree(self.dest)),release(r,self.i)['D'])
            self.assertEqual(instance(r,self.i)['updating'],'off')
        self.assertIn('排除这项',(self.live/'SKILL.md').read_text(encoding='utf8'))

    def test_C166_late_revocation_during_extract(self):
        self.prepare()
        args=self.s,self.i,self.active,self.dest
        q=extract(*args,filtered=True)
        def late(tree,dest):
            materialize(tree,dest)
            decision(self.s,self.rules[0]['id'],'revoked')
        with patch('skillevo.restore.materialize',side_effect=late),self.assertRaises(Block):
            extract(*args,True,q['digest'],filtered=True)
        self.assertFalse(self.dest.exists())

    def test_C167_wrong_destination_digest(self):
        self.prepare()
        q=extract(self.s,self.i,self.active,self.dest,filtered=True)
        with self.assertRaises(Block):
            extract(self.s,self.i,self.active,self.root/'other-target',True,q['digest'],filtered=True)
        self.assertFalse((self.root/'other-target').exists())

    def project_move(self):
        i=self.bind(project=str(self.project))
        guide=self.project/'guide.md'
        guide.write_text('独立经验',encoding='utf8')
        xp.record(self.s,i,dict(self.item,path=str(guide)))
        self.project.rename(self.new_project)
        return i,self.new_project/'a'

    def test_C168_move_project_explicitly(self):
        i,dest=self.project_move()
        with self.assertRaises(Block):
            rebind(self.s,i,dest)
        q=rebind(self.s,i,dest,project=self.new_project)
        self.assertEqual(len(q['references']),1)
        self.assertEqual(instance(self.s,i)['path'],str(self.live))
        rebind(self.s,i,dest,True,q['digest'],project=self.new_project)
        info=instance(self.s,i)
        self.assertEqual(info['info']['project'],str(self.new_project))
        value=xp.lookup(self.s,i,'选择')[0]
        self.assertEqual(value['value'],'独立经验')
        self.assertEqual(value['path'],str(self.new_project/'guide.md'))
        self.assertEqual((info['learn'],info['updating']),('observe','off'))

    def test_C169_copy_not_project_move(self):
        i=self.bind(project=str(self.project))
        shutil.copytree(self.project,self.new_project)
        with self.assertRaises(Block):
            rebind(self.s,i,self.new_project/'a',project=self.new_project)

    def test_C170_wrong_relative_path(self):
        i,dest=self.project_move()
        with self.assertRaises(Block):
            rebind(self.s,i,dest.with_name('b'),project=self.new_project)

    def test_C171_changed_reference_stays_stale(self):
        i,dest=self.project_move()
        (self.new_project/'guide.md').write_text('改动后',encoding='utf8')
        q=rebind(self.s,i,dest,project=self.new_project)
        rebind(self.s,i,dest,True,q['digest'],project=self.new_project)
        entry=xp.lookup(self.s,i,'选择')[0]
        self.assertNotIn('value',entry)
        self.assertIn('停用',entry['state'])

    def test_C172_verified_source_move(self):
        i=self.bind()
        older=instance(self.s,i)
        existing=release(self.s,i)
        other=self.root/'moved-repo'
        self.repo.rename(other)
        args=self.s,i,str(other),self.first
        with self.assertRaises(Block):
            bind_source(*args)
        q=bind_source(*args,relocate=True)
        bind_source(*args,relocate=True,apply=True,seal=q['digest'])
        updated=instance(self.s,i)
        self.assertEqual(existing,release(self.s,i))
        self.assertEqual(updated['updating'],'off')
        self.assertEqual(updated['info']['skill_id'],older['info']['skill_id'])
        self.assertNotEqual(updated['info']['source_id'],older['info']['source_id'])
        self.assertEqual(batch(self.s,[i],check=True)[0]['status'],'disabled')

    def test_C173_wrong_baseline(self):
        i=self.bind()
        new=self.commit(self.body+b'new\n')
        other=self.root/'copied-repo'
        shutil.copytree(self.repo,other)
        with self.assertRaises(Block):
            bind_source(self.s,i,str(other),new,relocate=True)
        self.assertEqual(release(self.s,i)['commit'],self.first)

    def test_C174_move_invalidates_old_authority(self):
        i=self.bind()
        proof=export(self.s,self.zip)
        dest=self.root/'other-repo'
        self.repo.rename(dest)
        args=self.s,i,str(dest),self.first
        q=bind_source(*args,relocate=True)
        bind_source(*args,relocate=True,apply=True,seal=q['digest'])
        with self.assertRaises(Block):
            restore(self.copy,self.zip,True,proof['digest'],current=self.home)
        self.assertFalse(self.copy.exists())
