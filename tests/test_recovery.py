from test_release import Managed
from skillevo.restore import *
from skillevo.archive import export,restore
from skillevo.report import report
from skillevo.host import *
import unittest

class Recovery(Managed):
    def test_A25(self):
        s=self.db
        i=self.bind()
        feedback(s,i,'x','correction','默认中文',remember=True)
        rule=learn(s)[0]
        decision(s,rule['id'],'selected')
        q=stage(s,i,selected(s,i),False)
        approve(s,q['proposal'],q['digest'])
        publish(s,[q['proposal']])
        backup=self.root/'copy.zip'
        seal=export(s,backup)['digest']
        dest=self.root/'fresh'
        restore(dest,backup,True,seal,current=s.home)
        with contextlib.closing(Store(dest)) as other:
            self.assertEqual(release(s,i),release(other,i))
            rid=instance(other,i)['active']
            path=self.root/'new'/'skill'
            extract(other,i,rid,path,True,extract(other,i,rid,path)['digest'])
            rebind(other,i,path,True,rebind(other,i,path)['digest'])
            self.assertEqual(instance(other,i)['updating'],'off')
            self.assertEqual(index(read_tree(path)),release(s,i)['D'])
    def test_A21(self):
        body=b'\xef\xbb\xbf'+self.body.replace(b'\n',b'\r\n')
        (self.live/'SKILL.md').write_bytes(body)
        i=self.bind()
        file=self.live/'SKILL.md'
        file.write_bytes(body+b'external\r\n')
        seal=reconcile(self.db,i,'import')['digest']
        reconcile(self.db,i,'import',True,seal)
        self.assertEqual(file.read_bytes(),body+b'external\r\n')
        file.chmod(stat.S_IREAD)
        try:
            with self.assertRaises(Block):
                check_live(self.db,instance(self.db,i))
        finally:
            file.chmod(0o666)
        for path in ['../skill','/etc','a:ads','aux.txt','a\\b','x/./c']:
            with self.assertRaises(Block):
                check_path(path)
    def test_group_failure(self):
        a=self.bind()
        b=self.bind(self.live.with_name('b'))
        self.commit(self.body+b'test\n')
        p=[self.ready(i) for i in (a,b)]
        def fault(step):
            if step=='commit':
                raise sqlite3.OperationalError()
        with self.assertRaises(sqlite3.Error):
            publish(self.db,p,inject=fault)
        for name in ['a','b']:
            self.assertEqual((self.live.with_name(name)/'SKILL.md').read_bytes(),self.body)
    def test_A22_report(self):
        s=self.db
        i=self.bind()
        info=instance(s,i)['info']
        info['name']='<script>alert(0)</script>'
        with s.db:
            s.sql('update instances set info=? where id=?',pack(info),i)
        page=Path(report(s)['path']).read_text(encoding='utf8')
        self.assertNotIn('alert(0)',page)
        self.assertNotIn(str(self.root),page)
    def test_A10_rebuild(self):
        i=self.bind()
        q=stage(self.db,i,[dict(id='r',text='中文',targets=[i])],False)
        approve(self.db,q['proposal'],q['digest'])
        publish(self.db,[q['proposal']])
        file=self.live/'SKILL.md'
        content=file.read_bytes()
        file.write_bytes(content+b'edit')
        with self.assertRaises(Block):
            reconcile(self.db,i,'import',True,reconcile(self.db,i,'import')['digest'])
        file.write_bytes(self.body)
        res=reconcile(self.db,i,'rebuild',True,reconcile(self.db,i,'rebuild')['digest'])
        publish(self.db,rollback={i:res['restore_by_rollback']})
        self.assertEqual(file.read_bytes(),content)
