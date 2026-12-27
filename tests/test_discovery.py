"""G 组。原生宿主和用量为离线夹具，文件、数据库与回调实际执行。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import date,timedelta
from unittest.mock import patch

from skillevo.agents import Client, MeteredText
from skillevo.core import Block,sha
from skillevo import discovery
from test_agents import enroll,write,case,A,B

BODY="""---
name: grid
description: 编排移动内容
---
## 紧凑分栏
适用：手机 表格 | 小屏 表格
排除：打印、海报
收益：减少横向滚动
依赖：排版器
权限：样式读取

## 图表
用于：统计 图表
收益：比较趋势
"""
TITLE='紧凑分栏'
GROUP='窄屏阅读'
GOAL='让手机端表格看得清'
ROOT=Path(__file__).resolve().parents[1]


def setup_skill(client,path,i='grid',body=BODY,**options):
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_text(body.replace('name: grid','name: '+i),encoding='utf8')
    client.manuals[i]=path
    enroll(client,i,**dict(dict(kind='skill',tools=['compact']),**options))
    return write(client,'catalog',id=i)


def query(stamp,task='work',use='optional',i='grid'):
    b=dict(id=i,title=TITLE,group=GROUP,stamp=stamp,tool='compact',use=use,risk='local',
           permitted=True,granted=['样式读取'],available=['排版器'],named_only=False)
    return dict(area=A,task=task,goal=GOAL,interactive=True,can_call=True,bindings=[b],
                native=dict(status='gap',selected=[i],host='demo-1',source='replay'))


def paired(conditions,n=3,**overrides):
    rows=[]
    for j in range(n):
        a=dict(task=sha(['independent',j]),conditions=conditions,passed=False,elapsed_ms=20,
               input_tokens=10,output_tokens=10,missed=1,wasted=0,false_offers=0,prompts=0,questions=0)
        b=dict(a,passed=True,elapsed_ms=22,missed=0)
        b.update(overrides)
        rows.append(dict(before=a,after=b))
    return rows


def assessment(c,q,group=GROUP,**kw):
    body=dict(query=q,group=group,cause='反复漏用',authorized=True)
    binding=c.request('assess-feature',body)['conditions']
    return dict(body,pairs=paired(binding,**kw))


def qualify(c,q,**kw):
    return write(c,'assess-feature',**assessment(c,q,**kw))


def local(data,context=None):
    return MeteredText(data.replace(' | ','\n'),0,0)


class Discovery(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name).resolve()
        self.today=date(2026,12,27)
        self.home=self.root/'private'
        self.c=Client(self.home,'甲','示例',today=lambda:self.today)
        self.path=self.root/'grid'/'SKILL.md'
        self.doc=setup_skill(self.c,self.path)
        self.q=query(self.doc['stamp'])
        self.b=self.q['bindings'][0]
        self.native=self.q['native']
        self.handlers={('grid','compact'):local}

    def ask(self,**kw):
        return write(self.c,'discover',**dict(self.q,**kw))

    def respond(self,accept=True):
        return write(self.c,'respond',task=self.q['task'],answers={GROUP:accept})

    def run_one(self,**kw):
        return self.c.dispatch(self.q,GROUP,'一 | 二',self.handlers,**kw)

    def recap(self,**kw):
        return self.c.request('recap',dict(query=dict(self.q,phase='end'),**kw))

    def verify(self,**kw):
        p=dict(task=self.q['task'],group=GROUP,effective=True,reaction='认可',cause='缺失',
               note='提前给出窄屏阅读选项')
        return write(self.c,'verify-feature',**dict(p,**kw))

    def test_G01_native_first_no_io(self):
        with patch.object(self.c.vault,'open',side_effect=AssertionError), \
             patch.object(discovery,'_file',side_effect=AssertionError):
            for state in ('unknown','satisfied'):
                result=self.ask(native=dict(status=state))
                self.assertEqual((result['ready'],result['offers'],result['questions']),([],[],0))
            self.assertEqual(self.c.request('discover',{})['status'],'native')

    def test_G02_not_named_real_callback(self):
        self.assertNotIn(TITLE,self.q['goal'])
        self.assertFalse(self.ask()['offers'])
        qualify(self.c,self.q)
        preview=self.c.request('discover',self.q)
        self.assertFalse(preview['applied'])
        self.assertFalse(self.recap()['items'])
        got=self.ask()
        self.assertEqual(got['offers'],[dict(id='grid',group=GROUP,title=TITLE,benefit='减少横向滚动')])
        self.assertEqual((got['prompts'],got['questions'],got['executed']),(1,1,False))
        self.assertEqual(self.recap()['items'][0]['status'],'offered')
        self.assertRaises(Block,self.run_one)
        self.respond()
        self.assertEqual(self.recap()['items'][0]['status'],'selected')
        result=self.run_one(capture=True)
        self.assertEqual((result['output'],result['tokens']),('一\n二',0))
        self.assertEqual(self.recap()['items'][0]['status'],'executed')
        self.assertRaises(Block,self.run_one)
        self.assertEqual(self.verify()['status'],'verified')
        self.assertRaises(Block,self.verify)

    def test_G03_irrelevant_unclear_negative_excluded(self):
        qualify(self.c,self.q)
        for goal in ('手机','看看表格','让平板更好用','也许需要手机上的表格','不要改手机表格',
                     '手机表格打印','做手机表格海报','手机表格是否可以调整？'):
            self.assertFalse(self.ask(goal=goal)['offers'],goal)
        self.assertFalse(self.ask(flags=['打印'])['found'])
        self.assertFalse(self.ask(area=B)['found'])
        self.assertFalse(self.ask(bindings=[])['offers'])
        self.assertTrue(self.ask(phase='during')['offers'])

    def test_G04_native_covered_and_declined(self):
        qualify(self.c,self.q)
        for k in ('covered','declined'):
            self.assertFalse(self.ask(task='native',native=dict(self.native,**{k:[GROUP]}))['offers'])
        self.assertFalse(self.ask(task='native')['offers'])
        self.assertTrue(self.ask()['offers'])
        self.respond(False)
        self.assertFalse(self.ask(phase='during')['questions'])
        self.assertRaises(Block,self.respond)
        self.assertRaises(Block,self.run_one)
        self.assertTrue(self.ask(task='next')['offers'])
        self.assertFalse(self.ask(task='next')['offers'])
        self.assertEqual(self.c.request('cadence')['pending'],0)
        self.assertFalse(self.c.request('inspect',dict(id='grid'))['rules'])

    def test_G05_necessary_low_risk_only(self):
        self.b['use']='required'
        qualify(self.c,self.q)
        answer=self.ask()
        self.assertTrue(answer['ready'])
        self.assertEqual((answer['prompts'],answer['questions']),(0,0))
        self.assertFalse(answer['executed'])
        self.assertTrue(self.run_one()['executed'])
        self.assertRaises(Block,self.verify)
        for risk in ('paid','external','sensitive'):
            self.b['risk']=risk
            r=self.ask(task='other')
            self.assertFalse(r['ready'])
            self.assertEqual(r['found'][0]['status'],'review_required')

    def test_G06_permissions_missing_or_changed(self):
        qualify(self.c,self.q)
        for patching in (dict(permitted=False),dict(granted=[]),dict(available=[]),dict(tool='unbound')):
            self.assertFalse(self.ask(bindings=[dict(self.b,**patching)])['offers'])
        self.assertFalse(self.ask(mandatory=True)['offers'])
        self.assertFalse(self.ask(can_call=False)['offers'])
        self.assertFalse(self.ask(interactive=False)['offers'])
        self.assertTrue(self.ask()['offers'])
        self.respond()
        self.b['granted']=[]
        self.assertRaises(Block,self.run_one)
        self.b['granted']=['样式读取']
        self.native['covered']=[GROUP]
        self.assertRaises(Block,self.run_one)
        del self.native['covered']
        write(self.c,'configure',id='grid',mode='observe')
        self.assertRaises(Block,self.run_one)
        self.assertFalse(self.ask(task='other')['found'])

    def test_G07_named_only(self):
        self.b['named_only']=True
        self.assertFalse(self.ask()['found'])
        self.native['named']=['grid']
        qualify(self.c,self.q)
        self.assertTrue(self.ask()['offers'])
        self.native['named']=[]
        self.respond()
        self.assertRaises(Block,self.run_one)
        self.path.write_text(BODY.replace('description:', 'disable-model-invocation: true\ndescription:'),encoding='utf8')
        self.b['named_only']=False
        self.assertFalse(self.ask(task='tmp')['found'])

    def test_G08_native_scope_and_duplicate(self):
        c=self.c
        second=setup_skill(c,self.root/'other'/'SKILL.md','other')
        extra=query(second['stamp'],i='other')
        qualify(c,extra)
        qualify(c,self.q)
        self.q['bindings']+=extra['bindings']
        # 未经原生选择的同领域技能，其文档不应参与本轮。
        real=discovery._file
        with patch.object(discovery,'_file',wraps=real) as check:
            self.assertEqual(len(self.ask()['offers']),1)
            self.assertEqual(check.call_count,2)
            self.assertTrue(all(args.args[0]==self.path for args in check.call_args_list))
        self.native['selected'].append('other')
        self.assertFalse(self.ask()['offers'])
        self.assertEqual(len(self.ask(task='again')['offers']),1)

    def test_G09_refresh_change_uninstall(self):
        qualify(self.c,self.q)
        self.assertTrue(self.ask()['offers'])
        self.respond()
        self.path.write_text(BODY.replace(TITLE,'新排版'),encoding='utf8')
        self.assertRaises(Block,self.run_one)
        hits=self.ask(task='new')['found']
        self.assertEqual([item['title'] for item in hits],['新排版'])
        self.assertFalse(self.ask(task='new')['offers'])
        self.path.unlink()
        self.assertFalse(self.ask(task='next')['found'])
        self.path.write_text(BODY,encoding='utf8')
        self.assertFalse(self.ask(task='new')['found'])
        self.assertNotEqual(write(self.c,'catalog',id='grid')['stamp'],self.doc['stamp'])

    def test_G10_no_scripts_or_body_retention(self):
        fence=chr(96)*3
        body=BODY+'\n'+fence+'sh\n## 虚构\n适用：手机 表格\n'+fence+'\n私密无关正文\n'
        self.path.write_text(body,encoding='utf8')
        script=self.path.parent/'plugin.py'
        script.write_text('raise AssertionError',encoding='utf8')
        with patch('subprocess.run',side_effect=AssertionError):
            doc=write(self.c,'catalog',id='grid')
        self.assertEqual(len(doc['items']),2)
        self.assertNotIn('私密无关',json.dumps(doc,ensure_ascii=False))
        self.assertNotIn('私密无关'.encode(),self.c.vault.file.read_bytes())
        self.assertEqual(script.read_text(encoding='utf8'),'raise AssertionError')
        self.assertEqual(body,self.path.read_text(encoding='utf8'))
        self.c.manuals['grid']=script
        self.assertEqual(write(self.c,'catalog',id='grid')['status'],'unavailable')

    def test_G11_index_cache_and_tamper(self):
        qualify(self.c,self.q)
        with patch.object(discovery,'parse',wraps=discovery.parse) as parse:
            self.ask()
            self.ask()
            self.assertEqual(parse.call_count,0)
            st=self.path.stat()
            self.path.write_text(BODY.replace('紧凑分栏','全新规则'),encoding='utf8')
            os.utime(self.path,ns=(st.st_atime_ns,st.st_mtime_ns))
            self.assertFalse(self.ask(task='before-dispatch')['offers'])
            self.respond()
            self.assertRaises(Block,self.run_one)
            self.assertGreaterEqual(parse.call_count,1)
            self.assertFalse(self.ask(task='new')['offers'])

    def test_G12_origin_attribution_and_missing_evidence(self):
        qualify(self.c,self.q)
        data=assessment(self.c,self.q)
        for reason in discovery.REDIRECT:
            row=write(self.c,'assess-feature',**dict(data,cause=reason))
            self.assertEqual(row['status'],'native')
            self.assertFalse(self.ask()['offers'])
        self.assertRaises(Block,self.c.request,'assess-feature',dict(data,authorized=False))
        self.assertEqual(qualify(self.c,self.q,n=2)['status'],'native')
        self.assertEqual(qualify(self.c,self.q,output_tokens=None)['status'],'native')
        self.assertEqual(qualify(self.c,self.q,missed=1)['status'],'native')
        self.assertFalse(self.ask()['offers'])

    def test_G13_same_conditions_only(self):
        data=assessment(self.c,self.q)
        data['pairs'][0]['after']['conditions']=sha('different')
        self.assertRaises(Block,self.c.request,'assess-feature',data)
        data=assessment(self.c,self.q)
        data['pairs'][0]=data['pairs'][1]
        self.assertRaises(Block,self.c.request,'assess-feature',data)
        qualify(self.c,self.q)
        self.assertFalse(self.ask(native=dict(self.native,source='live'))['offers'])
        self.assertFalse(self.ask(native=dict(self.native,host='demo-2'))['offers'])
        self.assertFalse(self.ask(flags=['例外'])['offers'])

    def test_G14_over_cost_review_and_regression(self):
        for field,value in (('wasted',1),('false_offers',1),('questions',2),('prompts',2),
                            ('elapsed_ms',120001),('output_tokens',65537)):
            self.assertEqual(qualify(self.c,self.q,**{field:value})['status'],'blocked')
        data=assessment(self.c,self.q,n=4)
        data['pairs'][-1]['before']['passed']=True
        data['pairs'][-1]['after']['passed']=False
        self.assertEqual(write(self.c,'assess-feature',**data)['status'],'blocked')
        data=assessment(self.c,self.q,output_tokens=100)
        result=write(self.c,'assess-feature',**data)
        self.assertEqual(result['status'],'review')
        self.assertFalse(self.ask()['offers'])
        data['review_digest']=result['review_digest']
        self.assertEqual(write(self.c,'assess-feature',**data)['status'],'accepted')
        self.assertTrue(self.ask()['offers'])
        self.respond()
        write(self.c,'budget',id='grid',limits={'max_tokens':5})
        self.assertRaises(Block,self.run_one)

    def test_G15_silence_failure_and_unmetered(self):
        for k,options,status in (
            ('silent',dict(reaction='未表态'),'within'),
            ('one-off',dict(note='这次把标题缩小一点'),'within'),
            ('failed',dict(effective=False),'within'),
            ('missing',{},'unknown'),('over',{},'over')):
            self.q['task']=k
            qualify(self.c,self.q)
            self.ask()
            self.respond()
            self.handlers[('grid','compact')]=(
                (lambda v:v) if k=='missing' else (lambda v:MeteredText(v,70000,10)) if k=='over' else local)
            self.run_one(capture=True)
            result=self.verify(**options)
            self.assertEqual(result['cost'],status)
            self.assertIn((result['learning'] or {}).get('status'),(None,'ignored'))
            self.assertEqual(self.c.request('cadence')['pending'],0)
            if k in ('failed','missing','over'):
                self.assertFalse(self.ask(task='fresh')['offers'])

    def test_G16_learning_gate_timing_and_pause(self):
        self.b['use']='later'
        qualify(self.c,self.q)
        self.assertFalse(self.ask()['offers'])
        self.q['phase']='during'
        for j in range(1,4):
            self.q['task']='task'+str(j)
            self.ask()
            self.respond()
            self.run_one(capture=True)
            result=self.verify()['learning']
            self.assertEqual(result['tasks'],j)
            self.assertEqual(result['status'],'pending' if j<3 else 'candidate')
        self.q.update(phase='start',task='review')
        self.assertFalse(self.ask()['offers'])
        rule=result['rule']
        bad=case(self.c,'grid','反向检查',expect=dict(earlier=''))
        self.assertEqual(self.c.request('enable',dict(id='grid',rule=rule))['status'],'blocked')
        write(self.c,'retire',id='grid',case=bad['case'],reason='修正预期后重测')
        case(self.c,'grid','独立场景',expect=dict(earlier=GROUP,tool='',confirm=False))
        result=write(self.c,'enable',id='grid',rule=rule)
        self.assertEqual(result['test']['comparison']['delta']['passed_count'],1)
        self.assertFalse(self.ask()['offers'])
        self.b['stamp']=write(self.c,'catalog',id='grid')['stamp']
        qualify(self.c,self.q)
        self.assertTrue(self.ask()['offers'])
        self.assertFalse(self.c.request('plan',dict(id='grid',area=A))['policy']['tool'])
        write(self.c,'pause',id='grid',rule=rule)
        self.b['stamp']=write(self.c,'catalog',id='grid')['stamp']
        qualify(self.c,self.q)
        self.assertFalse(self.ask(task='paused')['offers'])
        self.assertTrue(self.ask(task='paused',phase='during')['offers'])

    def test_G17_recap_actual_evidence_only(self):
        self.b['use']='later'
        qualify(self.c,self.q)
        self.assertFalse(self.ask()['offers'])
        self.assertFalse(self.recap()['possible_misses'])
        r=self.c.invoke('grid','work',A,'',local,capture=True)
        summary=self.recap(receipt=r['receipt'])
        self.assertEqual([m['group'] for m in summary['possible_misses']],[GROUP])
        self.assertFalse(summary['executed'])
        self.assertFalse(summary['questions'])
        self.assertEqual(self.c.request('cadence')['pending'],0)
        r=self.c.invoke('grid','work',A,'正常',local,capture=True)
        self.assertFalse(self.recap(receipt=r['receipt'])['possible_misses'])
        self.q.update(task='unrelated')
        self.assertRaises(Block,self.recap,receipt=r['receipt'])

    def test_G18_age_partition_and_no_backup_content(self):
        qualify(self.c,self.q)
        self.ask()
        self.respond()
        self.run_one(capture=True)
        for user,project in [('乙','示例'),('甲','其他')]:
            c=Client(self.home,user,project,manuals=self.c.manuals)
            self.assertFalse(c.request('discover',self.q)['found'])
            self.assertRaises(Block,c.dispatch,self.q,GROUP,'',self.handlers)
        for key in ('feature_gate','manual','opportunity'):
            self.assertNotIn(key,self.c.vault.snapshot()['items'])
        raw=self.c.vault.file.read_bytes()
        for fragment in (GOAL,'一 | 二',str(self.path)):
            self.assertNotIn(fragment.encode(),raw)
        self.today+=timedelta(days=3)
        self.assertRaises(Block,self.verify)
        write(self.c,'organize')
        self.assertRaises(Block,self.ask)
        with self.c.vault.open() as db:
            self.assertFalse(list(db.rows('opportunity')))

    def test_G19_same_task_multi_choice_and_failure(self):
        body=BODY+'\n## 保留首列\n适用于手机端表格，可减少来回查找。\n'
        self.path.write_text(body,encoding='utf8')
        self.b['stamp']=write(self.c,'catalog',id='grid')['stamp']
        self.q['bindings'].append(dict(self.b,title='保留首列',group='首列'))
        qualify(self.c,self.q)
        qualify(self.c,self.q,group='首列')
        r=self.ask()
        self.assertEqual((len(r['offers']),r['questions']),(2,1))
        write(self.c,'respond',task='work',answers={GROUP:True,'首列':False})
        calls=[]
        def broken(data):
            calls.append(1)
            raise RuntimeError
        self.handlers[('grid','compact')]=broken
        self.assertRaises(RuntimeError,self.run_one)
        self.assertRaises(Block,self.run_one)
        self.assertEqual(len(calls),1)
        self.assertFalse(self.ask()['questions'])
        self.assertFalse(self.c.request('cadence')['pending'])

    def test_G20_unindex_upgrade_and_authority(self):
        qualify(self.c,self.q)
        self.ask()
        self.respond()
        write(self.c,'unindex',id='grid')
        self.assertFalse(self.ask(task='before')['found'])
        self.assertRaises(Block,self.run_one)
        stamp=write(self.c,'catalog',id='grid')['stamp']
        self.assertNotEqual(stamp,self.b['stamp'])
        self.b['stamp']=stamp
        qualify(self.c,self.q)
        self.assertTrue(self.ask(task='after')['offers'])
        case(self.c,'grid','原策略保留',expect=dict(tool='',confirm=False))
        write(self.c,'upgrade',id='grid',previous='v1',author='v2',base={})
        self.assertFalse(self.ask(task='v2')['offers'])
        self.assertRaises(Block,self.run_one)
        r=self.c.invoke('grid','manual',A,'内容',local,capture=True)
        self.assertRaises(Block,self.c.request,'feedback',dict(receipts=[r['receipt']],step='检查',
            key='earlier',value='compact',stage='用户认可',cause='缺失',note='提前给出窄屏阅读选项'))

    def test_G21_cli_no_hidden_invocation(self):
        def send(action,p,digest=None):
            cmd=[sys.executable,'-B','-X','utf8',str(ROOT/'run.py'),'agent',action,'--user','甲','--project','示例',
                 '--home',str(self.home),'--manual','grid',str(self.path),'--json']
            if digest:
                cmd+=['--digest',digest,'--apply']
            result=subprocess.run(cmd,input=json.dumps(p,ensure_ascii=False).encode(),
                                  capture_output=True,timeout=20,cwd=self.root)
            self.assertEqual(result.returncode,0,result.stdout.decode(errors='replace'))
            return json.loads(result.stdout)['items'][0]
        self.assertEqual(send('catalog',dict(id='grid'))['stamp'],self.b['stamp'])
        qualify(self.c,self.q)
        preview=send('discover',self.q)
        result=send('discover',self.q,preview['digest'])
        self.assertFalse(result['executed'])
        self.assertTrue(result['offers'])
        self.assertFalse(send('discover',self.q)['offers'])


    def test_G22_host_finish_only_once(self):
        qualify(self.c,self.q)
        self.ask()
        data=dict(id='grid',area=A,task='work',step='检查',role='辅',executed=True,success=True,
             snapshot=self.c.request('plan',dict(id='grid',area=A))['snapshot'],
             feature=dict(query=self.q,group=GROUP,tool='compact',elapsed_ms=12,input_tokens=1,output_tokens=2))
        self.assertRaises(Block,self.c.request,'finish',data)
        self.respond()
        for patching in (dict(task='elsewhere'),dict(executed=False),
                         dict(feature=dict(data['feature'],tool='wrong')),
                         dict(feature=dict(data['feature'],output_tokens=True))):
            self.assertRaises(Block,self.c.request,'finish',dict(data,**patching))
        self.assertIn('receipt',write(self.c,'finish',**data))
        self.assertRaises(Block,self.c.request,'finish',data)
        self.assertRaises(Block,self.run_one)
        self.assertEqual(self.recap()['items'][0]['tokens'],3)
        self.assertEqual(self.verify()['learning']['tasks'],1)

    def test_G23_no_bypass_on_unsupported_or_untrusted_docs(self):
        self.assertRaises(Block,enroll,self.c,'wrong',kind='skill',base={'earlier':GROUP})
        self.assertRaises(Block,self.c.request,'upgrade',dict(id='grid',previous='v1',author='v2',
                                                               base={'earlier':GROUP}))
        restricted=BODY.replace('减少横向滚动','减少横向滚动\n需联网发送')
        for body in (restricted,BODY.replace('收益：减少横向滚动',''),BODY.replace('依赖：排版器','权限：'),
                     BODY+'\n## 紧凑分栏\n适用：手机 表格',BODY.replace('name: grid','name: fake')):
            self.path.write_text(body,encoding='utf8')
            doc=write(self.c,'catalog',id='grid')
            self.b['stamp']=doc.get('stamp','')
            self.assertFalse(self.ask()['offers'])
            self.assertRaises(Block,assessment,self.c,self.q)

    def test_G24_no_resurrection_after_change_or_unbind(self):
        qualify(self.c,self.q)
        self.ask()
        self.respond()
        self.run_one(capture=True)
        self.path.write_text(BODY.replace('收益','效果'),encoding='utf8')
        self.assertRaises(Block,self.verify)
        write(self.c,'unindex',id='grid')
        self.assertRaises(Block,self.verify)
        self.assertFalse(self.c.request('cadence')['pending'])
        self.assertRaises(Block,self.c.request,'catalog',dict(id='grid',path=str(self.path)))

    def test_G25_insufficient_gain_and_earlier_recheck(self):
        data=assessment(self.c,self.q)
        for row in data['pairs']:
            row['before']['passed']=True
        self.assertEqual(write(self.c,'assess-feature',**data)['status'],'native')
        self.assertFalse(self.ask()['offers'])
        qualify(self.c,self.q)
        self.ask()
        self.respond()
        self.assertRaises(Block,self.c.dispatch,dict(self.q,goal='打印手机表格'),GROUP,'',self.handlers)
        self.assertRaises(Block,self.c.dispatch,self.q,GROUP,'',{})
        self.assertTrue(self.run_one()['executed'])

    def test_G26_markdown_and_chinese_output(self):
        from skillevo.agent_cli import display
        body=BODY.replace('## 紧凑分栏','- **紧凑分栏**').replace('适用：手机 表格 | 小屏 表格','  适用于手机端表格')
        self.path.write_text(body,encoding='utf8')
        self.b['stamp']=write(self.c,'catalog',id='grid')['stamp']
        report=qualify(self.c,self.q)
        self.assertIn('隔离回放',display(report)['对照摘要'])
        self.assertEqual(display(self.ask())['可选建议'][0]['功能'],TITLE)
        self.assertIn('已拒绝',display(self.respond(False))['清单'].values())
