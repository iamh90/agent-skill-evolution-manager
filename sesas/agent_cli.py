"""本机协议。每次从标准输入读取一份 JSON，不监听网络端口。"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from .agents import Client, Developer, SkillSource, local_text
from .core import require
from .evaluate import unique_fields
from .evaluate import METER_LABELS,comparison_summary


def run(a):
    if a.cmd=='agent-demo':
        require(not a.apply and not a.digest,'离线演示无需额外授权',2)
        if getattr(a,'working',False):
            from .workbench import demo as work_demo
            return work_demo()
        if a.preferences:
            from .preferences import demo as preference_demo
            return preference_demo()
        if a.history:
            from .retrospective import demo as past_demo
            return past_demo()
        if a.native:
            from .standard_changes import demo as native_demo
            return native_demo(standalone=True)
        if a.standards:
            from .standard_changes import demo as standard_demo
            return standard_demo()
        if a.revisions:
            from .revisions import demo as revision_demo
            return revision_demo()
        return demo()
    if a.cmd=='developer':
        host=Developer(a.home)
    else:
        sources={}
        if a.skill_home or a.skill_id or a.skill_project:
            require(a.skill_home and a.skill_id,'只读引用需要明确的来源库和 Skill 实例编号',2)
            sources['skill']=SkillSource(a.skill_home,a.skill_id,a.skill_project)
        links=getattr(a,'manual',None) or []
        manuals=dict(links)
        require(len(manuals)==len(links),'同一实例只能绑定一份说明',2)
        library=None
        if a.standard or a.write_standard:
            from .standards import Library,Source
            grants=set(a.write_standard or [])
            files={k:Source(Path(path),scope,scene,k in grants) for k,scope,scene,path in a.standard or []}
            require(len(files)==len(a.standard or []) and grants<=files.keys(),'规范别名重复或授权目标不存在',2)
            library=Library(a.user,a.project,files)
        past=None
        if a.history_file:
            from .retrospective import Grant
            source,since,until,path=a.history_file
            require(a.op=='past-import','只在明确导入历史时绑定文件',3)
            past=Grant(a.user,a.project,source,since,until,Path(path),a.history_purpose)
        host=Client(a.home,a.user,a.project,sources=sources,manuals=manuals,standards=library,past=past)
    raw=b'' if sys.stdin.isatty() else sys.stdin.buffer.read(262145)
    require(len(raw)<=262144,'输入过大，最多 256 KiB',2)
    payload=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique_fields) if raw.strip() else {}
    require(type(payload) is dict,'标准输入应为单个 JSON 对象',2)
    return host.request(a.op,payload,apply=a.apply,digest=a.digest)


def demo():
    """实际调用两个独立的离线执行器。快捷审核函数仅可用于临时示例。"""
    with TemporaryDirectory(prefix='离线智能体 ') as folder:
        users=[Client(Path(folder).resolve()/'vault',who,'示例') for who in ('甲','乙')]
        area=dict(domain='开发',ability='汇总',scene='交付')
        def fixture(client,op,**body):
            preview=client.request(op,body)
            require(preview.get('status')!='blocked','演示未通过回归')
            return client.request(op,body,apply=True,digest=preview['digest'])

        for client in users:
            fixture(client,'register',id='writer',name='记录员',kind='agent',platform='local',
                    mode='review',access='owned',areas=[area],author='原版',confirm=False)
        def task(client,key):
            return client.invoke('writer',key,area,'检查通过\n明细可查',local_text,capture=True)

        first,other=users
        original=task(first,'第一次')
        feedback=fixture(first,'feedback',receipts=[original['receipt']],step='汇总',cause='缺失',
                         note='记住这次改动：汇总只给首行结论',key='format',value='brief',stage='用户认可')
        pending=task(first,'待审')
        fixture(first,'case',id='writer',area=area,family='新样例',input='任务完成\n共两项',
                expect=dict(output='任务完成'))
        decision=fixture(first,'enable',id='writer',rule=feedback['rule'])
        after=task(first,'下一次')
        untouched=task(other,'独立用户')
        fixture(first,'pause',id='writer',rule=feedback['rule'])
        paused=task(first,'已暂停')
        require(original['output']==pending['output']==untouched['output']==paused['output']
                and after['output']=='检查通过' and original['version']!=after['version'],
                '演示行为与预期不符',5)
        return dict(before=original['output'],pending=pending['output'],after=after['output'],
                    other=untouched['output'],paused=paused['output'],passed=decision['test']['passed'],
                    comparison=decision['test']['comparison'])


def display(result):
    names=dict(before='变更前',after='变更后',other='另一位用户',paused='暂停后或失效引用',
        pending='待审',passed='回归通过',status='状态',version='版本',previous='原版本',author='作者版本',
        generation='授权批次',digest='审核摘要',id='编号',name='名称',applied='已写入',test='测试',
        items='清单',kind='类型',profile='设置',head='当前版本',base='原始策略',mode='学习方式',tools='工具清单',
        access='接入权限',receive='允许接收公共检查',share='允许共享',areas='适用范围',enabled='可用',
        minimum='学习门槛',holdout='保留组门槛',platform='平台',confirm='需要确认',policy='执行策略',
        format='格式',prompt='提示',workflow='流程',tool='执行者',check='结果检查',area='场景范围',
        ability='能力',scene='场景',domain='领域',receipt='执行凭据',target='目标',references='本次引用',
        refs='引用',snapshot='执行快照',tasks='独立任务',rule='经验编号',rules='经验',cases='用例',
        reason='原因',warning='提示',failures='未通过项',metrics='逐项比较',groups='保留组数',
        improved='有改进的用例',controls='强制确认复核数',family='用例组',split='集合',metric='指标',
        proof='来源',scope='范围',value='内容',issue='问题',issues='共性问题',users='用户数',active='生效版',
        created='新增',monthly='本月复核',weekly='本周整理',alerts='需核对',last='上次整理')
    states=dict(candidate='待审核',pending='继续积累',ignored='不记录',blocked='禁止启用',
            unconfirmed='待核实',ambiguous='归属不明',recorded='已登记',existing='已存在',
            accepted='回归通过',revoked='已撤销',granted='同意共享',contributed='已汇总')
    names.update(layout='段落位置',clues='待核线索',category='分类',correction='反向纠正',
                 recognized='明确认可',saved_steps='可省步骤',motive='动机',host='已收到的事件',
                 since='授权起点',difference='差异',recovery='恢复方式',votes='计票',types='变化类型')
    states.update({'notice-last':'声明置末','notice-first':'声明置首','deadline-first':'截止日期置首',
                   'deadline-last':'截止日期置末','off':'已关闭','trial':'仅在隔离输入试用'})
    names.update(METER_LABELS)
    names.update(count='次数',level='采用依据',revision='修改编号',history='修改过程',subject='对象',
                 chosen_by='数值来源',corrected='后续要求再改',verified='核实通过',direction='修改方向',
                 role='职责',manual='手改统计',behavior='行为来源',rework='返工次数',verdict='效果判断',
                 impact='后续汇总',duplicate='重复事件',changed='实质变化',live='宿主实测',replay='隔离回放',
                 button='按钮',evidence='学习任务数',controls_passed='正反例通过',details='保留明细',
                 from_revision='源于修改过程',before_hash='原稿摘要',artifact='成果摘要',regression='退化拦截')
    names.update(modifier='修改者',verified='已核实',decision='效果与成本判断')
    states.update(compared='已对比',duplicate='重复事件',redirected='须先处理现有问题')
    names.update(counts='行为计数',missed='遗漏',wasted='无效调用',false_offers='误推荐',
                 conditions='条件摘要',named='须点名',source='证据类别')
    states.update(native='沿用宿主')
    names.update(found='匹配',offers='可选建议',ready='可调用',group='同类功能',title='功能',
                 benefit='收益',executed='已执行',interactive='支持交互',can_call='宿主支持调用',
                 prompts='建议批次',questions='询问批次',stamp='说明与版本摘要',requires='依赖',
                 permissions='所需权限',goals='适用目标',exclude='排除',restricted='需单独处理',
                 possible_misses='待核遗漏',reaction='用户反馈',cost='成本核对',learning='学习结果',
                 earlier='提前建议的功能')
    states.update(indexed='已索引',removed='已停用索引',discovered='已发现',unsupported='宿主不支持',
                  dependency='缺少依赖',denied='无权调用',conflict='策略冲突',unavailable='不可用',
                  review_required='须另行确认',deferred='稍后判断',offered='已列为建议',selected='用户已选',
                  declined='已拒绝',ready='可调用',claimed='已发起，结果待核实',executed='已执行',
                  verified='已验证有效',ineffective='未验证有效')
    states.update(review='须复核额外成本',unchanged='不修改',stale='引用已失效',advisory='只提供建议',
                  found='已找到',empty='未找到')
    names.update(removed='减少的重复条款',diffs='逐文件差异',files='相关文件',file='文件',basis='依据摘要',
                 line='行号',authority='保留正文位置',scope='适用范围',reads='本轮读取正文数',ref='条款引用',
                 clauses='条款数',duplicates='重复数',entry_bytes='入口字节数',protected='受保护',
                 related='相关来源',details='详情',effect='预期作用',exceptions='保留的例外',slot='引用编号',
                 change='变更编号',loaded='已加载',read='已查阅',timely='及时查阅',planned='已安排执行',
                 entry='读取方式',available='具备条件',eligible='可进入学习',standards='规范月度复核',
                 retained='保留条款数',exclusions='例外条款数',affected='受影响目标',reports='配对结果',
                 worse='退化任务',better='改善任务',unknown='证据不足任务',existing='已有依据',more='还有其他结果')
    names.update(preserved='保留后续修改的文件',undone='已撤销',current='在文件版本顶端',intent='意图',
                 keep_task='保留当前任务',authorized='已授权',ask='需要核对',index='仅有索引',summary='仅有摘要',
                 rejected='不符合范围或条件',added='本次新增',excluded='停用指纹数',blind_input='盲题输入',
                 depends='相关依赖',proof='最近核验摘要',registered='登记日期',state='状态',effort='用户成本',
                 repeats='重复解释',interventions='主动介入',approvals='必要审批完成数',required='必要审批数',
                 wait_ms='用户等待毫秒',background_ms='后台毫秒',first_pass='首次通过',
                 organize_ms='整理毫秒',lookup_ms='检索毫秒',test_ms='测试毫秒',retry_ms='重试毫秒',
                 regression='退化',original_version='原变更版本',current_version='当前版本')
    names.update(native_gaps='独立使用缺口',gaps='发现旧编号数',repeated='重复提示数',managed='接入自进化系统',
                 detached='分离后',document='专项正文',fields='核对内容',review='验证边界',native_pending='待核对独立文档',
                 reused='复用已有正文',subjective='主观偏好',topic_bytes='专项字节数',retired='已失效',
                 documents='正文处数',external='外部副本',other_copies='其他待核对文件',native_option='独立使用')
    # 仅转换中文显示，结构化返回的键与条件编号不变。
    if isinstance(result,dict) and (any(k in result for k in (
            'routes','arms','approval_required','route','allow','turns','extra_calls'))
            or set(result)=={'active','items'}):
        names.update(active='协作开启',bound='绑定轮次',turns='短期记录',routes='待核去向',
                     actions='允许动作',separate='本入口未开放',stats='计数',events='事件',
                     stopped='已停止轮次',eligible='应核对回传的轮次',missing='缺回传数',
                     missing_rate='缺回传比例',verified='已核对数',late='迟到',ref='方向摘要',
                     approval_required='须另行审批',can_auto_apply='允许直接采用',matched='范围匹配',
                     approval='批准记录',ticket='核对编号',route='去向',skill='技能',level='层级',
                     change='建议变化',date='日期',votes='计票数',extra_calls='额外模型调用',
                     allow='纳入',exclude='排除',max_ms='单项毫秒上限',max_tokens='单项用量上限',
                     require_usage='要求真实用量',epoch='授权批次',grant='来源授权',budget='预算',
                     arms='同题对照',native='原生对照',legacy='兼容对照',pairs='配对数',
                     unpaired='未配对数',n='可比较数',delta='变化量',automatic='自动采用',
                     decision='结论',elapsed_ms='总毫秒',input_tokens='输入用量',output_tokens='输出用量',
                     calls='调用次数',timely='及时发现',missed='漏提取',wrong='误提取',effect='效果达标',
                     repeated='重复动作',unnecessary='无效操作',unexecuted='未执行',partial='未完整执行',
                     incorrect='执行错误',expired='失效经验',cross_scope='越界',skill_miss='漏调技能',
                     wrong_skill='误调技能',conflict='冲突',repeat_question='重复询问',recurrence='后续复发',
                     recovered='已恢复',adoptable='满足采用条件',missed_approval='遗漏审批',
                     missed_recall='漏召回',wrong_recall='误召回',repeated_explanation='重复解释',
                     duplicated='重复输入',wrong_cause='归因错误',extra_work='额外工作',
                     required_approvals='必要审批',questions='询问次数',steps='操作步骤',
                     corrections='纠正次数',rework='返工',retries='重试次数')
        states.update(active='已开启',off='已关闭',no_change='没有变化')
    def translate(value):
        if isinstance(value,list):
            return [translate(v) for v in value]
        if isinstance(value,dict):
            if 'pairs' in value and 'unpaired' in value and 'metrics' in value:
                metrics=value['metrics']
                visible={k:v for k,v in metrics.items() if v['n']}
                value=dict(value,metrics=visible,缺少双侧记录的指标数=len(metrics)-len(visible))
            if 'document' in value and 'entry' in value:
                value=dict(value,原生入口=value['entry'],未查阅文档的分离对照=value['detached'])
                del value['detached']
                del value['entry']
            if 'added' in value and 'blind_input' in value:
                value=dict(value,重复导入新增=value['added'])
                del value['added']
            if 'diffs' in value and value.get('status')=='ready':
                value=dict(value,status='已按批准写回' if value.get('applied') else '通过，须批准后写回')
            if 'ticket' in value and 'advice' in value:
                value=dict(value,decision={'pass':'成本符合','review':'等待成本复核','block':'禁止采用'}[value['decision']])
            if 'comparison' in value and value['comparison']:
                value=dict(value,对照摘要=comparison_summary(value['comparison']))
                if value.get('source')=='replay':
                    value['对照摘要']=value['对照摘要'].replace('宿主记录','隔离回放')
                    value['comparison']=dict(value['comparison'])
                    value['comparison']['隔离回放用量']=value['comparison'].pop('usage')
            if 'answers' in value or ('items' in value and isinstance(value['items'],dict) and
                                      value.get('executed') is False):
                value=dict(value,items={k:states.get(v,v) for k,v in value['items'].items()})
            labels={'replay':'隔离回放','live':'宿主实测','within':'未超限','over':'超限','unknown':'未知'}
            if 'decision' in value and isinstance(value['decision'],str):
                value=dict(value,decision={'pass':'通过','review':'须复核','block':'已拦截',
                      'gain':'有改善','same':'无变化','unknown':'证据不足'}.get(value['decision'],value['decision']))
            return {names.get(k,k):states.get(v,v) if k in ('status','regression') and isinstance(v,str) else
                    labels.get(v,v) if k in ('source','cost') and isinstance(v,str) else translate(v)
                    for k,v in value.items()}
        return value
    return translate(result)
