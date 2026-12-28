"""K 组。仅使用临时脱敏文件、虚构权限和本机确定性任务。"""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock,patch

import test_standards as j
from test_agents import A,B,case,call,write,enroll,learn,teach
from test_cost import pair
from sesas.core import Block,sha
from sesas.agents import Client
from sesas.retrospective import Grant
from sesas import standard_changes as sc

P=dict(id='writer',source='样本',since='2026-01-01',until='2026-12-01',authorized=True)
D=dict(A,domain='编辑')


def record(n,**kw):
    entry=dict(id='writer',user='甲',project='项目',source='样本',date='2026-10-10',
               origin='证据'+str(n),root='任务'+str(n),kind='learn',state='允许',reliable=True,
               area=A,verified=True,version='v1',learn=dict(note='检查时保留首行',stage='用户认可',
               cause='缺失',key='format',value='brief'))
    return dict(entry,**kw)


def failed(n,**kw):
    bad=record(n,kind='error',**kw)
    del bad['learn']
    bad['error']=dict(failed=True,independent=True,at_time=dict(input='甲\n乙',flags=[],mandatory=False),
                      expected='甲',observed='甲\n乙')
    return bad


class History(unittest.TestCase):
    setUp=j.Standards.setUp
    client=j.Standards.client
    baseline=j.Standards.baseline
    split=j.Standards.split

    def bind(self,reader):
        self.c.past=Grant('甲','项目','样本',P['since'],P['until'],reader)

    def load(self,*rows,**kw):
        self.bind(lambda *_:list(rows))
        return write(self.c,'past-import',**dict(P,**kw))

    def test_K01_no_access_no_read(self):
        reader=Mock(side_effect=AssertionError('不应读取'))
        self.bind(reader)
        for params in (dict(authorized=False),dict(source='别处'),dict(since='2025-01-01')):
            with self.assertRaises(Block):
                self.c.request('past-import',dict(P,**params))
        for user,project in [('甲','别的项目'),('乙','项目')]:
            other=Client(self.home,user,project,past=self.c.past)
            enroll(other)
            with self.assertRaises(Block):
                other.request('past-import',P)
        write(self.c,'configure',id='writer',mode='observe')
        with self.assertRaises(Block):
            self.c.request('past-import',P)
        reader.assert_not_called()

    def test_K02_preview_scope_and_replay(self):
        rows=[record(1),record(2,root='任务1'),record(3,origin='证据1'),record(4,date='2025-01-01'),
              record(5,user='乙'),record(6,project='乙'),record(7,source='乙'),record(8,reliable=False),
              record(9,kind='index'),record(10,kind='summary'),record(11,state='仅观察'),
              record(12,verified=False),record(13,state='禁学'),record(14,version='v0')]
        self.bind(lambda *_:rows)
        q=self.c.request('past-import',P)
        self.assertEqual(q['added'],1)
        self.assertEqual(q['counts'],dict(index=1,summary=1,rejected=9,duplicate=2))
        self.assertFalse(self.c.request('cadence')['pending'])
        self.c.request('past-import',P,apply=True,digest=q['digest'])
        self.assertEqual(self.c.request('cadence')['pending'],1)
        saved=self.c.vault.snapshot()
        self.assertEqual(write(self.c,'past-import',**P)['added'],0)
        self.assertEqual(saved,self.c.vault.snapshot())
        self.assertEqual(self.load(record(15,root='任务11'))['added'],0)

    def test_K03_file_and_approval(self):
        file=self.root/'脱敏.json'
        file.write_text(json.dumps([record(1)]))
        self.bind(file)
        q=self.c.request('past-import',P)
        file.write_text(json.dumps([record(2)]))
        with self.assertRaises(Block):
            self.c.request('past-import',P,apply=True,digest=q['digest'])
        cmd=[sys.executable,'-B','-X','utf8',str(j.APP/'run.py'),'agent','past-import',
             '--user','甲','--project','项目','--home',str(self.home),'--json',
             '--history-file','样本',P['since'],P['until'],str(file)]
        def run(*opts):
            result=subprocess.run(cmd+list(opts),input=json.dumps(P).encode(),capture_output=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stdout.decode())
            return json.loads(result.stdout)['items'][0]
        q=run()
        self.assertTrue(run('--apply','--digest',q['digest'])['applied'])
        self.assertEqual(run()['added'],0)

    def test_K04_not_a_backfill(self):
        a=self.load(record(1),record(2))
        self.assertEqual(a['accepted'][-1]['status'],'pending')
        self.assertFalse(write(self.c,'organize')['created'])
        write(self.c,'configure',id='writer',mode='off')
        write(self.c,'configure',id='writer',mode='review')
        self.assertEqual(self.load(record(1),record(2))['added'],0)
        self.assertEqual(self.load(record(3))['accepted'][0]['tasks'],1)

    def test_K05_forget_and_suppression(self):
        q=self.load(record(0),record(1),record(2))['accepted'][-1]
        self.assertEqual(q['status'],'candidate')
        write(self.c,'revoke',rule=q['rule'],reason='遗忘')
        self.assertFalse(self.load(record(0),record(1),record(2),record(4))['added'])
        value=record(5)
        value['learn']['except']=['明细']
        self.assertFalse(self.load(value)['added'])
        self.assertNotIn('检查时保留首行',json.dumps(self.c.vault.snapshot(),ensure_ascii=False))
        self.assertEqual(call(self.c)['output'],'甲\n乙')

    def test_K06_blind_case_and_after(self):
        r=self.load(failed(4),record(1),record(2),record(3))
        key=r['cases'][0]
        q=self.c.request('blind-task',dict(id='writer',case=key))
        self.assertEqual(q,dict(input='甲\n乙',area=A,flags=[],mandatory=False))
        self.assertNotIn('expect',self.c.request('inspect',dict(id='writer'))['cases'][0])
        rid=r['accepted'][-1]['rule']
        case(self.c,family='已有正确路径',area=B,input='通知\n附加',expect={'output':'通知\n附加'})
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        check=write(self.c,'enable',id='writer',rule=rid)
        self.assertEqual(check['test']['comparison']['delta']['passed_count'],1)
        self.assertEqual(call(self.c)['output'],'甲')
        self.assertEqual(call(self.c,a=B)['output'],'甲\n乙')
        self.assertEqual(self.load(failed(5))['added'],0)

    def test_K07_blind_no_leakage(self):
        invalid=failed(1)
        invalid['error']['at_time']['hint']='解法'
        b=failed(2)
        b['error']['at_time']['input']='正确结果为甲'
        after=failed(3)
        after['error']['independent']=False
        self.assertFalse(self.load(invalid,b,after)['added'])
        self.assertEqual(self.load(failed(4),record(4))['added'],1)
        with self.assertRaises(Block):
            teach(self.c,call(self.c,task='任务4')['receipt'])
        self.assertEqual(self.load(record(8),failed(8))['added'],1)
        teach(self.c,call(self.c,task='任务9')['receipt'])
        self.assertFalse(self.load(failed(9))['added'])

    def test_K08_intents_and_no_action(self):
        for text,expected in [('有必要删吗','咨询'),('能恢复吗','咨询'),('为什么只能临时解除','解释'),
                              ('比较两个方案','比较'),('这次先试一下','尝试'),('我选A','选定'),
                              ('授权执行','执行请求'),('记住这次修复：只保留首行','长期要求'),('取消授权','撤回')]:
            out=self.c.request('decision',dict(task='未完成任务',text=text,mandatory=True,options=['A','B']))
            self.assertEqual(out['intent'],expected)
            self.assertFalse(out['authorized'] or out['executed'])
            self.assertEqual(out['task'],'未完成任务')
            if expected!='撤回':
                self.assertTrue(out['keep_task'])
            self.assertEqual(out['ask'],expected=='执行请求')
        for question in ('能恢复吗','有必要删吗','解释这个问题'):
            self.assertNotIn('rule',teach(self.c,call(self.c)['receipt'],note=question,remember=True))

    def test_K09_context_selected_not_consent(self):
        aliases={'青当':'清单','青单':'请单'}
        q=self.c.request('decision',dict(text='能恢复青当吗',aliases=aliases,task='任务'))
        self.assertEqual(q['subject'],'清单')
        q=self.c.request('decision',dict(text='直接恢复青当青单',aliases=aliases,task='任务'))
        self.assertTrue(q['ask'] and not q['authorized'])
        self.assertEqual(self.c.request('decision',dict(text='1',task='任务'))['intent'],'待核')

    def method(self,private=False):
        enroll(self.c,'peer')
        enroll(self.c,'new',areas=[D])
        rid=None
        for n in range(5):
            who='peer' if n==2 else 'writer'
            data=dict(key='workflow',value=['dedupe'],stage='用户认可',cause='缺失',scope='global',
                      generalizable=True,note='交付时去掉重复行',reason='私有客户' if private else '只需唯一记录时',
                      counterexample='流水保留重复值',verify='核对唯一条数',**{'except':['流水']})
            q=self.load(record(n,id=who,learn=data),id=who)
            if private:
                self.assertFalse(q['added'])
            else:
                rid=q['accepted'][0]['rule']
        return rid

    def test_K10_cross_domain(self):
        rid=self.method()
        case(self.c,'new',area=D,input='甲\n甲')
        with self.assertRaises(Block):
            write(self.c,'enable',id='new',rule=rid)
        case(self.c,'new',family='独立流水',area=D,flags=['流水'],input='乙\n乙',expect={'output':'乙\n乙'})
        write(self.c,'enable',id='new',rule=rid)
        self.assertEqual(call(self.c,'new',a=D,payload='甲\n甲')['output'],'甲')
        self.assertEqual(call(self.c,'new',a=D,flags=['流水'],payload='甲\n甲')['output'],'甲\n甲')
        self.assertEqual(call(self.c,payload='甲\n甲')['output'],'甲\n甲')

    def test_K11_private_no_transfer(self):
        self.assertIsNone(self.method(private=True))
        self.assertFalse(self.c.request('cadence')['pending'])

    def test_K12_environment_only_related(self):
        rid=learn(self.c)
        case(self.c)
        write(self.c,'enable',id='writer',rule=rid)
        args=dict(id='writer',rule=rid,authorized=True,environment=dict(tool='1',system='win'))
        write(self.c,'conditions',**args)
        def verify(source='live',when='2026-12-28',passed=True):
            return write(self.c,'recheck',**args,date=when,source=source,proof='凭据'+args['environment']['tool']+str(passed),passed=passed,
                         version=self.c.request('inspect',dict(id='writer'))['target']['head'])
        self.assertEqual(verify('replay')['state'],'待复核')
        self.assertEqual(verify(when='2026-01-01')['state'],'待复核')
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        self.assertEqual(verify()['state'],'可用')
        self.assertEqual(call(self.c)['output'],'甲')
        self.assertFalse(write(self.c,'conditions',id='writer',authorized=True,environment=dict(other='2'))['affected'])
        args['environment']=dict(tool='2',system='linux')
        self.assertEqual(write(self.c,'conditions',id='writer',authorized=True,
                               environment=args['environment'])['affected'],[rid])
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        self.assertTrue(verify()['joint'])
        self.assertEqual(verify(passed=False)['state'],'已失效')
        self.assertEqual(self.c.request('validity',dict(id='writer'))['items'][0]['state'],'已失效')
        self.assertEqual(call(self.c)['output'],'甲\n乙')

    def test_K13_stable_preferences(self):
        rid=learn(self.c)
        case(self.c)
        write(self.c,'enable',id='writer',rule=rid)
        self.today=self.today.replace(year=2031)
        self.assertFalse(write(self.c,'conditions',id='writer',authorized=True,environment={'app':'新版'})['affected'])
        self.assertEqual(call(self.c)['output'],'甲')


    def edits(self):
        self.baseline()
        rows=['- 在交付前核对引用来源。','- 完成开发后务必执行验收，仅讨论时除外。','- 汇总时先说结论。']
        rows[2]='- 在交付前必须核对总数。'
        self.main.write_bytes(('\n'.join(rows)+'\n').encode())
        ids=[]
        for line in (1,2,3):
            ids.append(write(self.c,'norm-revise',id='writer',file='入口',line=line)['change'])
        return rows,ids

    def test_K14_middle_preserves_human_and_later_changes(self):
        old,ids=self.edits()
        revised=self.main.read_text().splitlines()
        self.main.write_text('人工补充\n'+self.main.read_text()+'保留末尾\n')
        p=dict(id='writer',change=ids[1])
        before=self.main.read_bytes()
        q=self.c.request('norm-undo',p)
        self.assertEqual(self.main.read_bytes(),before)
        self.assertEqual(q['details']['preserved'],['入口'])
        write(self.c,'norm-undo',**p)
        self.assertEqual(self.main.read_text().splitlines(),['人工补充',revised[0],old[1],revised[2],'保留末尾'])
        with self.assertRaises(Block):
            write(self.c,'norm-undo',**p)
        for index in (2,0):
            write(self.c,'norm-undo',id='writer',change=ids[index])
        self.assertEqual(self.main.read_text().splitlines(),['人工补充',*old,'保留末尾'])

    def test_K15_conflict_no_partial(self):
        c,p=self.split()
        q=write(c,'norm-move',**p)
        self.other.write_text(self.other.read_text().replace('核对引用','核对参考资料'))
        before=self.main.read_bytes(),self.other.read_bytes()
        with self.assertRaises(Block):
            write(c,'norm-undo',id='writer',change=q['change'])
        self.assertEqual(before,(self.main.read_bytes(),self.other.read_bytes()))

    def test_K16_cross_file_undo_and_failure(self):
        c,p=self.split()
        original=self.main.read_bytes()
        q=write(c,'norm-move',**p)
        self.other.write_text(self.other.read_text()+'- 手动附加\n')
        before=self.main.read_bytes(),self.other.read_bytes()
        swap=sc._swap
        count=0
        def fail(*args):
            nonlocal count
            count+=1
            if count==2:
                raise OSError('模拟撤销中断')
            swap(*args)
        with patch.object(sc,'_swap',fail),self.assertRaises(OSError):
            write(c,'norm-undo',id='writer',change=q['change'])
        self.assertEqual(before,(self.main.read_bytes(),self.other.read_bytes()))
        write(c,'norm-undo',id='writer',change=q['change'])
        self.assertTrue(self.main.read_bytes().startswith(original))
        self.assertIn('开始前查阅',self.main.read_text())
        self.assertEqual(self.other.read_text(),'- 手动附加\n')

    def test_K17_user_effort(self):
        item=self.cost()
        a,b=item['before']['effort'],item['after']['effort']
        b.update(questions=2,repeats=2,interventions=2,wait_ms=2500,rework=1)
        report=self.effort(item)
        self.assertEqual(report['decision'],'review')
        change=report['usage']['effort']['delta']
        self.assertEqual(change['approvals'],0)
        self.assertEqual(change['questions'],2)
        self.assertEqual(change['wait_ms'],2200)
        self.assertEqual(report['usage']['after']['elapsed_ms'],10010)
        b['approvals']=0
        self.assertEqual(self.effort(item)['decision'],'block')
        b['approvals']=1
        b['first_pass']=False
        self.assertEqual(self.effort(item)['decision'],'block')
        b['first_pass']=True
        b['wait_ms']=None
        self.assertIsNone(self.effort(item)['usage']['effort']['delta']['wait_ms'])

    def cost(self):
        item=pair(ms=10000,tokens=1000,first=True)
        for side in item.values():
            side['effort']=dict(rework=0,repeats=0,questions=0,interventions=0,approvals=1,required=1,
                         wait_ms=300,background_ms=4000,first_pass=True,organize_ms=1,lookup_ms=2,test_ms=3,retry_ms=4)
        return item

    def effort(self,item):
        return self.c.request('user-cost',dict(id='writer',authorized=True,pairs=[item],source='replay'))['comparison']

    def test_K18_approval_and_overhead_gate(self):
        rid=learn(self.c)
        case(self.c)
        p=dict(id='writer',rule=rid)
        ticket=self.c.request('enable',p)['test']['comparison']['ticket']
        item=self.cost()
        item['after']['effort']['test_ms']=120000
        write(self.c,'measure',id='writer',ticket=ticket,authorized=True,pairs=[item])
        self.assertEqual(self.c.request('enable',p)['status'],'blocked')
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        item['after']['effort']['required']=0
        with self.assertRaises(Block):
            self.effort(item)
        with self.assertRaises(Block):
            self.c.request('user-cost',dict(id='writer',authorized=False,pairs=[item],source='replay'))

    def test_K19_necessity(self):
        def decide(**p):
            return self.c.request('necessity',p)['action']
        before=dict(location='技能目录',dependencies='无',restore='整目录')
        for change in ('location','dependencies','restore'):
            self.assertEqual(decide(recovery=True,covered=True,old=before,new=dict(before,**{change:'变更'})),
                             '复核恢复缺口')
        self.assertEqual(decide(recovery=True,covered=True,old=before,new=before),'维持现状')
        self.assertEqual(decide(covered=True,cause='缺失'),'引用已有依据')
        for cause,action in [('未执行','纠正执行'),('漏读','调整入口'),('冲突','核对冲突'),
                             ('表述不清','修订原条款'),('验收遗漏','补测试'),('环境','先排障')]:
            self.assertEqual(decide(cause=cause,covered=True),action)
        self.assertEqual(decide(cause='缺失'),'维持现状')
        self.assertEqual(decide(cause='缺失',evidence=True,benefit=True),'补测试')
        self.assertEqual(decide(cause='缺失',evidence=True,tested=True,benefit=True),'候选待审')
        self.assertFalse(self.main.exists())


    def test_K20_history_withdrawal_stays_stopped(self):
        accepted=self.load(record(1),record(2),record(3))
        rid=accepted['accepted'][-1]['rule']
        case(self.c)
        case(self.c,family='对照',area=B,input='乙\n丙',expect={'output':'乙\n丙'})
        write(self.c,'enable',id='writer',rule=rid)
        self.assertEqual(call(self.c)['output'],'甲')
        self.load(record(1,state='撤回'))
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        self.assertEqual(self.load(record(1))['added'],0)
        self.assertEqual(call(self.c)['output'],'甲\n乙')

    def test_K21_restore_blind_and_forget(self):
        item=self.load(failed(1))
        key=item['cases'][0]
        path=self.root/'历史.json'
        write(self.c,'backup',path=str(path))
        other=Client(self.root/'恢复','甲','项目')
        write(other,'restore',path=str(path),current=str(self.home))
        with self.assertRaises(Block):
            other.request('blind-task',dict(id='writer',case=key))
        write(other,'configure',id='writer',mode='review')
        self.assertNotIn('expect',other.request('blind-task',dict(id='writer',case=key)))
        self.load(failed(1,state='遗忘'))
        with self.assertRaises(Block):
            self.c.request('blind-task',dict(id='writer',case=key))
        self.assertFalse(self.c.vault.snapshot()['items'].get('blind_grade'))

    def test_K22_historical_needs_control(self):
        q=self.load(record(1),record(2),record(3))['accepted'][-1]
        case(self.c)
        with self.assertRaises(Block):
            write(self.c,'enable',id='writer',rule=q['rule'])
        self.assertEqual(call(self.c)['output'],'甲\n乙')

    def test_K23_no_effective_reuse_of_wrong_domain(self):
        rid=self.method()
        case(self.c,input='甲\n甲')
        case(self.c,family='独立流水',flags=['流水'],input='乙\n乙',expect={'output':'乙\n乙'})
        with self.assertRaises(Block):
            write(self.c,'enable',id='writer',rule=rid)
        self.assertEqual(call(self.c,payload='甲\n甲')['output'],'甲\n甲')

    def test_K24_manual_conflict_duplicates(self):
        rows,ids=self.edits()
        before=self.main.read_text()
        self.main.write_text(before+before.splitlines()[1]+'\n')
        prior=self.main.read_bytes()
        with self.assertRaises(Block):
            write(self.c,'norm-undo',id='writer',change=ids[1])
        self.assertEqual(prior,self.main.read_bytes())

    def test_K25_approval_does_not_replace_evidence(self):
        data=self.cost()
        data['after']['effort']['questions']=1
        del data['before']['effort']['repeats']
        result=self.effort(data)
        self.assertTrue(result['usage']['effort']['unknown'])
        self.assertEqual(result['decision'],'review')
        self.assertIsNone(result['usage']['effort']['delta']['repeats'])

    def test_K26_past_not_live_and_no_prior_claim(self):
        q=self.load(record(1),record(2),failed(3))
        self.assertEqual(q['accepted'][-1]['tasks'],2)
        with self.c.vault.open() as db:
            self.assertFalse(list(db.rows('receipt')))
        self.assertFalse(self.c.request('inspect',dict(id='writer'))['rules'])
        self.assertEqual(call(self.c)['output'],'甲\n乙')

    def test_K27_decision_options(self):
        q=self.c.request('decision',dict(task='主任务',text='11',options=['1','2']))
        self.assertEqual(q['intent'],'待核')
        q=self.c.request('decision',dict(task='主任务',text='我选1',options=['1','2'],mandatory=True))
        self.assertEqual(q['intent'],'选定')
        self.assertFalse(q['authorized'])

    def test_K28_executable_demo(self):
        from sesas.retrospective import demo
        with patch('socket.socket.connect',side_effect=AssertionError('不允许联网')):
            result=demo()
        self.assertEqual(result['tasks'],3)
        self.assertEqual(result['added'],0)
        self.assertNotEqual(result['before'],result['after'])


    def test_K29_recovery_does_not_inflate_standards(self):
        conditions=dict(location='既有目录',dependencies='无',restore='整目录')
        for field in ('','dependencies','location','restore'):
            changed=dict(conditions,**{field:'变化'}) if field else conditions
            f=dict(receipts=[call(self.c,task='任务'+field)['receipt']],note='核对新技能恢复方式',
                   step='检查',stage='用户认可',cause='缺失',key='format',value='brief')
            result=write(self.c,'norm-feedback',authorized=True,feedback=f,facts=j.FACT,
                         coverage=dict(recovery=True,covered=True,old=conditions,new=changed))
            self.assertEqual(result['reason'],'复核恢复缺口' if field else '维持现状')
        self.assertFalse(self.c.request('cadence')['pending'])

    def test_K30_no_blind_as_followup(self):
        q=self.load(failed(4),record(1),record(2),record(3))
        rid=q['accepted'][-1]['rule']
        case(self.c,family='对照',area=B,input='另\n页',expect={'output':'另\n页'})
        result=write(self.c,'enable',id='writer',rule=rid)
        for name in ('任务1','任务4'):
            with self.assertRaises(Block):
                write(self.c,'measure',id='writer',pairs=[pair(name)],authorized=True,
                      previous=result['previous'],version=result['version'])

    def test_K31_recheck_no_old_environment(self):
        rid=learn(self.c)
        case(self.c)
        write(self.c,'enable',id='writer',rule=rid)
        fields=dict(id='writer',authorized=True)
        meta=dict(rule=rid,environment=dict(engine='原版'))
        write(self.c,'conditions',**fields,**meta)
        ok=dict(date=self.today.isoformat(),proof='最初凭据',source='live',passed=True,
                version=self.c.request('inspect',dict(id='writer'))['target']['head'])
        write(self.c,'recheck',**fields,**meta,**ok)
        write(self.c,'conditions',**fields,environment=dict(engine='新版'))
        with self.assertRaises(Block):
            write(self.c,'recheck',**fields,**meta,**ok)
        meta['environment']['engine']='新版'
        with self.assertRaises(Block):
            write(self.c,'recheck',**fields,**meta,**ok)
        self.assertEqual(call(self.c)['output'],'甲\n乙')

    def test_K32_interaction_cannot_erase_regression(self):
        items=[]
        for k in range(3):
            item=self.cost()
            for side in item.values():
                side['task']=sha('交互'+str(k))
            if k<2:
                item['before']['passed']=False
                item['before']['effort']['first_pass']=False
            else:
                item['after']['effort']['first_pass']=False
            items.append(item)
        q=self.c.request('user-cost',dict(id='writer',source='replay',authorized=True,pairs=items))['comparison']
        self.assertGreater(q['usage']['delta']['passed_count'],0)
        self.assertEqual(q['decision'],'block')


    def test_K33_revert_adoption_after_two_upgrades(self):
        receipts=[]
        for n in range(3):
            receipts.append(call(self.c,task='先前'+str(n))['receipt'])
            f=dict(receipts=receipts[-1:],note='只保留首行',step='检查',stage='用户认可',
                   cause='缺失',key='format',value='brief')
            rid=write(self.c,'norm-feedback',authorized=True,facts=j.FACT,feedback=f)['rule']
        case(self.c)
        case(self.c,family='对照',area=B,input='乙\n丙',expect={'output':'乙\n丙'})
        first=write(self.c,'norm-adopt',id='writer',file='入口',rule=rid)
        for n in (2,3):
            updated=write(self.c,'upgrade',id='writer',author=f'v{n}',previous=f'v{n-1}',base={})
        self.assertEqual(call(self.c)['output'],'甲')
        self.main.write_text(self.main.read_text()+'- 人工补充。\n')
        p=dict(id='writer',change=first['change'])
        q=self.c.request('norm-undo',p)
        self.assertEqual(q['details']['original_version'],first['version'])
        self.assertEqual(q['details']['current_version'],updated['version'])
        write(self.c,'norm-undo',**p)
        self.assertEqual(self.main.read_text(),'- 人工补充。\n')
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        self.assertEqual(self.c.request('history',dict(id='writer'))['items'][0]['author'],'v3')
