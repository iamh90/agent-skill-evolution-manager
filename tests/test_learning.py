from test_release import Managed
from skillevo.learning import *

class Learning(Managed):
    def test_A01_A02(self):
        root=self.live.parent
        for n in range(98):
            folder=root/('plugins' if n==1 else str(n))
            folder.mkdir()
            (folder/'SKILL.md').write_bytes(self.body if n else b'bad')
        result=list(scan([root,self.live]))
        self.assertEqual(len(result),100)
        self.assertEqual(sum(x['status']=='discovered' for x in result),98)
        a=self.bind()
        b=self.bind(self.live.with_name('b'))
        self.assertNotEqual(a,b)
        with self.assertRaises(Block):
            self.bind()
    def test_A11_A12_A13(self):
        s=self.db
        a=self.bind()
        b=self.bind(self.live.with_name('b'))
        feedback(s,None,'one','unknown','无法定位')
        feedback(s,b,'one','temporary','仅本次')
        self.assertEqual(learn(s),[])
        feedback(s,a,'one','recovered','改用标准输出')
        feedback(s,a,'one','failure','改用标准输出')
        self.assertEqual(feedback(s,a,'one','failure','改用标准输出')['status'],'duplicate')
        self.assertEqual(learn(s)[0]['targets'],[a])
        for n in [1,1,2]:
            feedback(s,b,str(n),'success','tone=polite')
        self.assertFalse(learn(s))
        feedback(s,b,'3','success','tone=polite')
        rid=learn(s)[0]['id']
        decision(s,rid,'rejected','不适用')
        self.assertFalse(learn(s))
        feedback(s,b,'4','success','tone=polite')
        self.assertEqual(learn(s)[0]['revision'],2)
    def test_A14_A15(self):
        s=self.db
        a=self.bind(project='A')
        b=self.bind(self.live.with_name('b'),'B')
        with self.assertRaises(Block):
            feedback(s,a,'x','correction','项目报价','project',[a,b])
        feedback(s,a,'p','correction','报价先加价','project',remember=True)
        feedback(s,a,'g','correction','默认中文','global',[a,b],remember=True)
        for r in learn(s):
            decision(s,r['id'],'selected')
        self.assertEqual(len(selected(s,a)),2)
        self.assertEqual(len(selected(s,b)),1)
        self.assertEqual(set(decision(s,selected(s,b)[0]['id'],'revoked')),{a,b})
        self.assertFalse(selected(s,b))
        self.assertEqual(len(selected(s,a)),1)
    def test_A22(self):
        i=self.bind()
        for text in ['sk-'+'x'*24,'客户 韩先生','<script>alert(1)</script>']:
            with self.assertRaises(Block):
                feedback(self.db,i,'x','correction',text)
        self.assertFalse(self.db.sql('select * from events').fetchall())
