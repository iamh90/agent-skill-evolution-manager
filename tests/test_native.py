"""L 组。仅操作临时资料。用例不依赖外部智能体或付费服务。"""
from datetime import timedelta
import sys
import unittest
from unittest.mock import patch

from sesas import standard_changes as sc
from sesas.agents import Client
from sesas.core import Block
from sesas.standards import Library, Source
from test_agents import A,B,write,call,enroll,case,teach
from test_cost import pair
import test_standards as j


class Native(unittest.TestCase):
    setUp=j.Standards.setUp
    client=j.Standards.client
    feed=j.Standards.feed
    proposal=j.Standards.proposal

    def ready(self,old=True,**extra):
        self.p=self.proposal(**extra)
        self.ref=dict(id='writer',rule=self.p['rule'])
        if old:
            self.old=write(self.c,'norm-adopt',**self.p)
            self.original=self.main.read_bytes()
        self.p.update(private=True,target='专项')
        return self.p

    def migrate(self,**kw):
        self.plan=write(self.c,'norm-native',**self.ready(**kw))
        return self.plan['change']

    def status(self,c=None):
        return (c or self.c).request('norm-status')['items'][0]

    def test_L01_legacy_and_targeted_next_task(self):
        p=self.ready(strength='轻微',alternatives=['list'],verify='核对摘要行数',counterexample='明细保留原文')
        preview=self.c.request('norm-native',p)
        self.assertEqual(set(preview['diffs']),{'入口','专项'})
        self.assertEqual(self.main.read_bytes(),self.original)
        self.assertFalse(self.other.exists())
        self.c.request('norm-native',p,apply=True,digest=preview['digest'])
        text=self.other.read_text()
        for value in ('轻微','改为列表','核对摘要行数','明细保留原文','仅保留首行'):
            self.assertIn(value,text)
        self.assertNotIn('〔规范',self.main.read_text())
        self.assertNotIn(str(self.root),text+self.main.read_text())
        self.assertNotIn(p['rule'],text+self.main.read_text())
        self.assertEqual(call(self.c,capture=False)['output'],'甲')
        self.assertEqual(call(self.c,a=B,capture=False)['output'],'甲\n乙')
        self.assertEqual(self.status()['status'],'一致')
        self.assertEqual(self.c.request('norm-status')['reads'],0)

    def test_L02_weekly_once(self):
        self.ready()
        for _ in range(2):
            self.assertEqual(len(self.c.request('norm-organize')['native_gaps']),1)
        result=write(self.c,'norm-organize')
        self.assertEqual(result['native_gaps'][0]['rule'],self.p['rule'])
        for days in (0,7,30):
            self.today+=timedelta(days=days)
            self.assertEqual(write(self.c,'norm-organize')['native_gaps'],[])
        self.assertEqual(len(self.c.request('norm-gaps')['items']),1)
        self.assertEqual(self.main.read_bytes(),self.original)
        write(self.c,'norm-native',**self.p)
        self.assertFalse(self.c.request('norm-gaps')['items'])

    def test_L03_no_grant_no_write(self):
        self.ready()
        c=self.client(access=False)
        self.assertEqual(c.request('norm-native',self.p)['status'],'advisory')
        with self.assertRaises(Block):
            write(c,'norm-native',**self.p)
        with self.assertRaises(Block):
            write(self.c,'norm-native',**dict(self.p,private=False))
        with self.assertRaises(Block):
            self.c.request('norm-native',self.p,digest='0'*64,apply=True)
        self.assertEqual(self.main.read_bytes(),self.original)
        self.assertFalse(self.other.exists())

    def test_L04_repetition_and_no_extra_body(self):
        self.migrate()
        raw=self.other.read_bytes()
        for _ in range(4):
            self.assertEqual(self.c.request('norm-native',self.p)['status'],'unchanged')
        self.assertEqual(raw,self.other.read_bytes())
        self.assertEqual(len(self.main.read_text().splitlines()),1)

    def test_L05_owner_and_scope(self):
        self.ready()
        with self.assertRaises(Block):
            self.client(scope='global').request('norm-native',self.p)
        with self.assertRaises(Block):
            self.client(other='topic',scene='其他').request('norm-native',self.p)
        for who,project in (('甲','其他'),('乙','项目')):
            with self.assertRaises(Block):
                Client(self.home,who,project,standards=self.c.standards)
        self.assertFalse(self.other.exists())

    def test_L06_manual_change_never_overwritten(self):
        self.migrate()
        self.other.write_bytes(self.other.read_bytes().replace('仅保留首行'.encode(),'原文照录'.encode()))
        current=self.other.read_bytes()
        self.assertEqual(self.status()['status'],'正文变化')
        self.assertFalse(self.status()['managed'])
        self.assertEqual(call(self.c,capture=False)['output'],'甲\n乙')
        for op,p in [('norm-native',self.p),('norm-native',dict(self.p,reconnect=True)),
                     ('norm-retire',dict(self.ref,reason='撤回'))]:
            with self.assertRaises(Block):
                write(self.c,op,**p)
        self.assertEqual(self.other.read_bytes(),current)

    def test_L07_moved_or_deleted(self):
        self.migrate()
        moved=self.root/'移位.md'
        self.other.rename(moved)
        self.assertEqual(self.status()['status'],'原件缺失')
        c=Client(self.home,'甲','项目',standards=Library('甲','项目',
                 {**self.c.standards.sources,'另一份':Source(moved)}))
        self.assertEqual(self.status(c)['status'],'疑似移动')
        with self.assertRaises(Block):
            write(c,'norm-native',**dict(self.p,reconnect=True))
        self.assertFalse(self.other.exists())

    def test_L08_reconnect_untouched_body(self):
        self.migrate()
        self.main.write_bytes(self.main.read_bytes()+'- 保持目录清晰。\n'.encode())
        self.assertEqual(self.status()['status'],'其他内容变化')
        prior=self.main.read_bytes()
        self.assertFalse(self.status()['managed'])
        result=write(self.c,'norm-native',**dict(self.p,reconnect=True))
        self.assertFalse(result['files'])
        self.assertEqual(prior,self.main.read_bytes())
        self.assertTrue(self.status()['managed'])

    def test_L09_detach_and_rejoin(self):
        self.migrate()
        original=self.main.read_bytes(),self.other.read_bytes()
        write(self.c,'norm-exit',**self.ref,intent='保留')
        self.assertEqual(call(self.c,capture=False)['output'],'甲\n乙')
        self.assertTrue(self.status()['detached'])
        self.assertEqual(original,(self.main.read_bytes(),self.other.read_bytes()))
        write(self.c,'norm-native',**dict(self.p,reconnect=True))
        self.assertEqual(call(self.c,capture=False)['output'],'甲')

    def test_L10_restore_only_selected_change(self):
        self.other.write_bytes('原有专项\r\n'.encode('utf-8-sig'))
        change=self.migrate()
        self.main.write_bytes(self.main.read_bytes()+'- 后续手改。\n'.encode())
        self.other.write_bytes(self.other.read_bytes()+'# 其他要求\r\n- 后续手改。\r\n'.encode())
        write(self.c,'norm-undo',id='writer',change=change)
        self.assertEqual(self.main.read_bytes(),self.original+'- 后续手改。\n'.encode())
        self.assertEqual(self.other.read_bytes(),'原有专项\r\n# 其他要求\r\n- 后续手改。\r\n'.encode('utf-8-sig'))
        self.assertEqual(call(self.c,capture=False)['output'],'甲')
        with self.assertRaises(Block):
            write(self.c,'norm-undo',id='writer',change=change)

    def test_L11_restore_intent(self):
        self.migrate()
        write(self.c,'norm-exit',**self.ref,intent='恢复原状')
        self.assertEqual(self.main.read_bytes(),self.original)
        self.assertFalse(self.other.exists())
        self.assertEqual(call(self.c,capture=False)['output'],'甲')

    def test_L12_forget_and_rollback(self):
        change=self.migrate()
        write(self.c,'norm-retire',**self.ref,reason='遗忘')
        self.assertNotIn('仅保留首行',self.other.read_text())
        self.assertNotIn('校验.md',self.main.read_text())
        with self.assertRaises(Block):
            write(self.c,'norm-undo',id='writer',change=change)
        self.assertEqual(call(self.c,capture=False)['output'],'甲\n乙')
        with self.c.vault.open() as db:
            self.assertFalse(db.get('rule',self.p['rule']))
            self.assertFalse(any('仅保留首行' in str(event) for _,event in db.rows('norm_event')))

    def test_L13_correction_preserves_other_content(self):
        self.migrate()
        self.other.write_bytes(self.other.read_bytes()+'# 其他\n- 保留其他要求。\n'.encode())
        write(self.c,'norm-retire',**self.ref,reason='误读更正')
        self.assertEqual(self.other.read_text(),'# 其他\n- 保留其他要求。\n')
        self.assertFalse(self.main.read_text().strip())
        self.assertEqual(self.c.request('norm-gaps')['items'],[])

    def test_L14_revoke_warning_and_later_cleanup(self):
        self.migrate()
        result=write(self.c,'revoke',rule=self.p['rule'],reason='撤回')
        self.assertEqual(result['native_pending'],['writer'])
        self.assertTrue(self.status()['retired'])
        p=dict(self.ref,reason='撤回')
        self.assertEqual(self.client(access=False).request('norm-retire',p)['status'],'advisory')
        self.assertIn('仅保留首行',self.other.read_text())
        with self.assertRaises(Block):
            write(self.c,'norm-exit',**self.ref,intent='恢复原状')
        result=write(self.c,'norm-retire',**p)
        self.assertIn('副本',result['warning'])
        self.assertFalse(self.other.read_bytes())

    def test_L15_upgrade_and_conflict(self):
        self.migrate()
        raw=self.other.read_bytes()
        for old,new in (('v1','v2'),('v2','v3')):
            write(self.c,'upgrade',id='writer',previous=old,author=new,base={'workflow':['strip']})
        with self.assertRaises(Block):
            write(self.c,'upgrade',id='writer',previous='v3',author='v4',base={'format':'list'})
        self.assertEqual(self.other.read_bytes(),raw)
        self.assertEqual(call(self.c,capture=False)['output'],'甲')
        write(self.c,'norm-exit',**self.ref,intent='恢复原状')
        self.assertEqual(self.main.read_bytes(),self.original)

    def test_L16_concurrent_author_edit(self):
        p=self.ready()
        view=self.c.request('norm-native',p)
        self.other.write_text('后来改过')
        with self.assertRaises(Block):
            self.c.request('norm-native',p,digest=view['digest'],apply=True)
        self.assertEqual(self.other.read_text(),'后来改过')
        self.assertEqual(self.main.read_bytes(),self.original)

    def test_L17_partial_publish_rolls_back(self):
        p=self.ready()
        orig=sc._swap
        def fail(src,before,after):
            if src.path==self.main:
                raise OSError('模拟第二份写回失败')
            orig(src,before,after)
        with patch.object(sc,'_swap',fail),self.assertRaises(OSError):
            write(self.c,'norm-native',**p)
        self.assertEqual(self.main.read_bytes(),self.original)
        self.assertFalse(self.other.exists())
        self.assertFalse(self.c.request('norm-status')['items'])

    def test_L18_projection_cost_review(self):
        p=self.ready(False)
        q=self.c.request('norm-native',p)
        report=q['test']['comparison']
        self.assertIsNone(report['usage'])
        self.assertEqual(report['model_calls'],0)
        write(self.c,'measure',id='writer',authorized=True,ticket=report['ticket'],pairs=[pair()])
        fresh=self.c.request('norm-native',p)
        self.assertEqual(fresh['status'],'review')
        self.assertFalse(self.main.exists())
        write(self.c,'norm-native',**p,review_digest=fresh['test']['comparison']['review_digest'])
        self.assertTrue(self.status()['managed'])

    def test_L19_cost_hard_block(self):
        p=self.ready(False)
        ticket=self.c.request('norm-native',p)['test']['comparison']['ticket']
        write(self.c,'measure',id='writer',authorized=True,ticket=ticket,
              pairs=[pair(),pair('退化',first=True,last=False,tokens=70000)])
        self.assertEqual(self.c.request('norm-native',p)['status'],'blocked')
        with self.assertRaises(Block):
            write(self.c,'norm-native',**p)
        self.assertFalse(self.main.exists())

    def test_L20_scope_exception_needs_control(self):
        p=self.ready(False,**{'except':['明细']})
        with self.assertRaises(Block):
            write(self.c,'norm-native',**p)
        case(self.c,family='明细反例',flags=['明细'],expect={'output':'甲\n乙'})
        write(self.c,'norm-native',**p)
        self.assertEqual(call(self.c,flags=['明细'],capture=False)['output'],'甲\n乙')
        self.assertIn('例外 明细',self.other.read_text())


    def shared(self):
        for name in ('排版','汇总','旁观'):
            enroll(self.c,name,kind='skill',areas=[A,B],mode='observe' if name=='旁观' else 'review')
        for n,i in enumerate(['排版','汇总','排版','汇总','排版']):
            result=teach(self.c,call(self.c,i,task='协作'+str(n))['receipt'],key='workflow',
                         value=['dedupe'],scope='domain',generalizable=True,note='去掉重复行')
        self.rid=result['rule']
        for name in ('排版','汇总'):
            case(self.c,name,input='甲\n甲\n乙',expect={'output':'甲\n乙'})
            case(self.c,name,family='跨领域',area=B,input='一\n一',expect={'output':'一\n一'})
        return dict(rule=self.rid,file='入口',target='专项',private=True)

    def test_L21_shared_one_authority(self):
        p=self.shared()
        first=write(self.c,'norm-native',id='排版',**p)
        second=write(self.c,'norm-native',id='汇总',**p)
        self.assertTrue(second['impact']['reused'])
        self.assertEqual(self.other.read_text().count('# 交付检查执行顺序'),1)
        for name in ('排版','汇总'):
            self.assertEqual(call(self.c,name,payload='一\n一',capture=False)['output'],'一')
        with self.assertRaises(Block):
            write(self.c,'norm-native',id='旁观',**p)
        with self.assertRaises(Block):
            write(self.c,'norm-undo',id='排版',change=first['change'])
        write(self.c,'norm-undo',id='汇总',change=second['change'])
        self.assertEqual(call(self.c,'排版',payload='一\n一',capture=False)['output'],'一')
        self.assertEqual(call(self.c,'汇总',payload='一\n一',capture=False)['output'],'一\n一')
        self.assertNotIn('汇总',self.main.read_text())

    def test_L22_withdraw_shared_every_reference(self):
        p=self.shared()
        for i in ('排版','汇总'):
            write(self.c,'norm-native',id=i,**p)
        result=write(self.c,'norm-retire',id='排版',rule=self.rid,reason='撤回')
        self.assertEqual(result['details']['references'],2)
        self.assertFalse(self.main.read_bytes() or self.other.read_bytes())
        self.assertFalse(self.c.request('norm-status')['items'])

    def test_L23_ban_unapproved_phrases(self):
        p=self.ready(False,reason='内部项目备注')
        with self.assertRaises(Block):
            write(self.c,'norm-native',**p)
        self.assertFalse(self.main.exists())

    def test_L24_unapproved_abstract_preference(self):
        for n in range(3):
            r=teach(self.c,call(self.c,task='教学'+str(n))['receipt'],
                    key='prompt',value='优先轻柔淡入',note='优先轻柔淡入')
        case(self.c,expect={'prompt':'优先轻柔淡入'})
        case(self.c,family='对照',area=B,expect={'prompt':''})
        p=dict(id='writer',rule=r['rule'],file='入口',target='专项',private=True)
        with self.assertRaises(Block):
            write(self.c,'norm-native',**p)
        result=write(self.c,'norm-native',reviewed=True,**p)
        self.assertTrue(result['details']['subjective'])
        self.assertIn('审美须另验',result['details']['review'])

    def test_L25_agreement_requires_every_field(self):
        p=self.ready(False)
        self.other.write_text('# 交付检查输出格式\n- 建议 仅保留首行\n- 例外 预览\n')
        with self.assertRaises(Block):
            write(self.c,'norm-native',**p)
        self.assertFalse(self.main.exists())
        self.assertIn('预览',self.other.read_text())

    def test_L26_no_duplicate_authority(self):
        p=self.ready()
        self.other.write_text('# 旧条款\n- 交付前仅保留首行。\n')
        with self.assertRaises(Block):
            write(self.c,'norm-native',**p)
        self.assertEqual(self.original,self.main.read_bytes())

    def test_L27_existing_body_requires_explicit_removal(self):
        p=self.ready()
        text=self.c.request('norm-native',p)['diffs']['专项']
        body=''.join(row[1:] for row in text.splitlines(keepends=True) if row.startswith('+') and not row.startswith('+++'))
        self.other.write_bytes(body.encode())
        result=write(self.c,'norm-native',**p)
        self.assertEqual(result['files'],['入口'])
        self.assertEqual(self.other.read_bytes(),body.encode())
        with self.assertRaises(Block):
            write(self.c,'norm-retire',**self.ref,reason='遗忘')
        write(self.c,'norm-retire',**self.ref,reason='遗忘',include_original=True)
        self.assertFalse(self.other.read_bytes())

    def test_L28_observe_snapshot_and_rebind(self):
        self.migrate()
        path=self.root/'副本.json'
        write(self.c,'backup',path=str(path))
        clone=Client(self.root/'另一库','甲','项目',standards=self.c.standards)
        self.assertEqual(write(clone,'restore',path=str(path),current=str(self.home))['status'],'observe')
        self.assertFalse(self.status(clone)['managed'])
        write(clone,'configure',id='writer',mode='review')
        write(clone,'inherit',**self.ref,**{'from':'writer'})
        self.assertEqual(call(clone,capture=False)['output'],'甲')

    def test_L29_wrong_scope_reads_nothing(self):
        self.migrate()
        self.c.standards.cache.clear()
        self.assertEqual(call(self.c,a=B,capture=False)['output'],'甲\n乙')
        self.assertFalse(self.c.standards.cache)

    def test_L30_independent_reader_and_move(self):
        from probe_native import exercise
        evidence=exercise()
        self.assertEqual(evidence['before']['missed'],2)
        self.assertEqual(evidence['before']['retries'],2)
        for key in ('managed','standalone','moved'):
            self.assertEqual(evidence[key]['passed'],6)
            self.assertFalse(evidence[key]['retries'])
            self.assertTrue(evidence[key]['loaded']>0)
        self.assertEqual(evidence['model_calls'],0)
        self.assertIsNone(evidence['tokens'])


    def test_L31_targeted_lookup_honors_flags(self):
        p=self.ready(False,**{'except':['明细']})
        case(self.c,family='明细反例',flags=['明细'],expect={'output':'甲\n乙'})
        write(self.c,'norm-native',**p)
        query=dict(id='writer',**A)
        def find(**fields):
            return self.c.request('norm-lookup',fields)['items']
        self.assertFalse(find(scene='交付'))
        self.assertTrue(find(**query))
        self.assertFalse(find(**query,flags=['明细']))
        enroll(self.c,'另一个')
        self.assertFalse(find(id='另一个',**A))
        write(self.c,'revoke',rule=p['rule'],reason='改变偏好')
        self.assertFalse(find(**query))
        self.assertTrue(any('独立正文' in x['reason'] for x in self.c.request('norm-audit')['alerts']))

    def test_L32_natural_document_retained(self):
        p=self.ready()
        raw=('# 摘要习惯\n本项目的「writer」，仅在「开发 / 检查 / 交付」。偏好，仅保留首行。'
             '因为检查时仅保留首行。范围外保持原行为。按独立用例复核。\n').encode()
        self.other.write_bytes(raw)
        result=write(self.c,'norm-native',**p)
        self.assertTrue(result['impact']['reused'])
        self.assertIn('校验.md#摘要习惯',self.main.read_text())
        self.assertEqual(self.other.read_bytes(),raw)
        write(self.c,'norm-exit',**self.ref,intent='恢复原状')
        self.assertEqual(self.other.read_bytes(),raw)

    def test_L33_alternative_is_not_a_rejection(self):
        for n in range(3):
            result=teach(self.c,call(self.c,task='卡片'+str(n))['receipt'],key='prompt',
                         value='卡片优先淡入',alternatives=['轻微滑入'],note='适合阅读时使用')
        case(self.c,expect={'prompt':'卡片优先淡入'})
        case(self.c,family='对照',area=B,expect={'prompt':''})
        write(self.c,'norm-native',id='writer',rule=result['rule'],private=True,reviewed=True,file='入口',target='专项')
        self.assertIn('备选 轻微滑入',self.other.read_text())

    def test_L34_migration_blocked_on_sensitive_input(self):
        p=self.ready(False)
        for title in ['上传','安全','强制规范','/隐藏','审批','付款']:
            with self.assertRaises(Block):
                write(self.c,'norm-native',**p,title=title)
        self.assertFalse(self.other.exists())

    def test_L35_duplicate_discovered_in_bound_copy(self):
        self.migrate()
        elsewhere=self.root/'副本.md'
        elsewhere.write_bytes(self.other.read_bytes())
        c=Client(self.home,'甲','项目',standards=Library('甲','项目',
                 {**self.c.standards.sources,'另一份':Source(elsewhere)}))
        self.assertEqual(self.status(c)['status'],'多份正文')
        q=write(c,'norm-retire',**self.ref,reason='遗忘')
        self.assertEqual(q['details']['other_copies'],['另一份'])
        self.assertIn('仅保留首行',elsewhere.read_text())
        self.assertFalse(self.other.read_bytes())

    def test_L36_new_actor_same_name(self):
        p=self.ready()
        enroll(self.c,'另一个',name='writer')
        with self.assertRaises(Block):
            write(self.c,'norm-native',**p)
        self.assertEqual(self.main.read_bytes(),self.original)

    def test_L37_moved_rebind(self):
        self.migrate()
        folder=self.root/'宿主乙'
        folder.mkdir()
        entry,body=folder/'CLAUDE.md',folder/self.other.name
        entry.write_bytes(self.main.read_bytes())
        body.write_bytes(self.other.read_bytes())
        c=Client(self.home,'甲','项目',standards=Library('甲','项目',
                    {'入口':Source(entry),'专项':Source(body)}))
        self.assertEqual(self.status(c)['status'],'位置变化')
        self.assertEqual(call(c,capture=False)['output'],'甲\n乙')
        write(c,'norm-native',**self.p,reconnect=True)
        self.assertEqual(call(c,capture=False)['output'],'甲')
        self.assertEqual(body.read_bytes(),self.other.read_bytes())

    def test_L38_cleanup_failure_preserves_both(self):
        self.migrate()
        orig=sc._swap
        prev=self.main.read_bytes(),self.other.read_bytes()
        def fail(src,before,after):
            if src.path==self.other:
                raise OSError('模拟移除中断')
            orig(src,before,after)
        with patch.object(sc,'_swap',fail),self.assertRaises(OSError):
            write(self.c,'norm-retire',**self.ref,reason='遗忘')
        self.assertEqual(prev,(self.main.read_bytes(),self.other.read_bytes()))
        self.assertTrue(self.status()['managed'])

    def test_L39_no_action_when_no_gap(self):
        self.ready()
        write(self.c,'revoke',rule=self.ref['rule'],reason='撤回')
        self.assertFalse(write(self.c,'norm-organize')['native_gaps'])
        self.assertFalse(self.c.request('norm-gaps')['items'])

    def test_L40_revalidation_on_new_failure(self):
        p=self.ready()
        case(self.c,family='新增不适用项',input='甲\n乙\n丙',expect={'output':'甲\n乙\n丙'})
        result=self.c.request('norm-native',p)
        self.assertEqual(result['status'],'blocked')
        self.assertEqual(self.main.read_bytes(),self.original)
        self.assertFalse(self.other.exists())


    def test_L41_old_skill_marker(self):
        main=self.root/'SKILL.md'
        c=Client(self.home,'甲','项目',standards=Library('甲','项目',
                 {'技能':Source(main,'skill','交付',True),'专项':Source(self.other,'topic','交付',True)}))
        enroll(c,'整理',kind='skill',areas=[A,B])
        for index in range(3):
            r=teach(c,call(c,'整理',task='专属'+str(index))['receipt'])
        case(c,'整理')
        case(c,'整理',family='例外',area=B,expect={'output':'甲\n乙'})
        p=dict(id='整理',file='技能',rule=r['rule'])
        with self.assertRaises(Block):
            write(c,'norm-native',**p,target='专项',private=True)
        write(c,'norm-adopt',**p)
        self.assertIn('〔规范',main.read_text())
        write(c,'norm-native',**p,target='专项',private=True)
        self.assertNotIn('〔规范',main.read_text())
        self.assertEqual(call(c,'整理',capture=False)['output'],'甲')

    def test_L42_backup_and_changed_root(self):
        self.migrate()
        path=self.root/'已审副本.json'
        write(self.c,'backup',path=str(path))
        folder=self.root/'新位置'
        folder.mkdir()
        main,topic=folder/'CLAUDE.md',folder/self.other.name
        main.write_bytes(self.main.read_bytes())
        topic.write_bytes(self.other.read_bytes())
        c=Client(self.root/'新库','甲','项目',standards=Library('甲','项目',
                 {'入口':Source(main),'专项':Source(topic)}))
        write(c,'restore',path=str(path),current=str(self.home))
        with self.assertRaises(Block):
            write(c,'norm-native',**self.p,reconnect=True)
        write(c,'configure',id='writer',mode='review')
        self.assertEqual(call(c,capture=False)['output'],'甲\n乙')
        q=write(c,'norm-native',**self.p,reconnect=True)
        self.assertFalse(q['files'])
        self.assertEqual(call(c,capture=False)['output'],'甲')

    def test_L43_json_entry(self):
        import json
        import subprocess
        p=self.ready()
        command=[sys.executable,'-B','-X','utf8',str(j.APP/'run.py'),'agent','norm-native','--json',
                 '--user','甲','--project','项目','--home',str(self.home),
                 '--standard','入口','project','*',str(self.main),'--standard','专项','project','*',str(self.other),
                 '--write-standard','入口','--write-standard','专项']
        def run(*args):
            child=subprocess.run([*command,*args],input=json.dumps(p).encode(),capture_output=True,
                                 timeout=20,cwd=self.root,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.assertEqual(child.returncode,0,child.stdout.decode()+child.stderr.decode())
            return json.loads(child.stdout)['items'][0]
        view=run()
        self.assertFalse(self.other.exists())
        result=run('--apply','--digest',view['digest'])
        self.assertTrue(result['applied'])
        self.assertIn('仅保留首行',self.other.read_text())

    def test_L44_restore_already_active_policy(self):
        for n in range(3):
            result=teach(self.c,call(self.c,task='普通'+str(n))['receipt'])
        case(self.c)
        case(self.c,family='对照',area=B,expect={'output':'甲\n乙'})
        ref=dict(id='writer',rule=result['rule'])
        write(self.c,'enable',**ref)
        write(self.c,'norm-native',**ref,private=True,file='入口',target='专项')
        write(self.c,'norm-exit',**ref,intent='恢复原状')
        self.assertFalse(self.main.exists() or self.other.exists())
        self.assertEqual(call(self.c,capture=False)['output'],'甲')

    def test_L45_scope_cost_and_followup(self):
        change=self.migrate()
        row=pair(ms=8450,tokens=920)
        row['before'].update(missed=1,rework=2)
        row['after'].update(missed=0,rework=0)
        r=write(self.c,'norm-review',id='writer',change=change,authorized=True,source='replay',pairs=[row])
        self.assertEqual(r['impact']['better'],1)
        bad=pair('另一次',ms=8450,tokens=920)
        bad['before'].update(missed=0,rework=1)
        bad['after'].update(missed=1,rework=1)
        r=write(self.c,'norm-review',id='writer',change=change,authorized=True,source='replay',pairs=[bad])
        self.assertEqual(r['impact']['decision'],'block')
