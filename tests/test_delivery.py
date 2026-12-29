"""合成宿主为当前智能体的发现单独提供执行与成果证据。"""
from sesas.agents import local_text
from sesas.core import Block,sha
from sesas.signals import ARTICLE as A,EXCEPT,place,location
from sesas.working import report,verify
from test_agents import write,case
from test_work_events import Fixture,CTX


class Delivery(Fixture):
    def prepare(self,n='1',*,root=None,artifact=None,revision=1,kind='明确要求',
                direction='notice-last',before=None,after=None,**kw):
        root=root or 'r'+n
        key=self.start(n,root=root,artifact=artifact or 'a'+n,revision=revision,**kw)
        self.send(n=n)
        before=before or '声明：模拟稿'+n+'\n正文'
        after=after or place(before,'notice-last')
        result=self.c.invoke('writer',root,A,after,local_text,capture=True,link=True,current=True)
        part=dict(object='部件',direction=direction,claim='明说',state=kind,cause=['缺失'])
        brief=dict(before=sha(before),after=sha(after),items=[part],open=False)
        fact=dict(actor='writer',version='v'+n,direction=direction,origin='用户',state=kind,
                  cause=['缺失'],conditions=True,protected=False,exceptions=EXCEPT,effective=True)
        proof=dict(receipt=result['receipt'],version='v'+n,before=before,after=after,facts={'部件':fact})
        return key,brief,proof

    def finish(self,n,**kw):
        k,b,p=self.prepare(n,**kw)
        self.assertEqual(report(self.c,k,b)['status'],'待核')
        return verify(self.c,k,b,**p)['items'][0]

    def checks(self):
        for negative in (False,True):
            before='**声明**\n模拟独立样例\n\n其他内容'
            case(self.c,area=A,family='保护样例' if negative else '正文样例',input=before,
                 flags=['强制披露'] if negative else [],
                 expect=dict(output=before if negative else '其他内容\n\n**声明**\n模拟独立样例'))

    def test_W14_work_to_next_task(self):
        for n in ('1','2','3'):
            row=self.finish(n)
            self.assertEqual(row['tasks'],int(n))
            self.assertEqual(row['status'],'candidate' if n=='3' else 'pending')
        self.checks()
        offer=write(self.c,'pref-collect',id='writer')['items']
        self.assertEqual(len(offer),1)
        self.assertEqual(write(self.c,'pref-collect',id='writer')['items'],[])
        write(self.c,'pref-decide',id='writer',rule=row['rule'],state='采用')
        for title in ('声明','**免责声明**','**声明：**'):
            x=title+'\n独立说明\n\n新稿'
            self.assertEqual(self.c.invoke('writer','独立',A,x,local_text)['output'],
                             '新稿\n\n'+title+'\n独立说明')
            self.assertEqual(self.c.invoke('writer','例外',A,x,local_text,protected=True)['output'],x)
        write(self.c,'pref-decide',id='writer',rule=row['rule'],state='遗忘')
        self.assertEqual(self.c.invoke('writer','复查',A,x,local_text)['output'],x)

    def test_W15_pending(self):
        k,b,p=self.prepare()
        self.assertEqual(report(self.c,k,None)['status'],'无信号')
        for field in ('approved','user','executed','verified','grant'):
            self.assertRaises(Block,report,self.c,k,dict(b,**{field:True}))
        self.assertEqual(report(self.c,k,b)['votes'],0)
        self.assertEqual(report(self.c,k,b)['status'],'已合并')
        self.assertEqual(report(self.c,k,dict(b,open=True))['status'],'版本冲突')
        for bad in (dict(receipt='missing'),dict(version='v0'),dict(after='伪造')):
            self.assertEqual(verify(self.c,k,b,**dict(p,**bad))['votes'],0)
        self.assertEqual(self.items(),[])
        self.send('Stop')
        self.assertEqual(verify(self.c,k,b,**p)['votes'],0)
        self.assertEqual(self.state()[0]['status'],'待核')

    def test_W16_filters(self):
        for i,kind in enumerate(('询问','假设','建议','仅本次','方向认可','执行许可','拒绝',
                                 '撤回','暂缓','试用','委托','未答','持续采用')):
            self.assertNotIn('rule',self.finish(str(i),kind=kind))
        self.assertEqual(self.items(),[])

    def test_W17_retries(self):
        self.finish('1')
        self.finish('2',root='r1',artifact='a1',revision=2)
        self.assertEqual(self.items()[0]['tasks'],1)
        k,b,p=self.prepare('3',root='r1',artifact='a1',revision=3,kind='改口')
        p['facts']['部件']['replaces']=True
        report(self.c,k,b)
        verify(self.c,k,b,**p)
        self.assertEqual(self.items(),[])
        self.assertRaises(Block,self.start,'4',root='r1',artifact='a1',revision=1)

    def test_W18_objects(self):
        k,b,p=self.prepare()
        b['items'].append(dict(b['items'][0],object='第二项',state='询问'))
        self.assertEqual(report(self.c,k,b)['votes'],0)
        result=verify(self.c,k,b,**p)['items']
        self.assertIn('rule',result[0])
        self.assertNotIn('rule',result[1])
        self.assertEqual(verify(self.c,k,b,**p)['status'],'已合并')
        self.assertEqual(self.items()[0]['tasks'],1)
        self.assertNotIn('模拟稿',str(self.c.vault.snapshot()))

    def test_W19_evidence(self):
        for i,override in enumerate((dict(actor='other'),dict(conditions=False),dict(protected=True),
                                    dict(effective=False),dict(origin='模型'),dict(exceptions=[]))):
            k,b,p=self.prepare(str(i))
            p['facts']['部件'].update(override)
            report(self.c,k,b)
            self.assertNotIn('rule',verify(self.c,k,b,**p)['items'][0])
        self.assertEqual(self.items(),[])

    def test_W20_correction(self):
        k,b,p=self.prepare()
        b['items'][0]['cause']=['未执行','验收遗漏']
        report(self.c,k,b)
        self.assertEqual(verify(self.c,k,b,**p)['items'][0]['status'],'先纠正原因')
        self.assertEqual(self.items(),[])

    def test_W21_no_auto(self):
        self.scope(mode='仅建议')
        for n in ('1','2','3'):
            row=self.finish(n)
        self.checks()
        rid=row['rule']
        for op in ('enable','auto'):
            self.assertRaises(Block,write,self.c,op,id='writer',rule=rid)
        write(self.c,'work-stop',id='writer')
        self.assertEqual(self.items(),[])

    def test_W22_remember(self):
        k,b,p=self.prepare(kind='要求记住')
        p['facts']['部件']['explicit']=True
        report(self.c,k,b)
        result=verify(self.c,k,b,**p)['items'][0]
        self.assertEqual((result['status'],result['tasks']),('candidate',1))
        self.assertRaises(Block,write,self.c,'pref-decide',id='writer',rule=result['rule'],state='采用')

    def test_W23_known_gaps(self):
        for i,(direction,hint,before,after) in enumerate((
              ('copy','使用清楚自然的产品用语','这个按钮能帮你做这个','导出报表'),
              ('repeat','减少与标签重复的输入说明','名称 名称\n日期 日期\n数量 数量\n格式 必填 说明',
               '名称\n日期\n数量\n格式 必填 说明'),
              ('single','只有一条可用路径时简化选择','按顺序归档 选项','按顺序归档'),
              ('priority','优先复用同类组件','自建组件','复用组件'),
              ('detail','移除选项下的重复解释','离线 离线处理','离线'))):
            k,b,p=self.prepare(str(i),direction=direction,before=before,after=after)
            p['facts']['部件']['hint']=hint
            self.assertEqual(report(self.c,k,b)['status'],'待核')
            self.assertEqual(verify(self.c,k,b,**p)['items'][0]['status'],'pending')
        self.assertEqual(len(self.items()),5)
        self.assertTrue(all(i['tasks']==1 for i in self.items()))

    def test_W24_missing_context(self):
        for i,part in enumerate((dict(claim='未知'),dict(claim='推断'),dict(direction='排除开头'))):
            k,b,p=self.prepare(str(i))
            b['items'][0].update(part)
            report(self.c,k,b)
            self.assertNotIn('rule',verify(self.c,k,b,**p)['items'][0])
        self.assertEqual(self.items(),[])

    def test_W25_block(self):
        for title in ('声明','**免责声明**'):
            x=title+'\r\n段一\r\n段二\r\n\r\n正文\r\n'
            y='正文\r\n\r\n'+title+'\r\n段一\r\n段二\r\n'
            self.assertEqual(place(x,'notice-last'),y)
            self.assertEqual(place(y,'notice-first'),x)
            self.assertEqual(location(y),'last')
        for x in ('声明\n范围\n正文','**声明**\n\n','声明：一\n正文\n声明：二',
                  '合同\n声明：甲','声明\n风险提示\n\n正文','声明\n# 标题\n正文'):
            self.assertEqual(place(x,'notice-last'),x)

    def test_W30_partial_and_late(self):
        k,b,p=self.prepare()
        report(self.c,k,b)
        partial=dict(p,facts={})
        self.assertEqual(verify(self.c,k,b,**partial)['status'],'部分待核')
        self.assertEqual(verify(self.c,k,b,**partial)['status'],'已合并')
        self.assertIn('rule',verify(self.c,k,b,**p)['items'][0])
        write(self.c,'work-stop',id='writer')
        self.assertEqual(verify(self.c,k,b,**p)['votes'],0)
        self.assertEqual(self.items(),[])

    def test_W31_another_user_and_replay(self):
        from sesas.agents import Client
        k,b,p=self.prepare()
        report(self.c,k,b)
        for user,project in [('乙','样本'),('甲','其他')]:
            other=Client(self.root/'vault',user,project)
            self.assertEqual(verify(other,k,b,**p)['votes'],0)
        self.assertEqual(self.items(),[])
        self.send('Interrupt')
        self.assertEqual(verify(self.c,k,b,**p)['votes'],0)
        with self.c.vault.open() as db:
            self.assertIsNone(db.get('pref_turn',k))

    def test_W32_strict_usage(self):
        from sesas.evaluate import DEFAULT_BUDGET
        self.scope(budget=dict(DEFAULT_BUDGET,require_usage=True))
        for n in ('1','2','3'):
            r=self.finish(n)
        self.checks()
        self.assertRaises(Block,write,self.c,'pref-decide',id='writer',rule=r['rule'],state='采用')
        self.assertEqual(write(self.c,'pref-collect',id='writer')['items'],[])

    def test_W33_same_root_no_reopen(self):
        self.finish('1')
        self.assertRaises(Block,self.start,'2',root='r1',artifact='a1',version='v1',
                          context=dict(CTX,来源='批注'))
        self.scope(allow=[{'层级':['技能']}])
        self.assertEqual(self.items(),[])
        self.scope()
        self.assertEqual(self.items(),[])

    def test_W34_single_turn_superseded(self):
        k,b,p=self.prepare()
        report(self.c,k,b)
        self.start('2',root='r1',artifact='a1',revision=2)
        self.assertEqual(verify(self.c,k,b,**p)['votes'],0)
        self.assertEqual(self.items(),[])

    def test_W40_ignore_late_on_resume(self):
        k,b,p=self.prepare()
        self.send('Stop')
        self.assertEqual(report(self.c,k,b)['votes'],0)
        stats=self.c.request('work-status',dict(id='writer'))['stats']
        self.assertEqual((stats['missing'],stats['stopped']),(1,1))
        resumed=self.start('2',root='r1',artifact='a1',version='v1')
        self.send(n='2')
        report(self.c,resumed,b)
        self.assertEqual(verify(self.c,resumed,b,**p)['votes'],0)
        self.assertEqual(self.items(),[])

    def test_W41_unchanged_does_not_count_as_missing(self):
        k=self.start()
        self.send()
        report(self.c,k,None)
        self.send('Stop')
        s=self.c.request('work-status',{'id':'writer'})
        self.assertEqual(s['stats']['missing'],0)
        self.assertEqual(self.state()[0]['status'],'无信号')

    def test_W42_supplementary_route(self):
        self.scope(allow=[{'层级':['专项规范','技能']}])
        for n,level in enumerate(('专项规范','技能')):
            k,b,p=self.prepare(str(n),context=dict(CTX,层级=level))
            report(self.c,k,b)
            result=verify(self.c,k,b,**p)
            self.assertEqual(result['items'][0]['status'],'待专项核对')
        self.assertEqual(self.items(),[])
        self.assertEqual(len(self.c.request('work-status',dict(id='writer'))['routes']),2)

    def test_W43_no_stale_aggregate(self):
        from datetime import timedelta
        k,b,p=self.prepare()
        report(self.c,k,b)
        self.day+=timedelta(days=3)
        self.assertEqual(verify(self.c,k,b,**p)['votes'],0)
        self.assertEqual(self.items(),[])
        self.assertEqual(self.state(),[])

    def test_W44_multi_scene(self):
        from sesas.working import begin
        from test_agents import enroll
        area=dict(domain='设计',ability='校对',scene='表单')
        enroll(self.c,i='second',areas=[A,area])
        base=dict(id='second',sources=['Codex','要求'],directory=str(self.root),area=A)
        write(self.c,'pref-grant',**base)
        scope=dict(id='second',mode='仅建议',allow=[{'领域':['设计','写作']}],exclude=[],
                   actions=['读取','学习','生成'],budget=self.policy['budget'])
        write(self.c,'work-scope',**scope)
        args=dict(session='侧端',turn='1',root='独立',artifact='表单',stage='检查',
                  version='v1',context=dict(CTX,领域='设计',能力='校对',场景='表单'))
        self.assertRaises(Block,begin,self.c,'second',**args)
        write(self.c,'pref-grant',**base,areas=[A,area])
        self.assertIsNone(begin(self.c,'second',**args))
        write(self.c,'work-scope',**scope)
        self.assertTrue(begin(self.c,'second',**args))
        self.assertRaises(Block,write,self.c,'pref-grant',**base,areas=[A,dict(area,scene='未登记')])

    def test_W45_recovery_with_new_receipt(self):
        k,b,p=self.prepare()
        report(self.c,k,b)
        self.send('Stop')
        self.assertEqual(verify(self.c,k,b,**p)['votes'],0)
        self.assertIn('rule',self.finish('2',root='r1',artifact='a1',revision=2))
        self.assertEqual(self.items()[0]['tasks'],1)
