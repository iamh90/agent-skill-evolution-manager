"""日常信号与沉默用户。全部使用空资料库、合成片段以及真实本地执行器。"""
from datetime import date,timedelta
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from sesas.agents import Client, local_text
from sesas.core import Block,sha
from sesas.dialogue import receive
from sesas.preferences import demo
from sesas.signals import ARTICLE as A, PATTERNS, changes, instruction, chosen
from test_agents import write, enroll, case

BEFORE='声明：样稿\n首段\n正文'
AFTER='首段\n正文\n声明：样稿'
ROOT=Path(__file__).resolve().parents[1]


class Preferences(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name).resolve()
        self.home=self.root/'学习库'
        self.day=date(2026,12,28)
        self.c=self.fresh()
        self.base=enroll(self.c,areas=[A],share=False,receive=False)['version']
        self.grant()

    def fresh(self,user='甲',project='项目'):
        return Client(self.home,user,project,today=lambda:self.day)

    def grant(self):
        return write(self.c,'pref-grant',id='writer',sources=['批注','要求','手改','选择','流程','Codex'],
                     directory=str(self.root),area=A)

    def payload(self,n,**kw):
        p=dict(id='writer',text='你的声明加到最后。',source='批注',author='用户',cause='缺失',verified=True,
               history=False,before=BEFORE+str(n),after=AFTER.replace('正文','正文'+str(n)),comparable=True,
               artifact='稿件'+str(n))
        p.update(kw)
        rec=self.c.invoke('writer','任务'+str(n),A,p['before'] if p['source']=='手改' else p['after'],
                          local_text,capture=True,link=True,current=True)
        p['receipt']=rec['receipt']
        return p

    def signal(self,n,**kw):
        return write(self.c,'pref-signal',**self.payload(n,**kw))

    def items(self):
        return self.c.request('pref-list',{'id':'writer'})['items']

    def collect(self):
        return write(self.c,'pref-collect',id='writer')['items']

    def candidate(self):
        for i in range(3):
            row=self.signal(i)
        return row['rule']

    def checks(self):
        for exception in (False,True):
            case(self.c,area=A,family='例外组' if exception else '正文组',input=BEFORE,
                 flags=['强制披露'] if exception else [],expect=dict(output=BEFORE if exception else AFTER))

    def adopt(self):
        rid=self.candidate()
        self.checks()
        return rid,write(self.c,'pref-decide',id='writer',rule=rid,state='采用')['version']

    def output(self,**kw):
        return self.fresh().invoke('writer','独立题',A,BEFORE,local_text,**kw)['output']

    def test_P01_P02_spontaneous(self):
        r=self.signal(1)
        self.assertEqual((r['status'],r['tasks'],r['difference']['before']),('pending',1,'first'))
        self.assertIsNone(r['difference']['motive'])
        self.assertFalse(r['recognized'])
        self.assertEqual(self.output(),BEFORE)
        self.assertFalse(self.collect())

    def test_P03_paraphrases(self):
        variants=('声明放到最后面','正文写完再加免责声明','这些说明不要放在开头','先让读者看正文，声明放后面')
        votes=[self.signal(n,text=text,subject='notice') for n,text in enumerate(variants)]
        self.assertEqual(len({v['rule'] for v in votes}),1)
        self.assertEqual(votes[1]['status'],'pending')
        self.assertEqual(votes[2]['status'],'candidate')
        self.assertFalse(self.collect())
        self.assertIsNone(instruction(variants[2],A,subject='notice'))
        self.assertIsNone(instruction(variants[0],dict(A,scene='合同')))
        self.assertEqual(len({v[0] for v in PATTERNS.values()}),10)

    def test_P04_P09_root_and_artifact(self):
        for n in range(10):
            self.signal(n,artifact='一篇')
        self.assertEqual(self.items()[0]['tasks'],1)
        self.signal(0,artifact='另一别名')
        self.assertEqual(self.items()[0]['tasks'],1)
        for n in range(11,13):
            self.signal(n,before=BEFORE,after=AFTER)
        self.assertEqual(self.items()[0]['tasks'],3)

    def test_P05_P12_P15_filters(self):
        for n,msg in enumerate(('这次把声明放最后','先试试声明放最后','临时这样，声明放最后',
                                '假如声明放最后','是否声明放最后','把声明放最后吗','不要把声明放最后',
                                '这篇声明放最后','已经规定声明放最后')):
            self.assertNotIn('rule',self.signal(n,text=msg))
        for k,v in [('author','助手'),('verified',False),('cause','未执行'),('history',True),
                    ('independent_details',True),('comparable',False),('forced',True)]:
            self.assertNotIn('rule',self.signal(13,**{k:v}))
        self.assertFalse(self.items())

    def test_P06_S02_manual(self):
        args=dict(source='手改',text='',saved=True,generated=False,provenance='用户修订记录')
        for k,v in [('author','多人'),('saved',False),('generated',True),('provenance','未知')]:
            self.assertNotIn('rule',self.signal(0,**dict(args,**{k:v})))
        row=self.signal(1,**args)
        self.assertEqual(row['difference']['types'],['调整位置'])
        self.assertEqual(row['difference']['added']+row['difference']['removed'],0)
        self.assertIsNone(row['difference']['motive'])
        row=self.signal(2,before='甲\n截止日期：周五',after='截止日期：周五\n甲',**args)
        self.assertIn('截止',row['summary'])
        r=changes('结论：保留\n甲\n甲','结论：保留\n甲')
        self.assertIn('保留结论',r['types'])
        self.assertIn('删除重复',r['types'])
        self.assertIn('扩充',changes('甲','甲\n乙')['types'])
        self.assertIn('格式',changes('甲',' 甲 ')['types'])
        self.assertIn('改写',changes('甲','乙')['types'])
        opts={x:['原','新'] for x in ('语气','格式','操作顺序','视觉','减少重复步骤')}
        self.assertEqual(set(changes('原','新',attributes=opts)['types']),set(opts)|{'改写'})

    def test_P07_P08_P10_P19_automatic_use_and_exceptions(self):
        rid,_=self.adopt()
        self.assertEqual(self.output(),AFTER)
        self.assertEqual(self.output(current=True),BEFORE)
        for large in (BEFORE+'字'*8200,BEFORE+'\n段落'*130):
            self.assertEqual(self.c.invoke('writer','长文',A,large,local_text)['output'],large)
        self.assertEqual(self.output(project_override=True),BEFORE)
        self.assertEqual(self.output(protected=True),BEFORE)
        for subject in ('合同','法律声明','强制披露','风险提示'):
            text=BEFORE+subject
            self.assertEqual(self.fresh().invoke('writer','例外',A,text,local_text)['output'],text)
        for available in (True,False):
            plan=self.c.request('pref-plan',dict(id='writer',area=A,style_available=available))
            self.assertEqual(plan['references'],[rid])
        self.assertEqual(self.output(),AFTER)
        self.signal(9,text='声明放在开头',before=AFTER,after=BEFORE)
        self.assertTrue(next(q for q in self.items() if q['rule']==rid)['correction'])

    def test_P11_revoke_forget_and_rollback(self):
        rid,v=self.adopt()
        write(self.c,'pref-decide',id='writer',rule=rid,state='遗忘')
        self.assertEqual(self.output(),BEFORE)
        self.assertEqual(self.signal(11)['status'],'revoked')
        self.assertFalse(self.items())
        self.assertNotIn(rid,self.c.vault.snapshot()['items']['rule'])
        with self.assertRaises(Block):
            write(self.c,'rollback',id='writer',to=v)

    def test_P13_other_subject_and_project(self):
        self.adopt()
        for c in (self.fresh('乙'),self.fresh(project='别处')):
            enroll(c,areas=[A],share=False)
            self.assertFalse(c.request('pref-list',dict(id='writer'))['items'])
            self.assertEqual(c.invoke('writer','测试',A,BEFORE,local_text)['output'],BEFORE)

    def test_P14_private_text_and_result_never_saved(self):
        self.assertNotIn('rule',self.signal(1,text='我的密码是私密示例，声明放最后'))
        self.assertNotIn('rule',self.signal(2,before=BEFORE+'密码字段'))
        self.signal(3)
        for secret in ('私密示例','密码字段','声明：样稿','你的声明加到最后','稿件3'):
            self.assertNotIn(secret.encode(),self.c.vault.file.read_bytes())

    def test_P16_N02_S08_no_duplicate_proposal_or_prompt(self):
        rid=self.candidate()
        self.checks()
        self.assertEqual(len(self.collect()),1)
        self.assertFalse(self.collect())
        self.assertEqual(self.output(),BEFORE)
        trial=self.c.request('pref-trial',dict(id='writer',rule=rid,input=BEFORE))
        self.assertEqual([x[0] for x in trial['results']],[BEFORE,AFTER])
        self.assertEqual(self.output(),BEFORE)
        for state in ('暂缓','拒绝'):
            write(self.c,'pref-decide',id='writer',rule=rid,state=state)
            self.assertFalse(self.collect())
            with self.assertRaises(Block):
                write(self.c,'enable',id='writer',rule=rid)
        write(self.c,'pref-decide',id='writer',rule=rid,state='重新审阅')
        revised=write(self.c,'pref-decide',id='writer',rule=rid,state='修改',**{'except':['另行说明']})
        self.assertNotEqual(rid,revised['rule'])
        with self.assertRaises(Block):
            write(self.c,'enable',id='writer',rule=rid)

    def test_P17_pause_and_no_backfill(self):
        old=self.payload(0)
        self.signal(1)
        write(self.c,'pref-stop',id='writer')
        self.assertFalse(self.items())
        self.assertEqual(write(self.c,'pref-signal',id='writer')['status'],'off')
        self.grant()
        self.assertNotIn('rule',write(self.c,'pref-signal',**old))
        self.assertFalse(self.items())
        self.assertEqual(self.signal(2)['tasks'],1)
        self.day+=timedelta(days=31)
        self.assertEqual(self.signal(3)['tasks'],1)

    def test_P18_optional_process_protocol(self):
        self.assertEqual(self.c.request('pref-status',dict(id='writer'))['status'],'未接通')
        event=dict(cwd=str(self.root),session_id='main',turn_id='one',hook_event_name='UserPromptSubmit',
                   prompt='请写一篇公众号文章')
        def hook(**data):
            out=subprocess.run([sys.executable,'-S','-B',str(ROOT/'run.py'),'pref-hook','--user','甲','--project','项目',
                   '--id','writer','--home',str(self.home)],input=json.dumps(dict(event,**data)).encode(),
                   capture_output=True,check=True,timeout=15,cwd=self.root)
            return json.loads(out.stdout)
        self.adopt()
        self.assertEqual(hook(hook_event_name='SessionStart'),{})
        self.assertIn('末尾',hook()['hookSpecificOutput']['additionalContext'])
        self.assertEqual(hook(hook_event_name='PostToolUse',tool_name='Bash',tool_response='虚构工具文字'),{})
        self.assertEqual(hook(hook_event_name='Stop',last_assistant_message=BEFORE),{})
        self.assertEqual(hook(turn_id='two',prompt='声明放到最后'),{})
        self.assertEqual(hook(turn_id='two',hook_event_name='Stop',last_assistant_message=AFTER),{})
        status=self.c.request('pref-status',dict(id='writer'))
        self.assertEqual(len(status['host']),4)
        self.assertEqual(status['clues'][0]['votes'],0)
        self.assertEqual(hook(session_id='side',prompt='这次公众号声明放前面'),{})
        self.assertEqual(hook(cwd=str(self.home)),{})
        self.assertIn('末尾',hook(session_id='new')['hookSpecificOutput']['additionalContext'])
        self.assertNotIn('虚构工具文字'.encode(),self.c.vault.file.read_bytes())
        write(self.c,'pref-stop',id='writer')
        self.assertEqual(hook(),{})

    def test_P18_verified_host_join(self):
        for n in range(3):
            data=self.payload(n)
            event=dict(cwd=str(self.root),session_id='甲',turn_id=str(n))
            receive(self.c,'writer',dict(event,hook_event_name='UserPromptSubmit',prompt='公众号文章声明放到最后'))
            proof=dict(data,session_id='甲',turn_id=str(n))
            receive(self.c,'writer',dict(event,hook_event_name='Stop',last_assistant_message=data['after']),verified=proof)
        self.assertEqual(self.items()[0]['tasks'],3)
        self.assertFalse(self.items()[0]['recognized'])

    def test_P20_upgrade_and_restore_no_permissions(self):
        rid,_=self.adopt()
        write(self.c,'upgrade',id='writer',previous='v1',author='v2',base={'check':'nonempty'})
        self.assertEqual(self.output(),AFTER)
        backup=str(self.root/'备份.json')
        write(self.c,'backup',path=backup)
        target=Client(self.root/'新库','甲','项目')
        write(target,'restore',path=backup,current=str(self.home))
        self.assertFalse(target.request('pref-status',dict(id='writer'))['active'])
        self.assertIn(rid,target.vault.snapshot()['items']['rule'])
        self.assertFalse(target.request('list')['items'][0]['enabled'])
        self.assertEqual(target.request('pref-list',dict(id='writer'))['items'][0]['state'],'恢复后待核')
        write(target,'configure',id='writer',mode='review')
        self.assertEqual(target.invoke('writer','迁入前',A,BEFORE,local_text)['output'],BEFORE)
        write(target,'inherit',**{'id':'writer','from':'writer','rule':rid})
        self.assertEqual(target.invoke('writer','迁入后',A,BEFORE,local_text)['output'],AFTER)
        self.assertFalse(target.request('pref-status',dict(id='writer'))['active'])
        write(self.c,'revoke',rule=rid,reason='撤回')
        with self.assertRaises(Block):
            write(Client(self.root/'旧快照','甲','项目'),'restore',path=backup,current=str(self.home))

    def test_S03_following_default_never_promotes(self):
        opts=dict(default=0,recommended=0,selected=1,alternatives=1,constrained=False,changed=True,reused=True)
        for pos in (0,1):
            self.assertFalse(chosen(dict(opts,default=pos,selected=pos)))
        for key in opts:
            self.assertFalse(chosen({k:v for k,v in opts.items() if k!=key}))
        self.assertTrue(chosen(opts))
        self.assertEqual(self.signal(0,source='选择',options=opts)['tasks'],1)

    def test_S01_S04_workflow_trials_and_safeguards(self):
        p=dict(source='流程',steps=['dedupe','sort'],saved_steps=2,external=False,inputs_complete=True,
               one_off=False,required=False,repeated=True,duplicates_safe=True,before='乙\n乙\n丙',after='丙\n乙')
        for k,v in [('required',True),('one_off',True),('external',True),('saved_steps',0),
                    ('steps',['send']),('inputs_complete',False),('duplicates_safe',False)]:
            self.assertNotIn('rule',self.signal(0,**dict(p,**{k:v})))
        for i in range(3):
            rid=self.signal(i,**p)['rule']
        for ctrl in (False,True):
            case(self.c,area=A,family='留明细' if ctrl else '流水',input='甲\n甲\n乙',
                 flags=['保留明细'] if ctrl else [],expect=dict(output='甲\n甲\n乙' if ctrl else '乙\n甲'))
        write(self.c,'enable',id='writer',rule=rid)
        self.assertEqual(self.c.invoke('writer','确认',A,'甲\n甲',local_text,mandatory=True)['status'],'confirmation')
        self.assertEqual(self.c.invoke('writer','数据变化',A,'丁\n丙\n丁',local_text)['output'],'丁\n丙')
        write(self.c,'pause',id='writer',rule=rid)
        self.assertEqual(self.c.invoke('writer','停用',A,'丁\n丙\n丁',local_text)['output'],'丁\n丙\n丁')

    def test_S08_no_active_corrections(self):
        run=demo()
        self.assertEqual(list(run['有效线索'].values()),[3,3,0,0])
        self.assertEqual((run['独立候选'],run['重复通知'],run['主动评价请求']),(2,0,0))
        self.assertEqual(run['采用前'],run['撤回后'])
        self.assertNotEqual(run['采用前'],run['模拟批准后'])

    def test_N01_N05_trace(self):
        rid=self.candidate()
        data=dict(id='writer',rule=rid,task='任务1',operation='精简',authorized=True,source='仅现文',
                  problem='遗漏轻量办法',protect='核实可用条件',veto='猜测原因',level='逻辑推断')
        first=write(self.c,'study-trace',**data)
        self.assertNotIn('veto',first['latest']['facts'])
        self.assertEqual(first['latest']['status'],'待核')
        data.update(source='用户明说',level='隔离实测',whole=True,current=True,conflict=False,
                    goal='简化',alternative='复用',verify='检查条件变化')
        for _ in range(2):
            saved=write(self.c,'study-trace',**data)
            self.assertEqual((saved['samples'],saved['changes']),(1,2))
        self.assertEqual(saved['latest']['status'],'可复核')
        history=self.c.request('study-history',dict(rule=rid))
        self.assertIn('核实可用条件',history['risks'])
        write(self.c,'revoke',rule=rid,reason='遗忘')
        self.assertFalse(self.c.request('study-history',dict(rule=rid))['items'])

    def test_N06_conditional_adopt(self):
        rid=self.candidate()
        self.checks()
        v=self.items()[0]['version']
        p=dict(id='writer',task='审查',items=[dict(fragment='甲',version=v,action='采用',scope='本项目',
              text='同意执行',condition='甲通过',proposal=rid)],review_only=True,current={'甲':v})
        first=self.c.request('study-decisions',p)['items'][0]
        self.assertFalse(first['ready'])
        p.update(review_only=False,approved={'甲':first['binding']})
        self.assertFalse(self.c.request('study-decisions',p)['items'][0]['ready'])
        p.update(met={'甲通过':True})
        self.assertTrue(write(self.c,'study-adopt',**p)['items'][0]['planned'])
        self.assertEqual(self.output(),AFTER)
        self.assertFalse(write(self.c,'study-adopt',**p)['items'][0]['ready'])


    def test_P01_explicit_fast_path_not_approval(self):
        rid=self.signal(0,text='记住这次改动，声明放最后')['rule']
        self.assertEqual(self.items()[0]['tasks'],1)
        self.assertFalse(self.collect())
        self.assertEqual(self.output(),BEFORE)
        with self.assertRaises(Block):
            write(self.c,'auto',id='writer',rule=rid)
        self.checks()
        self.assertEqual(self.collect()[0]['rule'],rid)

    def test_P04_unlearn_single_unapproved_hint(self):
        rid=self.signal(0)['rule']
        write(self.c,'pref-decide',id='writer',rule=rid,state='遗忘')
        self.assertEqual(self.signal(1)['status'],'revoked')
        self.assertFalse(self.items())

    def test_S03_N01_rewrite_last_step_only(self):
        self.signal(0)
        self.signal(1)
        self.signal(2)
        self.signal(2,text='声明改到前面',before=AFTER,after=BEFORE)
        rows=self.items()
        self.assertEqual(sorted(r['tasks'] for r in rows),[1,2])
        self.assertEqual({r['state'] for r in rows},{'待核'})
        self.assertFalse(self.collect())

    def test_P03_prompt_uses_verified_direction(self):
        a=dict(domain='沟通',ability='表达',scene='小结')
        enroll(self.c,i='答复',areas=[a])
        write(self.c,'pref-grant',id='答复',sources=['要求'],area=a)
        for n in range(4):
            task='报告'+str(n)
            after='结论\n背景'
            rec=self.c.invoke('答复',task,a,after,local_text,capture=True,link=True)
            r=write(self.c,'pref-signal',id='答复',receipt=rec['receipt'],artifact=task,
                author='用户',text='先说结论',before='背景\n结论',after=after,source='要求',
                comparable=True,direction_verified=n>0,cause='缺失',history=False,verified=True)
            if n==0:
                self.assertNotIn('rule',r)
        self.assertEqual(r['status'],'candidate')
        for flag in ([],['明确要求']):
            case(self.c,i='答复',area=a,family='反例' if flag else '正例',input='测试例',
                 flags=flag,expect={'prompt':'' if flag else '先给结论再解释'})
        write(self.c,'enable',id='答复',rule=r['rule'])
        adapter=lambda text,policy: policy['prompt'] or text
        self.assertEqual(self.c.invoke('答复','新任务',a,'原文',adapter)['output'],'先给结论再解释')
        self.assertEqual(self.c.invoke('答复','特例',a,'原文',adapter,current=True)['output'],'原文')

    def test_S04_infer_steps_with_parameters(self):
        path=[dict(op=s,external=False,done=True,required=False) for s in ['strip','dedupe','sort']]
        for n in range(3):
            summary=self.signal(n,source='流程',text='',path=path,one_off=False,inputs_complete=True,
                     duplicates_safe=True,before=' 乙\n丙\n乙',after='丙\n乙')
        self.assertEqual(summary['tasks'],3)
        row=self.items()[0]
        self.assertEqual(row['draft']['steps'],['strip','dedupe','sort'])
        self.assertEqual(row['saved_steps'],2)
        for change in ({'external':True},{'op':'send'},{'required':True}):
            self.assertEqual(self.signal(4,source='流程',path=[dict(path[0],**change)])['status'],'advisory')

    def test_N07_linked_topics_one_transaction(self):
        from sesas.standards import Source,Library
        initial='- 发布前核对引用。\n- 导出前保留表头。\n- 校对时检查错别字。\n'.replace('发布前','交付前')
        main,section=self.root/'规则.md',self.root/'表格.md'
        main.write_bytes(initial.encode())
        lib=Library('甲','项目',{'入口':Source(main,'project',A['scene'],True),
                               '内容':Source(section,'topic',A['scene'],True)})
        client=Client(self.home,'甲','项目',standards=lib)
        self.checks_for_files(client)
        p=dict(id='writer',file='入口',target='内容',topics=['核对引用','保留表头','检查错别字'])
        old=client.request('study-move',p)
        main.write_bytes((initial+'- 导出前核对总数。\n').encode())
        with self.assertRaises(Block):
            client.request('study-move',p,apply=True,digest=old['digest'])
        self.assertFalse(section.exists())
        main.write_bytes(initial.encode())
        r=write(client,'study-move',**p)
        self.assertIn('开始前查阅',main.read_text('utf8'))
        self.assertEqual(section.read_text('utf8'),initial)
        write(client,'norm-undo',id='writer',change=r['change'])
        self.assertEqual(main.read_text('utf8'),initial)
        self.assertFalse(section.exists())

    def checks_for_files(self,c):
        case(c,area=A,family='保留',input='原样',expect={'output':'原样'})
        case(c,area=A,family='例外',input='明细',flags=['明细'],expect={'output':'明细'})

    def test_S06_same_user_two_audiences(self):
        options=[dict(id='短文',meets=['准确','简洁'],verified=True),
                 dict(id='详文',meets=['准确','步骤齐全'],verified=True)]
        p=dict(choices=options,basis='用户明确',audience='本人',floor=['准确'],primary=['简洁'])
        self.assertEqual(self.c.request('study-goal',p)['choice'],'短文')
        alt=dict(p,audience='新手',primary=['步骤齐全'],secondary=['简洁'])
        self.assertEqual(self.c.request('study-goal',alt)['choice'],'详文')
        self.assertIsNone(self.c.request('study-goal',dict(alt,basis='猜测'))['choice'])
