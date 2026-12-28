"""J 组，规范提案与真实的临时文件。审批、宿主和用户均为合成数据。"""
from datetime import date,timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from sesas.core import Block,sha
from sesas.agents import Client
from sesas.standards import Library,Source,suggest
from sesas import standard_changes as sc
from test_agents import A,B,call,case,enroll,teach,write
from test_cost import pair

APP=Path(__file__).resolve().parents[1]
FIRST='- 开发完成后必须进行验收，仅讨论方案时除外。'
COPY='- 完成开发后务必执行验收，仅讨论方案时除外。'
LOCK='- 全局安全规则，未经确认禁止付款。'
PLAN=dict(id='writer',file='入口',others=['专项'])
FACT=dict(available=True,executed=True,verified=True)
SAMPLE='明明规定开发完必须验收，为什么还没验收？'


class Standards(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.home=self.root/'库'
        self.main=self.root/'AGENTS.md'
        self.other=self.root/'校验.md'
        self.today=date(2026,12,28)
        self.c=self.client()
        self.before=enroll(self.c,areas=[A,B])['version']

    def client(self,scope='project',other='project',scene='*',access=True):
        lib=Library('甲','项目',{'入口':Source(self.main,scope,scene,access),
                                '专项':Source(self.other,other,scene,access)})
        return Client(self.home,'甲','项目',today=lambda:self.today,standards=lib)

    def baseline(self):
        case(self.c,family='交付保持原行为',expect={'output':'甲\n乙'})
        case(self.c,family='其他场景保持原行为',area=B,input='一\n二',expect={'output':'一\n二'})

    def existing(self):
        self.baseline()
        self.main.write_bytes((FIRST+'\r\n'+LOCK+'\r\n').encode('utf-8-sig'))
        self.other.write_bytes((COPY+'\n- 导出前保留表头。\n').encode())

    def feed(self,task,note='检查时仅保留首行',**data):
        facts=data.pop('facts',FACT)
        f=dict(receipts=[call(self.c,task=task)['receipt']],note=note,cause='缺失',
               key='format',value='brief',stage='用户认可',step='检查')
        f.update(data)
        return write(self.c,'norm-feedback',feedback=f,facts=facts,authorized=True)

    def proposal(self,controls=True,**options):
        for n in range(3):
            r=self.feed('独立'+str(n),**options)
        case(self.c)
        if controls:
            case(self.c,family='对照',area=B,input='一\n二',expect={'output':'一\n二'})
        return dict(id='writer',file='入口',rule=r['rule'])

    def adopt(self):
        return write(self.c,'norm-adopt',**self.proposal())

    def test_J01_empty_and_next_task(self):
        self.assertFalse(self.main.exists())
        p=self.proposal()
        q=self.c.request('norm-adopt',p)
        self.assertIn('〔规范 ',q['diffs']['入口'])
        self.assertFalse(self.main.exists())
        self.assertEqual(call(self.c,capture=False)['output'],'甲\n乙')
        self.c.request('norm-adopt',p,apply=True,digest=q['digest'])
        self.assertEqual(call(self.client(),task='新任务')['output'],'甲')
        self.assertEqual(call(self.c,a=B)['output'],'甲\n乙')
        self.assertEqual(self.c.request('norm-candidates',dict(id='writer'))['items'],[])
        self.assertEqual(call(Client(self.home,'甲','项目'))['output'],'甲\n乙')

    def test_J02_simple_private_rule_and_undo(self):
        self.main.write_bytes('请用中文。'.encode('utf-8-sig'))
        prior=self.main.read_bytes()
        q=self.adopt()
        self.assertTrue(self.main.read_bytes().startswith(prior))
        write(self.c,'norm-undo',id='writer',change=q['change'])
        self.assertEqual(self.main.read_bytes(),prior)
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        with self.assertRaises(Block):
            write(self.c,'norm-undo',id='writer',change=q['change'])

    def test_J03_execution_gap(self):
        self.main.write_text(FIRST)
        def why(**facts):
            return self.c.request('norm-diagnose',dict(scene='交付',query=SAMPLE,**facts))['reason']
        self.assertEqual(why(entry='native',loaded=True),'查阅情况未知')
        self.assertEqual(why(entry='reference',read=False),'补读并核对读取时机')
        self.assertEqual(why(read=True,timely=False),'补读并核对读取时机')
        self.assertEqual(why(read=True,planned=False),'补入执行步骤')
        self.assertEqual(why(read=True,executed=False),'补验收')
        self.assertEqual(why(read=True,executed=True),'补结果证据')
        self.assertEqual(why(read=True,**FACT),'已有规范已落实')
        self.assertEqual(self.feed('a',SAMPLE,facts=dict(read=True,executed=False))['reason'],'补验收')
        self.assertFalse(self.c.request('cadence')['pending'])

    def test_J04_other_causes_no_learning(self):
        for cause in ('环境','需求误读','表述不清','冲突','验收遗漏','未执行','待核'):
            self.assertEqual(self.feed('同一',cause=cause)['status'],'redirected')
        for note in ('这次试一下','只改这一版','先调整一下','不确定','明明规定开发完必须验收'):
            self.assertNotIn('rule',self.feed('同一',note))
        for stage in ('试用','讨论','选稿','验证有效'):
            self.assertNotIn('rule',self.feed('同一',stage=stage))
        self.assertFalse(self.c.request('cadence')['pending'])
        with self.assertRaises(Block):
            self.feed('未验证',facts={})

    def test_J05_roots_threshold_and_cadence(self):
        for _ in range(5):
            self.assertEqual(self.feed('同一任务')['tasks'],1)
        self.assertEqual(self.feed('第二')['status'],'pending')
        first=write(self.c,'norm-organize')
        self.assertTrue(first['weekly'] and first['monthly'])
        self.assertFalse(write(self.c,'norm-organize')['weekly'])
        self.assertEqual(self.feed('第三')['status'],'candidate')
        self.today+=timedelta(days=7)
        next_week=write(self.c,'norm-organize')
        self.assertTrue(next_week['monthly'] and next_week['weekly'])
        self.assertFalse(next_week['created'])
        self.assertFalse(self.main.exists())

    def test_J06_remember_not_publish(self):
        item=self.feed('一次','记住这次修复：检查时仅保留首行')
        self.assertEqual((item['tasks'],item['status']),(1,'candidate'))
        self.assertFalse(self.main.exists())
        q=self.c.request('norm-adopt',dict(id='writer',file='入口',rule=item['rule']))
        self.assertEqual(q['status'],'blocked')

    def test_J07_scopes(self):
        self.assertEqual(suggest('turn',20,True,True),'turn')
        self.assertEqual(suggest('project',100,True,True),'project')
        self.assertEqual(suggest('global',1,True,False),'global')
        self.assertEqual(suggest('global',1,False,True),'global')
        self.assertEqual(suggest('domain',6,False,False),'topic')
        self.assertEqual(suggest('skill',9,False,False),'skill')
        self.assertEqual(suggest('domain',1,False,False),'project')
        p=self.proposal()
        c=self.client(scope='global')
        with self.assertRaises(Block):
            c.request('norm-adopt',p)
        self.assertFalse(self.main.exists())

    def test_J08_authority_already_covers(self):
        self.main.write_text('- 检查时仅保留首行。')
        for n in range(5):
            self.assertEqual(self.feed('任务'+str(n))['status'],'redirected')
        self.assertFalse(self.c.request('cadence')['pending'])
        self.main.write_text('')
        p=self.proposal()
        self.main.write_text('- 汇总时先说结论。')
        self.assertEqual(self.c.request('norm-adopt',p)['status'],'unchanged')

    def test_J09_cache_scope_and_manual_replacement(self):
        self.existing()
        lib=Library('甲','项目',{'入口':Source(self.main,scene='交付'),'专项':Source(self.other,scene='绘图')})
        c=Client(self.home,'甲','项目',standards=lib)
        q=c.request('norm-lookup',dict(scene='交付'))
        ref=q['items'][0]['ref']
        self.assertEqual(q['reads'],1)
        self.assertEqual(c.request('norm-audit')['reads'],1)
        self.assertEqual(c.request('norm-audit')['reads'],0)
        old=self.main.stat()
        self.main.write_bytes(self.main.read_bytes().replace('必须'.encode(),'无需'.encode()))
        os.utime(self.main,ns=(old.st_atime_ns,old.st_mtime_ns))
        result=c.request('norm-lookup',dict(scene='交付',ref=ref))
        self.assertEqual((result['status'],result['reads']),('stale',1))
        self.assertFalse(c.request('norm-lookup',dict(scene='交付',query='导出前保留表头'))['items'])

    def test_J10_cross_file_compact_and_repeat(self):
        self.existing()
        before=self.main.read_bytes(),self.other.read_bytes()
        q=write(self.c,'norm-compact',**PLAN)
        self.assertEqual(q['impact']['after']['duplicates'],0)
        self.assertEqual(q['impact']['before']['duplicates'],1)
        self.assertEqual(q['diffs'].keys(),{'专项'})
        self.assertIn('AGENTS.md',self.other.read_text())
        self.assertEqual(before[0],self.main.read_bytes())
        self.assertIn('仅讨论方案时除外',self.main.read_text(encoding='utf-8-sig'))
        self.assertIn('保留表头',self.other.read_text())
        self.assertEqual(self.c.request('norm-compact',PLAN)['status'],'unchanged')
        write(self.c,'norm-undo',id='writer',change=q['change'])
        self.assertEqual(before,(self.main.read_bytes(),self.other.read_bytes()))

    def test_J11_conflicts_and_different_exceptions(self):
        self.main.write_text(FIRST+'\n- 开发后必须验收，预览除外。\n- 开发后无需验收。')
        self.assertEqual(self.c.request('norm-compact',PLAN)['status'],'unchanged')
        found={v['reason'] for v in self.c.request('norm-audit')['alerts']}
        self.assertTrue({'条件、强度或例外待核','冲突'}<=found)
        self.assertEqual(self.c.request('norm-diagnose',dict(query=SAMPLE,scene='交付'))['reason'],'核对冲突')

    def test_J12_protected_and_nested(self):
        for line in (LOCK,'- 必须验收。','- 开发后必须验收。','- 用户审批后验收。'):
            self.main.write_text(line+'\n'+line)
            self.assertEqual(self.client(scope='global').request('norm-compact',PLAN)['status'],'unchanged')
        self.main.write_text('## 安全与授权\n'+COPY+'\n'+FIRST)
        self.assertEqual(self.c.request('norm-compact',PLAN)['status'],'unchanged')
        self.main.write_text('## 新稿\n'+FIRST+'\n## 老稿\n'+COPY)
        self.assertEqual(self.c.request('norm-compact',PLAN)['status'],'unchanged')

    def test_J13_alerts_and_no_automatic_following(self):
        self.main.write_text('- 仅本项目适用。\n- 截至 2026-01-01。\n[专项](校验.md)\n[隐私](../外部.md)')
        c=self.client(scope='global')
        reasons={a['reason'] for a in c.request('norm-audit',dict(limit=12))['alerts']}
        self.assertTrue({'加载量过大','失效引用','引用未获核验','过时待核','适用范围错放'}<=reasons)
        self.other.write_text('[入口](AGENTS.md)')
        self.assertIn('循环引用',{a['reason'] for a in c.request('norm-audit')['alerts']})

    def test_J14_manual_changes_do_not_overwrite(self):
        self.existing()
        q=self.c.request('norm-compact',PLAN)
        self.main.write_text('新规定')
        with self.assertRaises(Block):
            self.c.request('norm-compact',PLAN,apply=True,digest=q['digest'])
        self.assertEqual(self.main.read_text(),'新规定')
        self.assertIn(COPY,self.other.read_text())

    def test_J15_read_only_and_unsupported_host(self):
        self.existing()
        c=self.client(access=False)
        q=c.request('norm-compact',PLAN)
        self.assertEqual(q['status'],'advisory')
        with self.assertRaises(Block):
            c.request('norm-compact',PLAN,apply=True,digest=q['digest'])
        self.assertEqual(c.request('norm-diagnose',dict(scene='开发',query=SAMPLE,entry='unsupported'))['reason'],'仅能提供建议')
        self.assertIn(COPY,self.other.read_text())

    def test_J16_separate_user_project_and_version(self):
        self.existing()
        q=self.c.request('norm-compact',PLAN)
        for user,project in [('乙','项目'),('甲','另一个')]:
            with self.assertRaises(Block):
                Client(self.home,user,project,standards=self.c.standards)
            other=Client(self.home,user,project)
            enroll(other)
            with self.assertRaises(Block):
                other.request('norm-compact',PLAN,apply=True,digest=q['digest'])
            self.assertFalse(other.request('inspect',dict(id='writer'))['rules'])
        with self.assertRaises(Block):
            self.c.request('norm-compact',PLAN,apply=True,digest='0'*64)
        self.assertIn(COPY,self.other.read_text())


    def test_J17_no_bypass_of_controls(self):
        p=self.proposal(False)
        with self.assertRaises(Block):
            self.c.request('norm-adopt',p)
        with self.assertRaises(Block):
            write(self.c,'enable',id='writer',rule=p['rule'])
        self.assertFalse(self.main.exists())
        case(self.c,family='负例',area=B,input='一\n二',expect={'output':'错'})
        self.assertEqual(self.c.request('norm-adopt',p)['status'],'blocked')

    def test_J18_reference_lost_and_revoked(self):
        q=self.adopt()
        rid=q['details']['rule']
        text=self.main.read_bytes()
        self.main.write_text('手改')
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        with self.assertRaises(Block):
            write(self.c,'norm-undo',id='writer',change=q['change'])
        self.main.write_bytes(text)
        write(self.c,'revoke',rule=rid,reason='误读更正')
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        self.assertIn('系统引用已失效',{x['reason'] for x in self.c.request('norm-audit')['alerts']})
        write(self.c,'norm-undo',id='writer',change=q['change'])
        self.assertFalse(self.main.exists())
        self.main.write_bytes(text)
        self.assertEqual(call(self.c)['output'],'甲\n乙')

    def test_J19_forget_then_no_old_restore(self):
        q=self.adopt()
        marker=self.main.read_bytes()
        rid=q['details']['rule']
        old=self.root/'旧.json'
        write(self.c,'backup',path=str(old))
        self.assertEqual(write(self.c,'norm-retire',id='writer',rule=rid,reason='遗忘')['affected'],['writer'])
        self.assertFalse(self.main.read_bytes())
        self.assertNotIn(rid,self.c.vault.snapshot()['items']['rule'])
        self.assertNotIn('检查时仅保留首行',json.dumps(self.c.vault.snapshot(),ensure_ascii=False))
        self.main.write_bytes(marker)
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        with self.assertRaises(Block):
            write(self.c,'norm-undo',id='writer',change=q['change'])
        other=Client(self.root/'新库','甲','项目')
        with self.assertRaises(Block):
            write(other,'restore',path=str(old),current=str(self.home))

    def split(self):
        self.baseline()
        self.main.write_bytes('- 交付前核对引用。\n- 导出前保留表头。\n- 校对时检查错别字。\n'.encode())
        return self.client(other='topic',scene='交付'),dict(id='writer',file='入口',target='专项',lines=[1,2,3])

    def test_J20_split_and_merge(self):
        c,p=self.split()
        before=self.main.read_bytes()
        q=write(c,'norm-move',**p)
        self.assertLess(q['impact']['after']['entry_bytes'],len(before))
        self.assertIn('开始前查阅',self.main.read_text())
        self.assertEqual(self.other.read_bytes(),before)
        merged=write(c,'norm-move',**dict(p,file='专项',target='入口'))
        self.assertEqual(self.main.read_bytes(),before)
        self.assertFalse(self.other.read_bytes())
        with self.assertRaises(Block):
            write(c,'norm-undo',id='writer',change=q['change'])
        write(c,'norm-undo',id='writer',change=merged['change'])
        write(c,'norm-undo',id='writer',change=q['change'])
        self.assertFalse(self.other.exists())
        self.assertEqual(self.main.read_bytes(),before)

    def test_J21_split_minimum_guarded_content(self):
        c,p=self.split()
        self.assertEqual(c.request('norm-move',dict(p,lines=[1]))['status'],'unchanged')
        self.main.write_text(FIRST+'\n'+COPY+'\n'+LOCK)
        with self.assertRaises(Block):
            c.request('norm-move',p)
        self.assertFalse(self.other.exists())

    def test_J22_partial_write_recovery(self):
        c,p=self.split()
        before=self.main.read_bytes()
        swap=sc._swap
        def fail(src,old,new):
            if src.path==self.other:
                raise OSError('模拟第二文件写入失败')
            swap(src,old,new)
        with patch.object(sc,'_swap',fail),self.assertRaises(OSError):
            write(c,'norm-move',**p)
        self.assertEqual(self.main.read_bytes(),before)
        self.assertFalse(self.other.exists())
        self.assertFalse(c.request('norm-history',dict(id='writer'))['items'])
        self.assertFalse(list(self.root.glob('.sesas-*')))

    def test_J23_revision_and_dependency_guard(self):
        self.existing()
        q=write(self.c,'norm-compact',**PLAN)
        self.main.write_text('作者停用了该要求')
        with self.assertRaises(Block):
            write(self.c,'norm-undo',id='writer',change=q['change'])
        self.main.write_text(FIRST)
        edit=write(self.c,'norm-revise',id='writer',file='入口',line=1)
        self.assertEqual(self.main.read_text(),'- 开发后必须验收，仅讨论方案时除外。')
        self.assertFalse(self.c.request('norm-lookup',dict(scene='交付',query='验收',flags=['仅讨论方案时']))['items'])
        self.assertTrue(self.c.request('norm-lookup',dict(scene='交付',query='验收'))['items'])
        write(self.c,'norm-undo',id='writer',change=edit['change'])
        self.assertEqual(self.main.read_text(),FIRST)

    def attach(self,p,*pairs):
        initial=self.c.request('norm-adopt',p)
        report=initial['test']['comparison']
        self.assertIsNone(report['usage'])
        self.assertEqual(report['model_calls'],0)
        self.assertGreater(report['after']['elapsed_ms'],0)
        write(self.c,'measure',id='writer',authorized=True,ticket=report['ticket'],pairs=list(pairs))
        return self.c.request('norm-adopt',p)

    def test_J24_cost_review(self):
        p=self.proposal()
        q=self.attach(p,pair())
        self.assertEqual(q['status'],'review')
        with self.assertRaises(Block):
            self.c.request('norm-adopt',p,apply=True,digest=q['digest'])
        self.assertFalse(self.main.exists())
        self.assertEqual(call(self.c,capture=False)['output'],'甲\n乙')
        result=q['test']['comparison']
        self.assertEqual(result['usage']['delta']['tokens'],800)
        write(self.c,'norm-adopt',**p,review_digest=result['review_digest'])
        self.assertEqual(call(self.c)['output'],'甲')

    def test_J25_cost_and_local_regression(self):
        p=self.proposal()
        q=self.attach(p,pair(),pair('二'),pair('三',first=True,last=False,tokens=70000))
        self.assertEqual(q['status'],'blocked')
        self.assertGreaterEqual(len(q['test']['comparison']['blockers']),2)
        with self.assertRaises(Block):
            write(self.c,'norm-adopt',**p,review_digest='0'*64)
        self.assertFalse(self.main.exists())

    def test_J26_backup_rebind_and_undo(self):
        q=self.adopt()
        path=self.root/'备份.json'
        write(self.c,'backup',path=str(path))
        other=Client(self.root/'新库','甲','项目',standards=self.c.standards)
        self.assertEqual(write(other,'restore',path=str(path),current=str(self.home))['status'],'observe')
        with self.assertRaises(Block):
            write(other,'norm-undo',id='writer',change=q['change'])
        write(other,'configure',id='writer',mode='review')
        self.assertEqual(call(other)['output'],'甲\n乙')
        write(other,'inherit',id='writer',rule=q['details']['rule'],**{'from':'writer'})
        self.assertEqual(call(other)['output'],'甲')
        write(other,'norm-undo',id='writer',change=q['change'])
        self.assertEqual(call(other)['output'],'甲\n乙')
        self.assertFalse(self.main.exists())

    def test_J27_cli(self):
        self.existing()
        def run(args,data):
            proc=subprocess.run([sys.executable,'-B','-X','utf8',str(APP/'run.py'),*args,'--json'],
                 input=json.dumps(data).encode(),capture_output=True,cwd=self.root,timeout=15,
                 creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.assertEqual(proc.returncode,0,proc.stdout.decode()+proc.stderr.decode())
            return json.loads(proc.stdout)['items'][0]
        opts=['agent','norm-compact','--home',str(self.home),'--user','甲','--project','项目',
              '--standard','入口','project','*',str(self.main),'--standard','专项','project','*',str(self.other)]
        self.assertEqual(run(opts,PLAN)['status'],'advisory')
        opts+=['--write-standard','专项']
        draft=run(opts,PLAN)
        self.assertTrue(run(opts+['--apply','--digest',draft['digest']],PLAN)['applied'])
        self.assertNotIn(COPY,self.other.read_text())
        result=run(['agent-demo','--offline','--standards'],{})
        self.assertEqual((result['tasks'],result['removed'],result['reason']),(3,1,'补验收'))

    def test_J28_domain_evidence(self):
        enroll(self.c,'second')
        t=dict(key='workflow',value=['dedupe'],scope='domain',generalizable=True)
        for n in range(6):
            actor='second' if n==5 else 'writer'
            f=dict(receipts=[call(self.c,actor,task='独立'+str(n))['receipt']],note='交付前去掉重复行',
                   cause='缺失',stage='用户认可',step='检查',**t)
            r=write(self.c,'norm-feedback',authorized=True,facts=FACT,feedback=f)
            self.assertEqual(r['status'],'pending' if n<5 else 'candidate')
        c=self.client(other='topic',scene='交付')
        item=c.request('norm-candidates',dict(id='writer'))['items'][0]
        self.assertEqual(item['scope'],'topic')
        self.assertIn('专项',item['files'])
        self.assertFalse(self.other.exists())

    def test_J29_followup_independent_replay(self):
        change=self.adopt()['change']
        def follow(*rows,source='replay'):
            return write(self.c,'norm-review',id='writer',change=change,authorized=True,
                         source=source,pairs=list(rows))['impact']
        a=pair(ms=9000,tokens=920)
        a['before'].update(rework=2,missed=1)
        a['after'].update(rework=0,missed=0)
        self.assertEqual(follow(a)['better'],1)
        self.assertEqual(follow(a)['tasks'],1)
        self.assertEqual(follow(pair('未知',ms=9000,tokens=900))['unknown'],1)
        self.assertEqual(follow(a,source='live')['tasks'],1)
        b=pair('另一项',ms=9000,tokens=920)
        b['before'].update(rework=0,missed=0)
        b['after'].update(rework=1,missed=0)
        self.assertEqual(follow(b)['decision'],'block')
        for task in ('独立1','摘要'):
            with self.assertRaises(Block):
                follow(pair(task))
        self.assertEqual(self.c.request('norm-history',dict(id='writer'))['items'][0]['impact']['replay']['tasks'],3)
        self.assertEqual(call(self.c)['output'],'甲')

    def test_J30_race_during_swap(self):
        self.existing()
        real=sc._install
        def race(temp,dest):
            dest.write_text('同时出现的人工修改')
            real(temp,dest)
        with patch.object(sc,'_install',race),self.assertRaises(Block):
            write(self.c,'norm-compact',**PLAN)
        self.assertEqual(self.other.read_text(),'同时出现的人工修改')
        self.assertIn(COPY,next(self.root.glob('.sesas-original-*')).read_text())
        self.assertFalse(self.c.request('norm-history',dict(id='writer'))['items'])

    def test_J31_no_regression_no_approval(self):
        self.main.write_text(FIRST+'\n'+COPY)
        p=dict(id='writer',file='入口')
        self.assertEqual(self.c.request('norm-compact',p)['status'],'blocked')
        with self.assertRaises(Block):
            write(self.c,'norm-compact',**p)
        self.assertIn(COPY,self.main.read_text())


    def test_J32_private_tail_is_not_a_backup(self):
        prior='# 其他事项\n项目笔记原文'
        self.main.write_text(prior)
        q=self.adopt()
        self.assertNotIn('项目笔记原文',json.dumps(self.c.vault.snapshot(),ensure_ascii=False))
        self.assertIn('# 按场景查阅',self.main.read_text())
        result=write(self.c,'norm-undo',id='writer',change=q['change'])
        self.assertEqual(self.main.read_text(),prior)
        self.assertLess(result['test']['comparison']['delta']['passed_count'],0)
        self.assertEqual(call(self.c)['output'],'甲\n乙')

    def test_J33_exception_case_required(self):
        p=self.proposal(**{'except':['明细']})
        with self.assertRaises(Block):
            self.c.request('norm-adopt',p)
        case(self.c,family='指定例外',input='明细\n全文',flags=['明细'],expect={'output':'明细\n全文'})
        write(self.c,'norm-adopt',**p)
        self.assertEqual(call(self.c,flags=['明细'])['output'],'甲\n乙')
        self.assertEqual(call(self.c,flags=[])['output'],'甲')

    def test_J34_author_upgrade_rollback_and_withdraw(self):
        q=self.adopt()
        marker=self.main.read_bytes()
        for n in (2,3):
            write(self.c,'upgrade',id='writer',base={},previous=f'v{n-1}',author=f'v{n}')
            self.assertEqual(call(self.c)['output'],'甲')
        with self.assertRaises(Block):
            write(self.c,'upgrade',id='writer',base=dict(format='list'),previous='v3',author='v4')
        write(self.c,'rollback',id='writer',to=q['version'])
        self.assertEqual(self.main.read_bytes(),marker)
        self.assertEqual(call(self.c)['output'],'甲')
        write(self.c,'norm-retire',id='writer',rule=q['details']['rule'],reason='撤回')
        self.main.write_bytes(marker)
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        self.assertNotEqual(self.c.request('rollback',dict(id='writer',to=q['version']))['status'],'accepted')
        self.assertEqual(call(self.c)['output'],'甲\n乙')

    def test_J35_inactive_or_unavailable(self):
        self.existing()
        write(self.c,'configure',id='writer',mode='observe')
        with self.assertRaises(Block):
            self.c.request('norm-compact',PLAN)
        write(self.c,'configure',id='writer',mode='suggest')
        q=self.c.request('norm-compact',PLAN)
        self.assertEqual(q['status'],'advisory')
        with self.assertRaises(Block):
            self.c.request('norm-compact',PLAN,apply=True,digest=q['digest'])
        self.assertIn(COPY,self.other.read_text())

    def test_J36_root_and_non_rule_context(self):
        for f in (Path('相对.md'),self.root/'不支持.py',self.root/'..'/'其他.md'):
            with self.assertRaises(Block):
                Source(f)
        with self.assertRaises(Block):
            Library('甲','项目',{'甲':Source(self.main),'乙':Source(self.main)})
        self.main.write_text('~~~text\n'+FIRST+'\n'+COPY+'\n~~~\n'+COPY+'\n'+FIRST+'\n条件请见下文。')
        self.assertEqual(self.c.request('norm-compact',PLAN)['status'],'unchanged')

    def test_J37_monthly_does_not_learn_again(self):
        self.existing()
        write(self.c,'organize')
        first=write(self.c,'norm-organize')['standards']
        self.assertEqual(first['month'],'2026-12')
        self.assertIn('同义重复',{v['reason'] for v in first['alerts']})
        with patch.object(self.c.standards,'load',side_effect=AssertionError('不重复扫描')):
            self.assertEqual(write(self.c,'norm-organize')['standards'],first)
        self.today+=timedelta(days=5)
        self.assertEqual(write(self.c,'norm-organize')['standards']['month'],'2027-01')
        self.assertIn(COPY,self.other.read_text())

    def test_J38_other_target_keeps_its_behavior(self):
        enroll(self.c,'peer')
        f=dict(receipts=[call(self.c,'peer')['receipt']],note='记住这次修改：交付时仅保留首行',
               cause='缺失',step='检查',stage='用户认可',key='format',value='brief',**{'except':['明细']})
        rid=write(self.c,'norm-feedback',feedback=f,facts=FACT,authorized=True)['rule']
        case(self.c,'peer')
        case(self.c,'peer',family='详单',input='详单\n内容',flags=['明细'],expect={'output':'详单\n内容'})
        write(self.c,'norm-adopt',id='peer',file='专项',rule=rid)
        q=self.adopt()
        write(self.c,'norm-undo',id='writer',change=q['change'])
        self.assertEqual(call(self.c)['output'],'甲\n乙')
        self.assertEqual(call(self.c,'peer')['output'],'甲')
        self.assertTrue(self.other.exists())

    def test_J39_complex_or_global_protection(self):
        self.main.write_text('# 必须执行\n- 交付前核对引用。\n- 交付前核对引用。')
        self.assertEqual(self.client(scope='global').request('norm-compact',PLAN)['status'],'unchanged')
        with self.assertRaises(Block):
            self.client(scope='global').request('norm-revise',dict(id='writer',file='入口',line=2))
        self.main.write_text('邮箱 private@example.org\n'+FIRST+'\n'+COPY)
        with self.assertRaises(Block):
            self.c.request('norm-compact',PLAN)
        self.assertNotIn('private@example.org',json.dumps(self.c.request('norm-audit')))

    def test_J40_approval_is_single_use(self):
        self.existing()
        q=self.c.request('norm-compact',PLAN)
        self.c.request('norm-compact',PLAN,apply=True,digest=q['digest'])
        with self.assertRaises(Block):
            self.c.request('norm-compact',PLAN,apply=True,digest=q['digest'])
        self.assertEqual(len(self.c.request('norm-history',dict(id='writer'))['items']),1)


    def test_J41_unrelated_task_does_not_touch_file(self):
        self.adopt()
        with patch.object(self.c.standards,'load',side_effect=AssertionError('无关场景不读取正文')):
            self.assertEqual(call(self.c,a=B,capture=False)['output'],'甲\n乙')
        self.main.write_text('仅此项目适用')
        self.assertEqual(call(self.c,a=A,capture=False)['output'],'甲\n乙')

    def test_J42_zero_benefit_is_quiet(self):
        for file in (self.main,self.other):
            file.write_text('- 验收。')
        q=self.c.request('norm-compact',PLAN)
        self.assertEqual(q['status'],'unchanged')
        self.assertNotIn('diffs',q)
        self.assertEqual(self.other.read_text(),'- 验收。')

    def test_J43_shared_just_enough(self):
        enroll(self.c,'reviewer',kind='skill')
        for n in range(5):
            actor='reviewer' if n%2 else 'writer'
            f=dict(receipts=[call(self.c,actor,task='合作'+str(n))['receipt']],note='交付时去掉重复行',
                   cause='缺失',stage='用户认可',step='检查',scope='domain',generalizable=True,
                   key='workflow',value=['dedupe'])
            r=write(self.c,'norm-feedback',authorized=True,facts=FACT,feedback=f)
            self.assertEqual(r['status'],'candidate' if n==4 else 'pending')
        c=self.client(other='topic',scene='交付')
        case(c,input='甲\n甲')
        case(c,family='原样',area=B,input='乙\n乙',expect={'output':'乙\n乙'})
        write(c,'norm-adopt',id='writer',file='专项',rule=r['rule'])
        self.assertEqual(call(c,payload='甲\n甲')['output'],'甲')
        self.assertEqual(call(c,'reviewer',payload='甲\n甲')['output'],'甲\n甲')

    def test_J44_project_and_early_scope(self):
        f=dict(receipts=[call(self.c)['receipt']],note='记住这次修改：去掉重复行',
               cause='缺失',stage='用户认可',step='检查',scope='global',generalizable=True,
               key='workflow',value=['dedupe'])
        write(self.c,'norm-feedback',authorized=True,facts=FACT,feedback=f)
        c=self.client(scope='global')
        def placement(**options):
            return c.request('norm-candidates',dict(id='writer',**options))['items'][0]['scope']
        self.assertEqual(placement(),'project')
        self.assertEqual(placement(early=True),'global')
        self.assertEqual(placement(important=True),'global')
        self.assertFalse(self.main.exists())

    def test_J45_live_prerequisites_and_terminal_review(self):
        q=self.adopt()
        p=dict(id='writer',change=q['change'],source='live',authorized=False,pairs=[pair()])
        with self.assertRaises(Block):
            write(self.c,'norm-review',**p)
        p['authorized']=True
        p['pairs'][0]['after']['conditions']=sha('不同条件')
        with self.assertRaises(Block):
            write(self.c,'norm-review',**p)
        p['pairs']=[pair()]
        write(self.c,'revoke',rule=q['details']['rule'],reason='撤回')
        with self.assertRaises(Block):
            write(self.c,'norm-review',**p)
