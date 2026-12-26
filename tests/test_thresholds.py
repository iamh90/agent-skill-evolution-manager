"""独立门槛只控制候选和审查频率，不下调安全要求或默许共享。"""
from unittest.mock import patch
from test_release import Managed
from skillevo.cli import *
from skillevo.archive import epoch

class Thresholds(Managed):
    def setUp(self):
        super().setUp()
        self.s=self.db
        self.i=self.bind()

    def tune(self,**params):
        return policy(self.s,[self.i],apply=True,settings=params)

    def mark(self,task,kind='correction',text='size=small',**opts):
        if kind=='correction':
            opts.setdefault('stage','用户认可')
        return feedback(self.s,self.i,task,kind,text,**opts)

    def cli(self,*args):
        with patch.object(sys,'argv',['run.py','--home',str(self.home),'policy',*args]):
            return execute(parse())

    def test_C233_defaults_and_preview(self):
        args=[self.i,'--corrections','2','--successes','5','--review-days','120','--min-holdout','8']
        original=self.s.db.total_changes
        before=self.cli(*args)[0]
        self.assertEqual(before['old_thresholds'],DEFAULTS)
        self.assertEqual(thresholds(self.s,self.i),DEFAULTS)
        self.assertEqual(self.s.db.total_changes,original)
        done=self.cli(*args,'--apply')
        self.assertEqual(done[0],before)
        with contextlib.closing(Store(self.home,True)) as current:
            self.assertEqual(thresholds(current,self.i),dict(DEFAULTS,corrections=2,successes=5,review_days=120,min_holdout=8))
            self.assertEqual(review(current,self.i)['instances'][0]['thresholds'],before['thresholds'])

    def test_C234_two_independent_confirmations(self):
        self.tune(corrections=2)
        self.mark('a',origin='root')
        self.mark('b',origin='root')
        self.assertFalse(learn(self.s))
        self.mark('c',origin='second')
        learned=learn(self.s)
        self.assertEqual(learned[0]['kind'],'待审核纠正')
        self.assertEqual(selected(self.s,self.i,True),learned)

    def test_C235_success_count_does_not_grant_preference(self):
        self.tune(successes=2)
        self.mark('a','success')
        self.assertFalse(learn(self.s))
        self.mark('b','success')
        self.assertEqual(learn(self.s)[0]['kind'],'效果线索')
        self.assertFalse(selected(self.s,self.i,True))
        self.assertFalse(xp.lookup(self.s,self.i,'工作'))

    def test_C236_failure_and_recovery_counts(self):
        self.tune(failures=3,recoveries=2,successes=9)
        for n in (1,2):
            self.mark(n,'failure')
            self.mark(n,'recovered')
            learned=learn(self.s)
            if n==1:
                self.assertFalse(learned)
        self.assertEqual(learned[0]['priority'],1)
        self.mark(3,'failure')
        later=learn(self.s)[0]
        self.assertEqual(later['priority'],2)
        self.assertEqual(later['previous'],learned[0]['id'])

    def test_C237_shared_rule_uses_stricter_member(self):
        j=self.bind(self.live.with_name('b'))
        policy(self.s,[j],apply=True,settings={'corrections':6})
        # Independent named skill, with a stricter threshold than the 5-task default.
        other=self.live.with_name('other')
        other.mkdir()
        (other/'SKILL.md').write_bytes(self.body.replace(b'name: demo',b'name: other'))
        preview=adopt(self.s,other)
        k=adopt(self.s,other,apply=True,confirm=preview['digest'])['id']
        policy(self.s,[k],'review','off',True)
        for task in range(5):
            self.mark(task,targets=[self.i,j,k],scope='category')
        self.assertFalse(learn(self.s))
        feedback(self.s,k,4,'correction','size=small','category',[self.i,j,k],stage='用户认可')
        self.assertFalse(learn(self.s))
        feedback(self.s,k,5,'correction','size=small','category',[self.i,j,k],stage='用户认可')
        self.assertEqual(len(learn(self.s)),1)
        self.assertEqual(thresholds(self.s,self.i)['corrections'],3)
        self.assertFalse(selected(self.s,self.i,True))

    def test_C238_threshold_change_invalidates_approval(self):
        self.tune(corrections=1)
        self.mark('x')
        r=learn(self.s)[0]
        p=self.ready(self.i,[r])
        self.tune(corrections=2)
        with self.assertRaises(Block):
            publish(self.s,[p])
        self.assertFalse(selected(self.s,self.i,True))
        self.tune(corrections=1)
        with self.assertRaises(Block):
            publish(self.s,[p])
        self.assertEqual((self.live/'SKILL.md').read_bytes(),self.body)

    def test_C239_age_per_binding(self):
        j=self.bind(self.live.with_name('b'))
        self.tune(review_days=5)
        self.mark('a',targets=[self.i,j],scope='global',remember=True)
        r=learn(self.s)[0]
        with patch('skillevo.learning.time.time',return_value=r['created']+6*86400):
            self.assertFalse(monthly(self.s,instance_id=j))
            self.assertEqual(monthly(self.s,instance_id=self.i)[0]['id'],r['id'])
            self.assertEqual(monthly(self.s)[0]['id'],r['id'])

    def test_C240_minimum_cannot_be_lowered(self):
        for settings in ({'min_holdout':4},{'review_days':0},{'review_days':3651},{'successes':False},
                         {'failures':-1},{'unknown':2},{'recoveries':1.6},{'corrections':0}):
            with self.subTest(settings=settings),self.assertRaises(Block):
                self.tune(**settings)
        self.assertEqual(thresholds(self.s,self.i),DEFAULTS)

    def test_C241_configured_minimum_blocks_auto(self):
        policy(self.s,[self.i],'auto','auto',True,settings=dict(min_holdout=6))
        self.commit(self.body+b''.join(f'k{j}=yes\n'.encode() for j in range(5)))
        for j in range(5):
            case_add(self.s,self.i,dict(family=f'family{j}',split='holdout',kind='option',key=f'k{j}',expected='yes'))
        q=stage(self.s,self.i)
        self.assertIn('独立行为保留集不足 6 组',evaluate(self.s,q['proposal'])['reasons'])
        with self.assertRaises(Block):
            auto(self.s,q['proposal'])

    def test_C242_group_confirmation_covers_thresholds(self):
        j=self.bind(self.live.with_name('b'))
        p=change_group(self.s,'save','示例',[self.i,j])
        change_group(self.s,'save','示例',[self.i,j],True,p['digest'])
        q=self.cli('--group','示例','--successes','8')
        with self.assertRaises(Block):
            self.cli('--group','示例','--successes','9','--digest',q['digest'],'--apply')
        self.assertEqual(thresholds(self.s,j)['successes'],3)
        self.cli('--group','示例','--successes','8','--digest',q['digest'],'--apply')
        self.assertEqual(thresholds(self.s,j)['successes'],8)
        self.assertIn('学习与复核门槛',pack(readable(q)))

    def test_C243_thresholds_restored_without_granting_learning(self):
        self.tune(review_days=45,min_holdout=9)
        dest=self.root/'transfer.zip'
        copy=self.root/'copy'
        saved=export(self.s,dest)
        restore(copy,dest,True,saved['digest'],current=self.home)
        with contextlib.closing(Store(copy,True)) as db:
            self.assertEqual(thresholds(db,self.i),thresholds(self.s,self.i))
            self.assertEqual(instance(db,self.i)['learn'],'off')
        self.tune(min_holdout=8)
        with self.assertRaisesRegex(Block,'治理'):
            restore(self.root/'other',dest,current=self.home)

    def test_C244_repeated_tuning_no_change(self):
        self.tune(successes=7)
        original=self.s.db.total_changes
        signature=epoch(self.s)
        self.tune(successes=7)
        self.assertEqual(self.s.db.total_changes,original)
        self.assertEqual(epoch(self.s),signature)
        self.tune(successes=3)
        self.assertEqual(thresholds(self.s,self.i),DEFAULTS)
        self.assertFalse(self.s.sql("select * from jobs where id like 'thresholds:%'").fetchall())
