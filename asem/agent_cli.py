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
        host=Client(a.home,a.user,a.project,sources=sources,manuals=manuals)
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
    states.update(review='须复核额外成本')
    def translate(value):
        if isinstance(value,list):
            return [translate(v) for v in value]
        if isinstance(value,dict):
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
                value=dict(value,decision={'pass':'通过','review':'须复核','block':'已拦截'}.get(value['decision'],value['decision']))
            return {names.get(k,k):states.get(v,v) if k in ('status','regression') else
                    labels.get(v,v) if k in ('source','cost') and isinstance(v,str) else translate(v)
                    for k,v in value.items()}
        return value
    return translate(result)
