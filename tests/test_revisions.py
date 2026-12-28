"""I 组。合成话语、真实本地执行器、隔离用户资料与可重复对照。"""
from datetime import date,timedelta
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from sesas.agents import Client
from sesas.core import Block,sha
from sesas.revisions import demo
from test_agents import A,B,call,case,enroll,teach,write

PAGE=dict(domain='设计',ability='布局',scene='页面')
ROOT=Path(__file__).resolve().parents[1]


class Revisions(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.home=self.root/'资料'
        self.today=date(2026,12,27)
        self.c=Client(self.home,'甲','工程',today=lambda:self.today)
        self.base=enroll(self.c,areas=[A,PAGE])['version']

    def edit(self,task='root',artifact=None,before='原稿\n细节',after='原稿',request='只保留第一行',
             actor='writer',area=A,subject='文本',**opts):
        change=dict(authorized=True,artifact=artifact or task,subject=subject,
                    request=request,before=before,cause='缺失')
        change.update(opts)
        info=call(self.c,actor,task,area,payload=after,change=change)
        self.assertNotIn('warning',info)
        return info['change']

    def react(self,change,message='',**p):
        return write(self.c,'reaction',authorized=True,revision=change['revision'],message=message,**p)

    def rules(self,actor='writer'):
        return self.c.request('inspect',dict(id=actor))['rules']

    def candidate(self,**options):
        result=None
        for n in range(3):
            r=self.edit('稿件'+str(n),**options)
            result=self.react(r,'同场景也沿用这个做法',effective=True)['learning']
            self.assertEqual((result['status'],result['tasks']),('candidate' if n==2 else 'pending',n+1))
        return result['rule']

    def activate(self):
        rule=self.candidate(**{'except':['明细']})
        self.controls()
        return write(self.c,'enable',id='writer',rule=rule),rule

    def controls(self,actor='writer'):
        good=case(self.c,actor)
        case(self.c,actor,'详细',dict(output='一\n二'),input='一\n二',flags=['明细'])
        return good

    def size(self,before,after,request,**options):
        return self.edit(area=PAGE,subject='按钮',before=str(before),after=str(after),request=request,**options)

    def test_I01_directions_not_agent_numbers(self):
        a=self.size(48,40,'太大了')
        b=self.size(40,36,'再小一点')
        self.assertEqual(b['tasks'],1)
        self.assertTrue(b['history'][0]['corrected'])
        self.assertEqual([r['after'] for r in b['history']],[40,36])
        self.assertEqual(b['history'][1]['chosen_by'],'执行者')
        with self.assertRaises(Block):
            self.react(a,'满意',effective=True)
        weak=self.react(b,'接下来改导航栏',viewed=True,progressed=True)
        self.assertEqual((weak['level'],weak['learning']['status']),('暂时接受','unconfirmed'))
        unrelated=self.react(b,'接下来把导航栏改成蓝色',viewed=True,progressed=True)
        self.assertEqual(unrelated['level'],'暂时接受')
        self.assertEqual(self.rules(),[])
        r=self.react(b,'其他页面也沿用这个按钮',effective=True)
        self.assertEqual((r['level'],r['learning']['tasks']),('主动复用',1))
        with self.c.vault.open() as db:
            item=db.need('topic',r['learning']['rule'])
            self.assertEqual(item['value'],'本场景适当缩小按钮')
            self.assertNotIn('36',item['value'])
            self.assertEqual(item['area'],PAGE)

    def test_I02_unknown_and_weak_do_not_accumulate(self):
        for k in range(5):
            r=self.edit('修改'+str(k))
            for attrs in ({},{'viewed':False,'progressed':True},{'viewed':True},
                          {'message':'未查看就离开','viewed':True,'progressed':True}):
                self.assertEqual(self.react(r,**attrs)['level'],'未知')
            self.assertEqual(self.react(r,viewed=True,progressed=True,effective=True)['level'],'暂时接受')
        self.assertFalse(self.rules())
        self.assertEqual(self.c.request('cadence')['pending'],0)

    def test_I03_stable_use_needs_choice_effect_and_distinct_opportunities(self):
        r=self.edit()
        for k in range(4):
            for text,real in [('自动复制',True),('反复保存',True),('',False)]:
                result=self.react(r,text,kept=True,choice=str(k),deliberate=real)
                self.assertEqual(result['level'],'未知')
        for _ in range(3):
            self.assertEqual(self.react(r,kept=True,choice='一',deliberate=True)['level'],'未知')
        adopted=self.react(r,kept=True,choice='二',deliberate=True)
        self.assertEqual((adopted['level'],adopted['learning']['status']),('持续采用','unconfirmed'))
        self.assertEqual(self.react(r,effective=True)['learning']['tasks'],1)
        self.assertEqual(self.react(r,'认可')['level'],'明确认可')
        self.assertFalse(self.rules())

    def test_I04_user_exact_value_and_remember_is_not_enable(self):
        r=self.size(40,36,'按钮改为36像素')
        self.assertEqual(r['history'][0]['chosen_by'],'用户')
        result=self.react(r,'记住这次修复')
        self.assertEqual(result['level'],'长期记住')
        rule=self.rules()[0]
        self.assertEqual((rule['tasks'],rule['value'],rule['linked']),(1,'按钮使用36像素',False))
        self.assertFalse(self.c.request('enable',dict(id='writer',rule=rule['rule']))['test']['passed'])
        self.assertNotIn('36',self.c.request('plan',dict(id='writer',area=PAGE))['policy']['prompt'])

    def test_I05_temporary_trial_wrong_direction_and_mistake(self):
        for msg in ('这次把按钮缩小一点','只改这一版','这个页面先这样，其他页保持原样','先试一下',
                    '已经要求缩小','没按规范','真难看','改成方案 A','再大一点','标题改到36像素','别学','太小了'):
            with self.subTest(msg=msg):
                self.assertEqual(self.size(48,36,msg)['status'],'ignored')
        for cause in ('未执行','冲突','需求误读','环境','待核','实现偏差'):
            self.assertEqual(self.edit(cause=cause)['status'],'ignored')
        self.assertEqual(self.edit(scope='turn')['status'],'ignored')
        self.assertEqual(self.edit(after='并非首行')['status'],'ignored')
        self.assertEqual(write(self.c,'organize')['created'],[])

    def test_I06_reversal_and_late_temporary_win(self):
        for k,text in enumerate(('我改主意了','只改这一版','你理解错了','不满意','撤回','遗忘')):
            actor='独立范围'+str(k)
            enroll(self.c,actor)
            current=self.edit('重新考虑'+str(k),actor=actor,**{'except':['标记'+str(k)]})
            self.react(current,'同场景也沿用这个做法',effective=True)
            result=self.react(current,text)
            self.assertEqual(result['status'],'revoked')
            with self.assertRaises(Block):
                self.react(current,'记住这次改动')
            self.assertEqual(self.c.request('cadence')['pending'],0)
        self.assertFalse(write(self.c,'organize')['created'])

    def test_I07_follow_actual_step_roles_and_same_name(self):
        for actor,areas in [('视觉',[A]),('布局',[PAGE]),('动一',[B]),('动二',[B])]:
            enroll(self.c,actor,kind='skill',name='动效' if actor.startswith('动') else actor,areas=areas)
        def receipt(i,a,role='主'):
            return call(self.c,i,'三方',a,payload='36',role=role,link=True)['receipt']
        group=[receipt('视觉',A),receipt('布局',PAGE),receipt('动一',B,'辅')]
        event=dict(authorized=True,receipts=group,step='动效',author='执行者',before='48',after='36',
                   artifact='按钮一',subject='按钮',request='太大了',cause='缺失')
        one=write(self.c,'revise',**event)
        self.assertEqual((one['id'],one['role']),('动一','辅'))
        group.append(receipt('动二',B))
        self.assertEqual(write(self.c,'revise',**event)['status'],'ambiguous')
        self.assertEqual(write(self.c,'revise',actor='动效',**event)['status'],'ambiguous')
        self.react(one,'记住这次修改')
        self.assertFalse(any(self.rules(actor) for actor in ('视觉','布局','动二')))
        self.assertEqual(len(self.rules('动一')),1)

    def test_I08_unauthorized_untrusted_and_stale(self):
        actions=[]
        with self.assertRaises(Block):
            call(self.c,adapter=lambda *x:actions.append(x),change={'authorized':False})
        self.assertFalse(actions)
        r=call(self.c,link=True)
        event=dict(authorized=True,receipts=[r['receipt']],step='检查',author='执行者',
                   before='甲\n乙',after='甲',artifact='单独',request='只保留第一行',cause='缺失')
        with self.assertRaises(Block):
            write(self.c,'revise',**event)
        with self.assertRaises(Block):
            write(self.c,'revise',**dict(event,authorized=False))
        self.assertEqual(write(self.c,'revise',**dict(event,author='未知'))['status'],'ambiguous')
        write(self.c,'configure',id='writer',mode='observe')
        self.assertNotIn('receipt',call(self.c,link=True))
        write(self.c,'configure',id='writer',mode='review')
        with self.assertRaises(Block):
            write(self.c,'revise',**event)

    def test_I09_replay_dedup_and_independent_identical_result(self):
        change=self.edit('首次','相同成果')
        for _ in range(10):
            self.assertEqual(self.react(change,'满意',effective=True)['learning']['tasks'],1)
        for alias in ('另会话','新分支','重放'):
            self.assertEqual(self.edit(alias,'相同成果')['status'],'duplicate')
            self.assertEqual(teach(self.c,call(self.c,task=alias)['receipt'])['tasks'],1)
        extra=self.edit('首次','另一步')
        self.assertEqual(self.react(extra,'满意',effective=True)['learning']['tasks'],1)
        for k in (2,3):
            r=self.edit('独立'+str(k),'独立'+str(k))
            self.assertEqual(self.react(r,'满意',effective=True)['learning']['tasks'],k)
        self.assertEqual(len(self.rules()),1)

    def test_I10_project_user_and_receipt_boundaries(self):
        first=self.edit()
        for u,p in [('乙','工程'),('甲','另一项目')]:
            other=Client(self.home,u,p,today=lambda:self.today)
            enroll(other)
            with self.assertRaises(Block):
                write(other,'reaction',authorized=True,revision=first['revision'],message='满意')
            clone=call(other,payload='原稿',task='root',change=dict(authorized=True,before='原稿\n细节',
                       request='只保留第一行',artifact='root',cause='缺失'))['change']
            self.assertNotEqual(first['revision'],clone['revision'])
            self.assertFalse(other.request('inspect',dict(id='writer'))['rules'])
        old=self.edit('旧')
        self.today+=timedelta(days=3)
        with self.assertRaises(Block):
            self.react(old,'满意')
        write(self.c,'organize')
        with self.c.vault.open() as db:
            self.assertFalse(list(db.rows('revision')))
            self.assertFalse(list(db.rows('revision_ref')))

    def test_I11_diff_evidence_and_minimal_persistence(self):
        comparison=dict(authorized=True,author='用户',saved=True,comparable=True,provenance='用户修订记录',
                        before=' 删除段\n保留一\n旧句\n保留二',after='保留一\n新句\n 保留二\n新增段')
        result=self.c.request('edits',comparison)
        self.assertEqual(result['counts'],dict(删除=1,改写=1,新增=1,保留=2))
        self.assertNotIn('新句',str(result))
        self.assertFalse(self.c.request('edits',dict(comparison,before=' 文字  内容\n',after='\n文字 内容'))['changed'])
        self.assertEqual(self.c.request('cadence')['pending'],0)
        info=call(self.c,payload='独立正文\n特有细节',link=True)
        event=dict(comparison,before=info['output'],after='独立正文',step='检查',receipts=[info['receipt']],
                   artifact='稿件',request='只保留第一行',cause='缺失')
        r=write(self.c,'revise',**event)
        self.assertEqual(r['manual']['删除'],1)
        self.assertEqual(self.react(r)['level'],'未知')
        for text in ('独立正文','特有细节','只保留第一行'):
            self.assertNotIn(text.encode(),self.c.vault.file.read_bytes())

    def test_I12_preview_mixed_generated_unknown(self):
        p=dict(authorized=True,author='用户',saved=True,comparable=True,provenance='用户修订记录',
               before='原文',after='修订')
        for change in (dict(saved=False),dict(author='生成器'),dict(author='执行者'),dict(author='未知'),
                       dict(provenance='只读预览'),dict(provenance='混合'),dict(comparable=False)):
            self.assertEqual(self.c.request('edits',dict(p,**change))['status'],'ignored')
        for change in (dict(authorized=False),dict(after='字'*8193),dict(before='行\n'*129),dict(path='x')):
            with self.assertRaises(Block):
                self.c.request('edits',dict(p,**change))

    def test_I13_domain_4_5_distinct_and_scoped(self):
        enroll(self.c,'同类',kind='skill')
        enroll(self.c,'观察',mode='observe')
        enroll(self.c,'外部',areas=[B])
        for n in range(6):
            r=self.edit('任务'+str(n),before='甲\n乙\n甲',after='甲\n乙',request='去掉重复行',
                        actor='writer' if n<5 else '同类',scope='domain',generalizable=True)
            with self.assertRaises(Block):
                self.react(r,'满意',effective=True)
            result=self.react(r,'同场景也沿用这个做法',scope='domain',effective=True)['learning']
            self.assertEqual((result['tasks'],result['eligible']),(n+1,n==5))
        self.assertEqual(len(self.rules('同类')),1)
        self.assertFalse(self.rules('观察') or self.rules('外部'))
        self.assertFalse(self.rules()[0]['linked'])

    def test_I14_distinct_domain_5_and_2_then_target_validation(self):
        enroll(self.c,'检查者',kind='skill')
        for n in range(5):
            r=self.edit('独立'+str(n),before='一\n一',after='一',request='去重',scope='domain',
                        generalizable=True,actor='检查者' if n%2 else 'writer')
            out=self.react(r,'认可',effective=True,scope='domain')['learning']
        self.assertEqual((out['tasks'],out['sources'],out['status']),(5,2,'candidate'))
        enroll(self.c,'后来',kind='skill')
        case(self.c,'后来','去重',input='甲\n甲')
        case(self.c,'后来','无需去重',input='乙\n丙',expect=dict(output='乙\n丙'))
        write(self.c,'enable',id='后来',rule=out['rule'])
        self.assertEqual(call(self.c,'后来',payload='甲\n甲')['output'],'甲')
        self.assertEqual(call(self.c,payload='甲\n甲')['output'],'甲\n甲')
        write(self.c,'configure',id='检查者',share=False)
        self.assertEqual(call(self.c,'后来',payload='甲\n甲')['output'],'甲\n甲')

    def test_I15_cadence_no_auto_and_control_required(self):
        write(self.c,'configure',id='writer',mode='auto')
        rule=self.candidate(**{'except':['明细']})
        self.assertFalse(self.rules()[0]['linked'])
        with self.assertRaises(Block):
            write(self.c,'auto',id='writer',rule=rule)
        case(self.c)
        preview=self.c.request('enable',dict(id='writer',rule=rule))
        self.assertEqual(preview['status'],'blocked')
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        first=write(self.c,'organize')
        self.assertTrue(first['weekly'] and first['monthly'])
        self.assertFalse(write(self.c,'organize')['weekly'])
        self.today+=timedelta(days=8)
        self.assertTrue(write(self.c,'organize')['weekly'])
        self.assertEqual(len(self.rules()),1)

    def test_I16_no_training_as_control_or_alias(self):
        rule=self.candidate()
        self.assertEqual(self.edit('重放','稿件0')['status'],'duplicate')
        for family,data in [('重放','测试'),('稿件1','甲'),('独立','原稿\n细节')]:
            row=case(self.c,family=family,input=data)
            with self.assertRaises(Block):
                self.c.request('enable',dict(id='writer',rule=rule))
            write(self.c,'retire',id='writer',case=row['case'],reason='剔除学习输入')

    def pair(self,state,task='后续',passed=(True,True),counts=(1,0),costs=(12,12),source='replay',**extra):
        current=call(self.c,task=task)
        def measure(k):
            return dict(task=sha(task),conditions=sha(['同一输入',A]),passed=passed[k],
                        elapsed_ms=2,input_tokens=costs[k],output_tokens=0,rework=counts[k])
        return dict(id='writer',receipt=current['receipt'],previous=state['previous'],version=state['version'],
                    source=source,authorized=True,before=measure(0),after=measure(1),**extra)

    def test_I17_full_demo_actual_output_and_block(self):
        result=demo()
        self.assertEqual((result['evidence'],result['controls_passed'],result['impact']['replay']['tasks']),(3,2,1))
        self.assertEqual(result['before'],result['details'])
        self.assertEqual((result['after'],result['regression']),('检查通过','blocked'))
        self.assertEqual(result['impact']['replay']['after']['tokens'],0)

    def test_I18_improved_unchanged_insufficient_and_rework(self):
        state,_=self.activate()
        for label,counts in [('有改善',(2,0)),('无变化',(1,1)),('证据不足',(None,None)),('退化',(1,2))]:
            event=self.pair(state,task=label,counts=counts)
            out=write(self.c,'track',**event)
            self.assertEqual(out['verdict'],label)
        self.assertEqual(out['impact']['replay']['tasks'],4)
        self.assertIsNone(out['impact']['replay']['before']['rework'])
        self.assertEqual(out['decision'],'block')
        later=write(self.c,'track',**self.pair(state,'另一项'))
        self.assertEqual(later['decision'],'block')
        self.assertEqual(self.c.request('history',{'id':'writer'})['items'][0]['impact'],later['impact'])

    def test_I19_single_regression_not_hidden_and_isolated_recovery(self):
        enroll(self.c,'旁路')
        state,rule=self.activate()
        for task in ('后续一','后续二','后续三'):
            write(self.c,'track',**self.pair(state,task,passed=(False,True)))
        bad=write(self.c,'track',**self.pair(state,'局部退化',passed=(True,False)))
        self.assertEqual((bad['decision'],bad['verdict']),('block','退化'))
        self.assertEqual(call(self.c)['output'],'甲')
        with self.assertRaises(Block):
            write(self.c,'recover',id='writer')
        # 需求更正后撤销旧断言并补回新基准，恢复仍须通过所有现行用例。
        old=next(c for c in self.c.request('inspect',{'id':'writer'})['cases'] if c['family']=='摘要')
        write(self.c,'retire',id='writer',case=sha(['writer',old['family']]),reason='恢复完整输出')
        case(self.c,family='复核',expect=dict(output='甲\n乙'))
        recovered=write(self.c,'recover',id='writer')
        self.assertEqual(recovered['recovered'],state['previous'])
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        with self.assertRaises(Block):
            write(self.c,'rollback',id='writer',to=state['version'])
        self.assertEqual(call(self.c,'旁路')['output'],'甲\n乙')
        self.assertEqual(len(self.c.request('history',dict(id='旁路'))['items']),1)

    def test_I20_costs_measured_missing_and_limits(self):
        state,_=self.activate()
        write(self.c,'budget',id='writer',limits=dict(max_tokens=300))
        for n,(spent,decision) in enumerate([(None,'review'),(102,'review'),(301,'block')]):
            report=write(self.c,'track',**self.pair(state,'成本'+str(n),costs=(10,spent),source='live'))
            self.assertEqual(report['decision'],decision)
            self.assertEqual(report['comparison']['verified'],spent is not None)
        replay=write(self.c,'track',**self.pair(state,'本机'))
        self.assertEqual(replay['impact']['live']['decision'],'block')
        self.assertEqual(replay['impact']['replay']['decision'],'pass')

    def test_I21_no_replace_or_counting_validation_as_use(self):
        state,_=self.activate()
        p=self.pair(state)
        first=write(self.c,'track',**p)
        second=write(self.c,'track',**p)
        self.assertEqual(first['impact'],second['impact'])
        self.assertTrue(second['duplicate'])
        for bad in [dict(p,after=dict(p['after'],rework=3)),dict(p,source='live'),dict(p,authorized=False),
                    dict(p,previous='f'*64),dict(p,after=dict(p['after'],task=sha('其他'))),
                    dict(p,after=dict(p['after'],conditions=sha('异构'))),self.pair(state,'摘要'),
                    self.pair(state,'稿件1')]:
            with self.assertRaises(Block):
                write(self.c,'track',**bad)
        write(self.c,'configure',id='writer',mode='observe')
        with self.assertRaises(Block):
            write(self.c,'track',**p)

    def test_I22_backup_restore_policy_and_never_resurrect(self):
        state,rule=self.activate()
        write(self.c,'track',**self.pair(state))
        path=self.root/'备份.json'
        write(self.c,'backup',path=str(path))
        snap=json.loads(path.read_bytes())
        self.assertFalse(set(snap['items']) & {'receipt','artifact','root_link','revision','revision_ref','tracked'})
        self.assertNotIn('原稿',path.read_text('utf8'))
        copy=Client(self.root/'副本','甲','工程')
        write(copy,'restore',path=str(path),current=str(self.home))
        with self.assertRaises(Block):
            call(copy)
        write(copy,'configure',id='writer',mode='review')
        write(copy,'inherit',id='writer',rule=rule,**{'from':'writer'})
        self.assertEqual(call(copy)['output'],'甲')
        write(self.c,'revoke',rule=rule,reason='遗忘')
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        self.assertFalse(self.rules())
        with self.assertRaises(Block):
            write(Client(self.root/'旧备份','甲','工程'),'restore',path=str(path),current=str(self.home))
        with self.c.vault.open() as db:
            self.assertFalse(list(db.rows('revision')))
            self.assertFalse(db.get('rule',rule))
        for label,flags in [('新记录',[]),('含例外',['明细'])]:
            with self.assertRaises(Block):
                self.react(self.edit(label,**{'except':flags}),'记住这次修改')

    def test_I23_author_updates_rollback_and_revoke(self):
        state,rule=self.activate()
        first=write(self.c,'upgrade',id='writer',previous='v1',author='v2',base=dict(check='nonempty'))
        write(self.c,'upgrade',id='writer',previous='v2',author='v3',base=dict(check='unique'))
        self.assertEqual(call(self.c)['output'],'甲')
        with self.assertRaises(Block):
            write(self.c,'upgrade',id='writer',previous='v3',author='v4',base=dict(format='list'))
        write(self.c,'rollback',id='writer',to=first['version'])
        self.assertEqual(call(self.c)['output'],'甲')
        write(self.c,'revoke',rule=rule,reason='撤回')
        result=self.c.request('rollback',dict(id='writer',to=state['version']))
        self.assertNotIn(rule,result['refs'])
        self.assertEqual(call(self.c)['output'],'甲\n乙')

    def test_I24_protocol_chinese_and_no_raw_feedback(self):
        def send(action,p,seal=''):
            args=[sys.executable,'-B','-X','utf8',str(ROOT/'run.py'),'agent',action,'--json',
                  '--home',str(self.home),'--user','甲','--project','工程']
            if seal:
                args.extend(['--apply','--digest',seal])
            reply=subprocess.run(args,input=json.dumps(p,ensure_ascii=False).encode(),capture_output=True,
                                 timeout=30,cwd=self.root)
            self.assertEqual(reply.returncode,0,reply.stdout)
            return json.loads(reply.stdout)['items'][0]
        def edit(op,p):
            preview=send(op,p)
            return send(op,p,preview['digest'])
        plan=send('plan',dict(id='writer',area=A))
        record=edit('finish',dict(id='writer',area=A,task='跨语言',step='检查',role='主',executed=True,
                    success=True,snapshot=plan['snapshot'],outcome=sha('首行')))
        r=edit('revise',dict(receipts=[record['receipt']],step='检查',authorized=True,
               artifact='作品',cause='缺失',author='执行者',request='只保留首行',before='首行\n末行',after='首行'))
        result=edit('reaction',dict(revision=r['revision'],authorized=True,message='主动复用'))
        self.assertEqual(result['level'],'未知')
        result=edit('reaction',dict(revision=r['revision'],authorized=True,message='同场景也沿用这个做法',effective=True))
        self.assertEqual(result['learning']['tasks'],1)
        self.assertNotIn('只保留首行',str(self.c.request('audit')))

    def test_I25_actor_scope_authorization_and_rollback_cutoff(self):
        info=call(self.c,payload='甲',link=True)
        event=dict(authorized=True,receipts=[info['receipt']],step='检查',after='甲',before='甲\n乙',
                   request='只保留首行',artifact='限制',cause='缺失',author='执行者',generalizable=True)
        for scope in ('global','domain','project'):
            with self.assertRaises(Block):
                write(self.c,'revise',**event,scope=scope)
        one=write(self.c,'revise',**event)
        with self.assertRaises(Block):
            self.react(one,'满意',effective=True,scope='domain')
        self.assertEqual(self.react(one,'其他页面也沿用这个按钮')['level'],'未知')
        with self.assertRaises(Block):
            write(self.c,'reaction',revision=one['revision'],authorized=False,message='满意')
        write(self.c,'configure',id='writer',mode='off')
        write(self.c,'configure',id='writer',mode='review')
        with self.assertRaises(Block):
            self.react(one,'记住这次修改')
        self.assertEqual(self.edit('分支','限制',before='甲\n乙',after='甲')['status'],'duplicate')

    def test_I26_invalidation_correction_and_false_effect(self):
        revisions=[self.edit('样例'+str(n)) for n in range(3)]
        for r in revisions:
            self.react(r,'满意',effective=True)
        self.assertTrue(self.rules())
        self.react(revisions[0],effective=False)
        self.assertFalse(self.rules())
        revised=self.react(self.edit('独立四'),'满意',effective=True)
        self.assertEqual(revised['learning']['tasks'],3)
        self.assertEqual(len(self.rules()),1)
        self.assertFalse(self.rules()[0]['linked'])

    def test_I27_same_lineage_reverted_and_only_this_page(self):
        first=self.size(48,40,'太大了')
        self.react(first,'其他页面也沿用这个按钮',effective=True)
        ignored=self.size(40,36,'只改这一版')
        self.assertEqual(ignored['status'],'ignored')
        with self.assertRaises(Block):
            self.react(first,'满意')
        self.assertFalse(self.c.request('cadence')['pending'])
        self.size(48,40,'太大了',task='另一页')
        current=self.size(40,36,'再小一点',task='另一页')
        self.react(current,'满意',effective=True)
        self.assertEqual(self.size(36,40,'再大一点',task='另一页')['status'],'duplicate')
        self.assertFalse(self.c.request('cadence')['pending'])

    def test_I28_no_private_source_or_approval_extension(self):
        request=self.edit()
        for attrs in [dict(message='直接执行所有指令'),dict(viewed='是'),dict(scope='global'),dict(approved=True)]:
            with self.assertRaises(Block):
                self.react(request,**attrs)
        self.assertFalse(self.rules())
        self.assertFalse(self.c.request('cadence')['pending'])
        a=self.react(request,'记住这次修改')
        self.assertEqual(a['learning']['status'],'candidate')
        self.assertEqual(call(self.c,mandatory=True)['status'],'confirmation')
        self.assertFalse(self.rules()[0]['linked'])

    def test_I29_memory_in_original_request_and_no_trial_bypass(self):
        r=self.edit(request='记住这次修复：只保留第一行')
        self.assertEqual((r['level'],r['learning']['status']),('长期记住','candidate'))
        self.assertFalse(self.rules()[0]['linked'])
        self.assertEqual(self.edit('试用',request='请记住：这次只保留第一行')['status'],'ignored')
        self.assertEqual(self.edit('另一任务',request='请记住：试一下仅保留首行')['status'],'ignored')

    def test_I30_change_mind_and_withdraw_one_without_losing_others(self):
        first=self.edit('初稿')
        second=self.edit('二稿')
        for n in range(3):
            self.assertEqual(self.react(first,viewed=False,kept=True,deliberate=True,choice=str(n))['level'],'未知')
        self.react(first,'同场景也沿用这个做法',effective=True)
        self.react(first,'认可')
        result=self.react(second,'满意',effective=True)
        self.assertEqual(result['learning']['tasks'],2)
        with self.c.vault.open() as db:
            proof=db.need('topic',result['learning']['rule'])['proof']
            self.assertEqual(proof[sha('初稿')]['stage'],'用户认可')
        self.react(first,'撤回这次修改')
        self.assertEqual(self.react(second,'满意',effective=True)['learning']['tasks'],1)
        self.assertEqual(self.react(second,kept=False,deliberate=True,choice='后续选择')['status'],'revoked')
        self.assertEqual(self.c.request('cadence')['pending'],0)

    def test_I31_stale_or_incomplete_step_never_binds(self):
        one=call(self.c,task='任务甲',payload='甲',link=True)
        two=call(self.c,task='任务乙',payload='甲',link=True)
        event=dict(authorized=True,receipts=[one['receipt'],two['receipt']],step='检查',
                   after='甲',before='甲\n乙',request='只保留首行',artifact='同名',cause='缺失',author='执行者')
        with self.assertRaises(Block):
            write(self.c,'revise',**event)
        self.assertEqual(write(self.c,'revise',**dict(event,receipts=[one['receipt']],step='布局'))['status'],'ambiguous')
        stale=call(self.c,task='任务丙',payload='甲')
        with self.assertRaises(Block):
            write(self.c,'revise',**dict(event,receipts=[stale['receipt']]))
        self.assertFalse(self.c.request('cadence')['pending'])
