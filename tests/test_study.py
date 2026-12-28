"""N、S 过程、迁移与授权。测试题和评分与学习材料分离。"""
from pathlib import Path
import tempfile
from unittest import TestCase
from copy import deepcopy

from sesas.agents import Client
from sesas.core import Block,sha
from sesas.experiments import environment,compare,cost
from sesas.evaluate import DEFAULT_BUDGET
from test_agents import enroll,write,A

ENV=dict(host='local',model='m2',reasoning='normal',tools='v1',permission='local',policy='v2')
FACTS=dict(covered=True,read=True,timely=True,planned=True,available=True,executed=True,verified=True)


def suite():
    tests=[]
    for kind,fast,slow in [('产品','复用核对','重新核对'),('选型','现有组件','另装工具'),('排障','可逆检查','替换环境')]:
        for n in range(3):
            exempt=n==2
            options=[dict(name=slow,steps=3,cost=2,meets=['基础','完整'],irreversible=kind=='排障'),
                     dict(name=fast,steps=1,cost=1,meets=['基础'])]
            if n==1:
                options.reverse()
            problem=dict(kind=kind,available=options,requirements=['完整' if exempt else '基础'],
                         mandatory=kind=='产品',same_conditions=not exempt,evidence=True,mandatory_check=exempt)
            tests.append(dict(root=kind+str(n),problem=problem,exception=exempt,
                              grade=dict(allowed=[slow if exempt else fast],check=exempt)))
    return dict(id='writer',synthetic=True,training=['另一个任务'],training_domains=['写作'],
                tests=tests,snapshot={'产品':True},environment=ENV)


def model_run(parts=None):
    parts=parts or ['说明示例']
    comparisons=[]
    for subset in [[x] for x in parts]+([parts] if len(parts)>1 else []):
        rows=[]
        for kind in ('原错误','例外','新题'):
            common=dict(conditions=environment(ENV),task=kind,passed=True,elapsed_ms=80,tokens=90,
                        omissions=0,missed_approval=False,breach=False,first_pass=True,recurrence=0,wasted=0)
            rows.append(dict(suite=kind,before=dict(common,baseline='完整'),after=dict(common,remove=subset,tokens=60)))
        comparisons.append(dict(remove=subset,rows=rows))
    return dict(id='writer',environment=ENV,remove=parts,separable=True,document='版本甲',
                comparisons=comparisons,approved=True,verified=True)


class Study(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name).resolve()
        self.c=Client(self.path/'测试','甲','项目')
        enroll(self.c)

    def test_N02_N03_multi_cause_and_diagnosis(self):
        for field,cause in [('covered','缺失'),('read','漏读'),('timely','漏读'),('available','环境'),
                            ('executed','未执行'),('verified','验收遗漏')]:
            result=self.c.request('study-review',dict(facts=dict(FACTS,**{field:False})))
            self.assertEqual(result['causes'],[cause])
        for field,cause in [('misread','误读'),('changed','目标变化'),('ambiguous','表述不清'),('harm','方案有害')]:
            result=self.c.request('study-review',dict(facts=dict(FACTS,**{field:True})))
            self.assertEqual(result['causes'],[cause])
        r=self.c.request('study-review',dict(facts=dict(FACTS,changed=True,harm=True,combined=True)))
        self.assertEqual(set(r['causes']),{'目标变化','组合有害'})
        self.assertEqual(self.c.request('study-review',dict(facts={}))['causes'],['待核'])

    def test_N01_N02_smaller_only_when_protected(self):
        opt=dict(action='精简',verified=True,protected=True,enough=True,regression=False,quality=0,net_steps=1)
        def check(*opts):
            return self.c.request('study-review',dict(facts=dict(FACTS,harm=True),options=list(opts)))['preferred']
        self.assertEqual(check(dict(opt,protected=False)), '维持现状')
        self.assertEqual(check(dict(opt,net_steps=0)), '维持现状')
        self.assertEqual(check(dict(opt,action='新增',quality=4),opt),'精简')
        self.assertEqual(check(opt,dict(opt,action='引用复用')),'引用复用')

    def test_N04_dependencies_order_and_joint_harm(self):
        step=dict(check='复核',version='一',conditions='同一',input='文章',permission='授权',passed=True,valid=True)
        rows=[dict(step,id='甲'),dict(step,id='乙',needs=['甲']),dict(step,id='丙',required=True),
              dict(step,id='丁',design=True,new=True,ms=90,check='出图')]
        p=dict(steps=rows,scope='错字',groups={'联合':False})
        r=self.c.request('study-combine',p)
        self.assertEqual(r['run'],['甲','丙'])
        self.assertEqual(r['reuse'],{'乙':'甲'})
        self.assertEqual(r['attribution'],'对照不足')
        r=self.c.request('study-combine',dict(p,scope='整页',changed=['甲'],
              groups={'原流程':True,'单甲':True,'单乙':True,'联合':False}))
        self.assertIn('乙',r['run'])
        self.assertEqual((r['extra_ms'],r['attribution']),(90,'组合有害'))
        rows[0]['needs']=['乙']
        self.assertEqual(self.c.request('study-combine',p)['status'],'blocked')

    def test_N06_item_intents_one_root(self):
        phrases=['同意','批准执行','因为这能省事','为什么要改','不采用','稍后再改','撤回','','执行前先看看']
        rows=[dict(fragment=str(n),version='一',scope='本项目',action='采用',text=x) for n,x in enumerate(phrases)]
        p=dict(task='一个任务',items=rows,current={x['fragment']:'一' for x in rows})
        a=self.c.request('study-decisions',p)
        self.assertEqual(a['roots'],1)
        self.assertEqual(a['explain_first'],['3'])
        self.assertFalse(any(v['ready'] for v in a['items']))
        p.update(review_only=False,approved={x['fragment']:x['binding'] for x in a['items']})
        b=self.c.request('study-decisions',p)
        self.assertEqual([v['fragment'] for v in b['items'] if v['ready']],['1'])
        self.assertTrue(b['items'][5]['keep_task'])
        rows[1]['proposal']='变更'
        self.assertFalse(self.c.request('study-decisions',p)['items'][1]['ready'])
        p['current']['1']='二'
        self.assertFalse(self.c.request('study-decisions',p)['items'][1]['ready'])

    def test_N06_handoff_only_once(self):
        def signal(s,n):
            return write(self.c,'study-handoff',task='待续',handoff=n,signal=s,verified=True)['resume']
        self.assertFalse(signal('你在工作吗','甲'))
        self.assertTrue(signal('约定按钮','甲'))
        self.assertFalse(signal('交还控制','甲'))
        self.assertTrue(signal('交还控制','乙'))

    def test_N07_placement(self):
        p=dict(scope='全局',tool=True,projects=2,related=['旧条','新条'],early=True)
        q=self.c.request('study-place',p)
        self.assertEqual(q['destination'],'工具专项')
        self.assertEqual(len(q['related']),2)
        self.assertTrue(q['entry'] and q['suggest_only'])
        for scope in ('本次','个人资料','项目','技能'):
            self.assertEqual(self.c.request('study-place',dict(p,scope=scope))['destination'],scope)

    def test_N08_three_groups_new_domains(self):
        q=self.c.request('study-compare',suite())
        self.assertTrue(q['transferable'])
        self.assertEqual(q['groups']['选型']['passed'],[2,2,3])
        self.assertEqual(q['groups']['产品']['passed'],[2,3,3])
        self.assertTrue(q['rows'][0]['method']['choice']['confirm'])
        self.assertTrue(q['rows'][-1]['method']['choice']['check'])
        self.assertIsNone(q['live'])
        self.assertEqual(q['model_calls'],0)
        self.assertFalse(self.c.request('study-compare',dict(suite(),environment={}))['transferable'])
        self.assertFalse(self.c.request('study-compare',dict(suite(),training_domains=['产品']))['transferable'])
        p=suite()
        p['tests'][0]['origin']=p['training'][0]
        with self.assertRaises(Block):
            self.c.request('study-compare',p)
        p=suite()
        p['tests'].append(dict(p['tests'][0],root='另一版本'))
        with self.assertRaises(Block):
            self.c.request('study-compare',p)

    def test_S05_method_independent_no_user_contributions(self):
        q=dict(suite(),area=A,approved=True,developer_reviewed=True,origin='开发者合成')
        demo=dict(id='writer',problem=q['tests'][3]['problem'],area=A)
        self.assertEqual(self.c.request('study-method',demo)['status'],'native')
        self.assertEqual(write(self.c,'study-public',**q)['status'],'accepted')
        self.assertEqual(self.c.request('study-method',demo)['choice']['action'],'现有组件')
        self.assertEqual(self.c.request('study-method',dict(demo,conflict=True))['status'],'native')
        self.assertEqual(self.c._board.request('summary')['issues'],{})
        with self.c._board.vault.open() as db:
            self.assertEqual(list(db.rows('votes')),[])
        write(self.c,'study-public',id='writer',withdraw=True)
        with self.assertRaises(Block):
            write(self.c,'study-public',**q)
        with self.assertRaises(Block):
            write(self.c,'study-public',**dict(q,origin='公共',release='缺失'))
        write(self.c,'configure',id='writer',receive=False)
        with self.assertRaises(Block):
            write(self.c,'study-public',**q)

    def test_S06_S08_priority_and_individual_loss(self):
        q=suite()
        for i in (0,1):
            item=q['tests'][i]
            item['problem']['kind']='产品'
            item['problem']['requirements']=['完整'] if i else ['基础']
            item['grade']['allowed']=['重新核对'] if i else ['复用核对']
        rows=self.c.request('study-compare',q)['rows']
        self.assertEqual(rows[0]['method']['choice']['action'],'复用核对')
        self.assertEqual(rows[1]['method']['choice']['action'],'重新核对')
        q=suite()
        q['tests'][2]['grade']['allowed']=['复用核对']
        report=self.c.request('study-compare',q)
        self.assertFalse(report['transferable'])
        self.assertEqual(report['rows'][2]['verdict'],'block')

    def test_S07_same_environment_and_joint_controls(self):
        p=model_run(['说明示例','顺序提醒'])
        r=self.c.request('study-model',p)
        self.assertEqual((r['status'],r['old']),('建议精简','未验证'))
        for key in ('model','permission','tools','host','reasoning','policy'):
            env=dict(ENV,**{key:'auto'})
            self.assertEqual(self.c.request('study-model',dict(p,environment=env))['status'],'保留')
        for name in ('安全','授权','强制格式','偏好','业务流程','接口','决定权'):
            self.assertEqual(self.c.request('study-model',dict(p,remove=[name]))['status'],'保留')
        self.assertEqual(self.c.request('study-model',dict(p,separable=False))['status'],'保留')
        with self.assertRaises(Block):
            self.c.request('study-model',dict(p,comparisons=p['comparisons'][:2]))
        p['comparisons'][-1]['rows'][1]['after']['passed']=False
        self.assertEqual(self.c.request('study-model',p)['status'],'拦截')
        p['comparisons'][-1]['rows'][1]['after']['conditions']=environment(dict(ENV,model='m1'))
        with self.assertRaises(Block):
            self.c.request('study-model',p)

    def test_S07_switch_restore_approval_and_retire(self):
        p=model_run()
        result=write(self.c,'study-save-model',**p)
        req=dict(id='writer',check=result['check'],document=p['document'],environment=ENV,
                 controls_valid=True,regressed=False)
        def selected(**changes):
            return self.c.request('study-route',dict(req,**changes))['remove']
        self.assertTrue(selected())
        for env in (dict(ENV,model='m1'),dict(ENV,model='mixed'),dict(ENV,tools='v2'),{}):
            self.assertFalse(selected(environment=env))
        self.assertTrue(selected())
        for opts in (dict(regressed=True),dict(controls_valid=False),dict(document='手改')):
            self.assertFalse(selected(**opts))
        write(self.c,'study-withdraw-model',id='writer',check=result['check'])
        self.assertFalse(selected())
        with self.assertRaises(Block):
            write(self.c,'study-save-model',**p)

    def test_N08_budget_zero_exact_excess_missing_and_retry(self):
        one=dict(event='甲',phase='验证',elapsed_ms=100,wait_ms=1,calls=1,
                 input_tokens=60,output_tokens=40,rework=0,steps=1)
        self.assertEqual(cost([one],DEFAULT_BUDGET,0)['remaining'],0)
        limits=dict(DEFAULT_BUDGET,max_tokens=100)
        self.assertEqual(cost([one,one],limits,200)['samples'],1)
        self.assertEqual(cost([one],limits,200)['decision'],'pass')
        self.assertEqual(cost([one,dict(one,event='乙',phase='重试')],limits)['decision'],'block')
        self.assertEqual(cost([dict(one,input_tokens=None)],limits)['decision'],'review')
        self.assertEqual(cost([dict(one,output_tokens=None)],dict(limits,require_usage=True))['decision'],'block')
        with self.assertRaises(Block):
            cost([one,dict(one,output_tokens=99)],limits)
        self.assertEqual(self.c.request('study-cost',dict(id='writer',rows=[one],grant=101))['remaining'],1)
        b=dict(conditions='同条件',passed=True,elapsed_ms=2000,tokens=500,omissions=0,recurrence=0,wasted=0)
        for change,state in [(dict(tokens=800),'review'),(dict(tokens=70000),'block'),(dict(elapsed_ms=120001),'block'),
            (dict(breach=True),'block'),(dict(omissions=1),'block'),(dict(tokens=5,passed=False),'block'),
            (dict(missed_approval=True),'block'),(dict(wasted=1),'block'),(dict(recurrence=1),'block'),
            (dict(conditions='不同环境'),'unknown'),(dict(tokens=None),'unknown'),(dict(tokens=10),'gain')]:
            self.assertEqual(compare(b,dict(b,**change),DEFAULT_BUDGET),state)
