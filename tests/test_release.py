from support import *
from skillevo.release import *

class Managed(Lab):
    def bind(self,path=None,project=''):
        args=(self.db,path or self.live,str(self.repo),self.first,project)
        preview=adopt(*args)
        result=adopt(*args,apply=True,confirm=preview['digest'])
        self.db.sql("update instances set learn='review',updating='review' where id=?",result['id'])
        self.db.db.commit()
        return result['id']
    def ready(self,i,rules=None):
        q=stage(self.db,i,rules)
        approve(self.db,q['proposal'],q['digest'])
        return q['proposal']

class Releases(Managed):
    def test_A03(self):
        q=adopt(self.db,self.live)
        i=adopt(self.db,self.live,apply=True,confirm=q['digest'])['id']
        with self.assertRaises(Block):
            stage(self.db,i)
    def test_A04_A05_A07_A08_A20(self):
        (self.live/'SKILL.md').write_bytes(self.body.replace(b'draft',b'polite'))
        (self.live/'memo').write_bytes(b'\0x')
        i=self.bind()
        rules=[dict(id='r',targets=[i],text='round=up')]
        old=release(self.db,i)
        rid=instance(self.db,i)['active']
        for n,line in enumerate((b'round=up\n',b'')):
            self.commit(self.body.replace(b'old',str(n).encode())+b'\n## Policy\n'+line)
            publish(self.db,[self.ready(i,rules)])
            body=(self.live/'SKILL.md').read_bytes()
            self.assertEqual(body.count(b'round=up'),1)
            self.assertIn(b'polite',body)
            self.assertEqual(stage(self.db,i)['status'],'no_change')
        self.commit(self.body+b'\n## Policy\nround=down\n')
        with self.assertRaisesRegex(Block,'语义'):
            stage(self.db,i)
        publish(self.db,rollback={i:rid})
        self.assertEqual(release(self.db,i),old)
        self.assertEqual(index(read_tree(self.live)),old['D'])
    def test_A06(self):
        with self.assertRaises(Block):
            combine(*({'f':(b'\0'+bytes([x]),420)} for x in range(3)))
        self.assertEqual(merge('a','b','c'),('conflict',None))
    def test_A09_A10_A18(self):
        i=self.bind()
        self.commit(self.body+b'more\n')
        p=self.ready(i)
        (self.live/'SKILL.md').write_bytes(b'changed')
        with self.assertRaises(Block):
            publish(self.db,[p])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),b'changed')
    def test_A19(self):
        i=self.bind()
        self.commit(self.body+b'more\n')
        p=self.ready(i)
        for at,error in [('prepared',OSError(28,'disk full')),('renamed',PermissionError()),('switched',SystemExit()),('commit',sqlite3.OperationalError())]:
            def fault(step):
                if step==at:
                    raise error
            with self.assertRaises(type(error)):
                publish(self.db,[p],inject=fault)
            recover(self.db)
            self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)
