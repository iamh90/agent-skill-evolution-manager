from unittest.mock import patch
from test_release import Managed
from skillevo.archive import *
from skillevo.restore import extract,rebind
from skillevo.cli import preview
from skillevo.host import hooks,schedule
from skillevo.learning import policy,feedback,learn,decision

class ArchiveBoundaries(Managed):
    def setUp(self):
        super().setUp()
        self.file=self.root/'data.zip'
        self.fresh=self.root/'clean'
        self.i=self.bind()

    def test_C13_no_cross_library_restore(self):
        proof=export(self.db,self.file)
        with contextlib.closing(Store(self.root/'another')) as other:
            x=self.live.with_name('b')
            adopt(other,x,apply=True,confirm=adopt(other,x)['digest'])
            with self.assertRaises(Block):
                restore(self.fresh,self.file,True,proof['digest'],current=other.home)
        self.assertFalse(self.fresh.exists())

    def test_C14_sandbox_export_cannot_promote(self):
        (self.home/'sandbox').touch()
        proof=export(self.db,self.file)
        restore(self.fresh,self.file,True,proof['digest'],current=self.home)
        with contextlib.closing(Store(self.fresh)) as other:
            self.assertTrue((other.home/'sandbox').exists())
            with self.assertRaises(Block):
                rebind(other,self.i,self.live.with_name('b'))
            with self.assertRaises(Block):
                extract(other,self.i,instance(other,self.i)['active'],self.root/'outside')
            target=self.root/'codex'
            with self.assertRaises(Block):
                hooks(other.home,target,'install',True,hooks(other.home,target)['digest'])
            self.assertFalse((target/'hooks.json').exists())

    def test_C15_no_partial_archive_on_error(self):
        with patch.object(zipfile.ZipFile,'writestr',side_effect=OSError(28,'模拟写入异常')):
            with self.assertRaises(OSError):
                export(self.db,self.file)
        self.assertFalse(self.file.exists())
        self.assertTrue(export(self.db,self.file)['digest'])

    def test_C16_incomplete_store_rejected_before_export(self):
        digest=release(self.db,self.i)['D']['SKILL.md'][0]
        (self.home/'objects'/digest).unlink()
        with self.assertRaises(Block):
            export(self.db,self.file)
        self.assertFalse(self.file.exists())

    def test_C17_damaged_backup_never_activates(self):
        res=export(self.db,self.file)
        bad=self.root/'bad.zip'
        with zipfile.ZipFile(self.file) as src, zipfile.ZipFile(bad,'x') as dst:
            for name in src.namelist():
                dst.writestr(name,b'corrupt' if name.startswith('objects/') else src.read(name))
        with self.assertRaises(Block):
            restore(self.fresh,bad,True,res['digest'],current=self.home)
        self.assertFalse(self.fresh.exists())

    def test_C18_ignore_unreferenced_objects(self):
        data=b'unrelated orphan'
        (self.home/'objects'/sha(data)).write_bytes(data)
        export(self.db,self.file)
        with zipfile.ZipFile(self.file) as z:
            self.assertNotIn('objects/'+sha(data),z.namelist())
        self.assertTrue((self.home/'objects'/sha(data)).exists())

    def test_C19_approval_stale_after_mode_switch(self):
        self.commit(self.body+b'change\n')
        p=self.ready(self.i)
        policy(self.db,[self.i],'off','off',True)
        policy(self.db,[self.i],'review','review',True)
        with self.assertRaises(Block):
            publish(self.db,[p])
        new=stage(self.db,self.i)
        self.assertNotEqual(new['proposal'],p)
        self.assertEqual(new['status'],'awaiting_review')

    def test_C20_preserve_detached_state_across_recovery(self):
        s=self.db
        with s.db:
            s.sql('insert into jobs values(?,?,?)','detach:'+self.i,time.time(),'{}')
        q=export(s,self.file)
        restore(self.fresh,self.file,True,q['digest'],current=self.home)
        with contextlib.closing(Store(self.fresh)) as other:
            p=self.root/'dest'
            rid=instance(other,self.i)['active']
            extract(other,self.i,rid,p,True,extract(other,self.i,rid,p)['digest'])
            rebind(other,self.i,p,True,rebind(other,self.i,p)['digest'])
            self.assertEqual(instance(other,self.i)['learn'],'off')
            self.assertEqual(instance(other,self.i)['updating'],'off')

    def test_C21_never_export_into_managed_skill(self):
        with self.assertRaises(Block):
            export(self.db,self.live/'data.zip')
        self.assertFalse((self.live/'data.zip').exists())

    def test_C22_backup_bytes_and_original_untouched(self):
        data=self.live/'SKILL.md'
        q=export(self.db,self.file)
        original=sha(self.file.read_bytes())
        with self.assertRaises((FileExistsError,Block)):
            export(self.db,self.file)
        self.assertEqual(original,sha(self.file.read_bytes()))
        self.assertEqual(restore(self.fresh,self.file)['digest'],q['digest'])
        self.assertFalse(self.fresh.exists())
        self.assertEqual(data.read_bytes(),self.body)

    def test_C23_governance_checked_before_unpacking(self):
        s=self.db
        feedback(s,self.i,'new','correction','保持隔离',remember=True)
        rule=learn(s)[0]
        decision(s,rule['id'],'selected')
        q=export(s,self.file)
        decision(s,rule['id'],'revoked')
        with patch('skillevo.archive.atomic',side_effect=AssertionError('不应写磁盘')):
            with self.assertRaises(Block):
                restore(self.fresh,self.file,True,q['digest'],current=self.home)
        self.assertFalse(self.fresh.exists())

    def test_C24_preview_does_not_copy_sqlite_file(self):
        def callback(shadow):
            self.assertFalse((shadow.home/'state.sqlite3').exists())
            self.assertEqual(release(shadow,self.i),release(self.db,self.i))
            return True
        self.assertTrue(preview(self.db,callback)['items'])
