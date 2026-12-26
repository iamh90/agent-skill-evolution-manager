from test_release import Managed
from skillevo.evaluate import *

class Evaluation(Managed):
    def test_A16_A17(self):
        s=self.db
        i=self.bind()
        (self.repo/'script.py').write_text("raise SystemExit()")
        self.commit(self.body.replace(b'keep',b'changed'))
        case_add(s,i,dict(family='notes',kind='contains',split='holdout',key='keep',expected=True))
        q=stage(s,i)
        self.assertTrue(q['risks'])
        self.assertFalse(evaluate(s,q['proposal'])['passed'])
        with self.assertRaises(Block):
            auto(s,q['proposal'])
        with self.assertRaises(Block):
            approve(s,q['proposal'],q['digest'])
        with self.assertRaises(Block):
            LocalProvider(s,'x','tiny').suggest('规则')
        with self.assertRaises(Block):
            blind('a','b',lambda x,y:0)
        self.assertTrue(blind('a','b',lambda x,y:int(y=='b')))
    def test_auto(self):
        s=self.db
        i=self.bind()
        policy(s,[i],'auto','auto',True)
        self.commit(self.body+b''.join(f'item{n}=yes\n'.encode() for n in range(5)))
        for n in range(5):
            case_add(s,i,dict(family=str(n),kind='option',split='holdout',key='item'+str(n),expected='yes'))
        q=stage(s,i)
        auto(s,q['proposal'])
        self.assertIn(b'item4=yes',(self.live/'SKILL.md').read_bytes())
        self.assertGreaterEqual(s.sql('select count(*) from runs').fetchone()[0],2)
    def test_scale(self):
        for n,expected in [(10100,11000),(10000,10800)]:
            self.assertEqual(run_case('ratio=1.08\nround=up\nstep=100',dict(kind='scale',key='ratio',input=n)),expected)
