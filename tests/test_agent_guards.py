"""安全边界、独立复验、回退和迁移。"""
from pathlib import Path
import tempfile
import unittest
from skillevo.agents import Client,Router
from skillevo.core import Block,sha
from test_agents import A,B,case,enroll,call,learn,teach,write


class Guards(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.c=Client(self.root/'vault','甲','开发')

    def test_E01_initial_digest(self):
        c=self.c
        p=dict(id='writer',author='v1',name='one',kind='agent',platform='local',access='owned',areas=[A])
        with self.assertRaises(Block):
            c.request('register',p,apply=True,digest='0'*64)
        self.assertFalse(c.vault.home.exists())
        with self.assertRaises(Block):
            Client(self.root/'skills'/'vault','甲','开发')

    def test_E02_no_resurrecting_paused_signals(self):
        c=self.c
        enroll(c)
        r=learn(c)
        old=call(c)['receipt']
        write(c,'configure',id='writer',mode='observe')
        self.assertNotIn('receipt',call(c))
        write(c,'configure',id='writer',mode='review')
        with self.assertRaises(Block):
            teach(c,old)
        self.assertEqual(c.request('inspect',{'id':'writer'})['rules'],[])
        fresh=teach(c,call(c,task='fresh')['receipt'])
        self.assertEqual((fresh['status'],fresh['tasks']),('pending',1))
        self.assertFalse(write(c,'organize')['created'])
        with self.assertRaises(Block):
            write(c,'enable',id='writer',rule=r)

    def test_E04_roles_and_counts(self):
        c=self.c
        for i,k in [('a','agent'),('b','skill'),('c','mcp')]:
            enroll(c,i,kind=k,areas=[B] if i=='c' else [A])
        receipts=[call(c,'a')['receipt'],call(c,'b',role='辅')['receipt'],call(c,'c',a=B)['receipt']]
        info=teach(c,None,receipts=receipts,step='动效',remember=True)
        self.assertEqual(info['id'],'c')
        self.assertEqual(teach(c,None,receipts=receipts)['id'],'a')
        self.assertEqual(teach(c,None,receipts=receipts,actor='其他')['status'],'ambiguous')
        self.assertEqual(c.request('inspect',dict(id='b'))['rules'],[])
        def result(n):
            rec=call(c,'a' if n%2 else 'b',task='source'+str(n))['receipt']
            return teach(c,rec,key='workflow',value=['dedupe'],scope='domain',generalizable=True)
        for n in range(4):
            self.assertEqual(result(n)['status'],'pending')
        r=result(4)
        self.assertEqual((r['tasks'],r['sources'],r['status']),(5,2,'candidate'))
        enroll(c,'strict',minimum=6)
        self.assertFalse(c.request('inspect',dict(id='strict'))['rules'])
        result(5)
        self.assertEqual(c.request('inspect',dict(id='strict'))['rules'][0]['tasks'],6)
        with self.assertRaises(Block):
            teach(c,receipts[0],key='prompt',value='品牌专属风格',scope='domain',generalizable=True)
        with self.assertRaises(Block):
            teach(c,receipts[0],scope='domain',generalizable=True)

    def test_E05_independent_holdouts_and_stale_preview(self):
        c=self.c
        enroll(c,mode='auto',areas=[A,B])
        for task in ('a','b','c'):
            r=teach(c,call(c,task=task)['receipt'])['rule']
        conflict=case(c,family='a')
        with self.assertRaises(Block):
            write(c,'enable',id='writer',rule=r)
        write(c,'retire',id='writer',case=conflict['case'],reason='学习来源相同')
        case(c)
        with self.assertRaises(Block):
            case(c,family='复述',expect=dict(accepted=True),split='train')
        p=dict(id='writer',rule=r)
        pending=c.request('enable',p)
        for k in range(1,4):
            case(c,family='同类'+str(k),input='甲\n'+str(k))
        case(c,family='其他领域',area=B,input='完整\n内容',expect=dict(output='完整\n内容'))
        with self.assertRaises(Block):
            write(c,'auto',**p)
        case(c,family='同类四',input='甲\n末尾')
        with self.assertRaises(Block):
            c.request('enable',p,apply=True,digest=pending['digest'])
        q=write(c,'auto',**p)
        self.assertEqual(q['test']['rounds'],2)
        self.assertEqual(call(c)['output'],'甲')
        self.assertEqual(call(c,a=B)['output'],'甲\n乙')

    def test_E06_only_restore_when_passing(self):
        c=self.c
        original=enroll(c)['version']
        enroll(c,'peer')
        peer=call(c,'peer')['version']
        case(c,input='单行',expect=dict(output='单行'))
        write(c,'upgrade',id='writer',previous='v1',author='v2',base={'format':'brief'})
        with self.assertRaises(Block):
            write(c,'recover',id='writer')
        case(c,family='新增核对',input='摘要\n证据',expect=dict(output='摘要\n证据'))
        self.assertFalse(c.request('validate',dict(id='writer'))['test']['passed'])
        q=write(c,'recover',id='writer')
        self.assertEqual(q['recovered'],original)
        self.assertEqual(call(c)['output'],'甲\n乙')
        self.assertEqual(call(c,'peer')['version'],peer)
        bad=case(c,family='无解',input='普通',expect=dict(output='修正后'))
        with self.assertRaises(Block):
            write(c,'recover',id='writer')
        self.assertEqual(call(c)['version'],q['version'])

    def test_E07_import_respects_retired_cases_and_restrictions(self):
        c=self.c
        enroll(c)
        case(c)
        test=case(c,family='不再适用',input='更正',expect=dict(output='错误要求'))
        write(c,'retire',id='writer',case=test['case'],reason='用户更正')
        r=learn(c)
        old=write(c,'enable',id='writer',rule=r)['version']
        file=str(self.root/'shared.json')
        epoch=write(c,'backup',path=file)['epoch']
        new=Client(self.root/'copy','甲','开发')
        write(new,'restore',path=file,latest=epoch)
        write(new,'configure',id='writer',mode='review')
        self.assertEqual(len(new.request('inspect',dict(id='writer'))['cases']),1)
        self.assertEqual(call(new)['output'],'甲\n乙')
        with self.assertRaises(Block):
            write(new,'rollback',id='writer',to=old)
        write(new,'inherit',id='writer',rule=r,**{'from':'writer'})
        self.assertEqual(call(new)['output'],'甲')

    def test_E07_migration_does_not_renew_sharing(self):
        c=self.c
        enroll(c)
        enroll(c,'second')
        r=learn(c,scope='domain',key='workflow',value=['reverse'],generalizable=True)
        case(c,'second',expect=dict(output='乙\n甲'))
        write(c,'enable',id='second',rule=r)
        for k in (1,2):
            if k==2:
                write(c,'configure',id='writer',share=False)
                self.assertEqual(call(c,'second')['output'],'甲\n乙')
            path=str(self.root/f'copy{k}.json')
            write(c,'backup',path=path)
            new=Client(self.root/f'new{k}','甲','开发')
            write(new,'restore',path=path,current=str(c.vault.home))
            write(new,'configure',id='second',mode='review',share=True)
            with self.assertRaises(Block):
                write(new,'enable',id='second',rule=r)
            write(new,'configure',id='writer',mode='review',share=True)
            if k==1:
                write(new,'enable',id='second',rule=r)
                self.assertEqual(call(new,'second')['output'],'乙\n甲')
            else:
                with self.assertRaises(Block):
                    write(new,'enable',id='second',rule=r)

    def test_E09_withdrawn_origin_cannot_be_inherited(self):
        c=self.c
        enroll(c)
        r=learn(c)
        case(c)
        write(c,'enable',id='writer',rule=r)
        write(c,'withdraw',id='writer',rule=r)
        enroll(c,'second')
        case(c,'second')
        with self.assertRaises(Block):
            write(c,'inherit',id='second',rule=r,**{'from':'writer'})

    def test_E09_forget_and_snapshot(self):
        c=self.c
        enroll(c)
        r=learn(c,key='prompt',value='核对步骤顺序',reason='检查边界遗漏')
        case(c,expect={'prompt':'核对步骤顺序'})
        old=write(c,'enable',id='writer',rule=r)['version']
        snapshot=c.vault.snapshot()['epoch']
        write(c,'revoke',rule=r,reason='遗忘')
        self.assertNotEqual(c.vault.snapshot()['epoch'],snapshot)
        raw=c.vault.file.read_bytes()
        self.assertNotIn('核对步骤顺序'.encode(),raw)
        self.assertNotIn('检查边界遗漏'.encode(),raw)
        case(c,family='确认无引用',expect={'prompt':''})
        write(c,'upgrade',id='writer',previous='v1',author='v2',base={'check':'nonempty'})
        write(c,'rollback',id='writer',to=old)
        self.assertEqual(c.request('plan',dict(id='writer',area=A))['policy']['prompt'],'')

    def test_E14_dispatch_only_bound_executors(self):
        c=self.c
        enroll(c,tools=['skill','agent'],base=dict(tool='skill'))
        router=Router(dict(skill=lambda x:'技能'+x,agent=lambda x:'助手'+x))
        old=call(c,adapter=router,payload='整理')
        self.assertEqual(old['output'],'技能整理')
        rule=teach(c,old['receipt'],key='tool',value='agent',note='由助手归纳',remember=True)['rule']
        case(c,expect=dict(tool='agent'))
        write(c,'enable',id='writer',rule=rule)
        self.assertEqual(call(c,adapter=router,payload='整理')['output'],'助手整理')
        with self.assertRaises(Block):
            call(c,adapter=Router({}))
        self.assertFalse(call(c,adapter=router,mandatory=True)['executed'])

    def test_E07_current_source_rechecked_at_restore(self):
        c=self.c
        enroll(c)
        r=learn(c)
        file=str(self.root/'待核.json')
        epoch=write(c,'backup',path=file)['epoch']
        other=Client(self.root/'copy','甲','开发')
        payload=dict(path=file,current=str(c.vault.home))
        preview=other.request('restore',payload)
        latest=Client(self.root/'now','甲','开发')
        write(latest,'restore',**payload)
        self.assertEqual(latest.request('drafts')['items'][0]['rule'],r)
        write(latest,'configure',id='writer',mode='review')
        self.assertFalse(latest.request('inspect',dict(id='writer'))['rules'])
        self.assertFalse(write(latest,'organize')['created'])
        with self.assertRaises(Block):
            write(latest,'enable',id='writer',rule=r)
        write(latest,'revoke',rule=r,reason='遗忘')
        self.assertEqual(latest.request('drafts')['items'],[])
        write(c,'revoke',rule=r,reason='撤回')
        with self.assertRaises(Block):
            other.request('restore',payload,apply=True,digest=preview['digest'])
        with self.assertRaises(Block):
            other.request('restore',dict(payload,latest=epoch))
        self.assertFalse(other.vault.file.exists())

    def test_E06_service_change_while_calling(self):
        c=self.c
        enroll(c)
        calls=[]
        def service(data,options):
            calls.append(data)
            write(c,'configure',id='writer',mode='off')
            return '调用已完成'
        result=call(c,adapter=service,payload='任务')
        self.assertEqual(calls,['任务'])
        self.assertEqual(result['output'],'调用已完成')
        self.assertNotIn('receipt',result)
        self.assertIn('请勿重复',result['warning'])
