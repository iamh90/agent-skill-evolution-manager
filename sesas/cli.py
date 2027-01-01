import argparse
from . import PRODUCT_NAME
from .host import *
from .restore import bind_source,extract,rebind,reconcile
from .report import report,review,rule_list
from .demo import demo
from .archive import export,restore,require_drained

class Arguments(argparse.ArgumentParser):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,allow_abbrev=False,**kwargs)
        self._positionals.title='必需参数'
        self._optionals.title='可用选项'
        for a in self._actions:
            if isinstance(a,argparse._HelpAction):
                a.help='显示帮助并退出'

    def format_help(self):
        return super().format_help().replace('usage: ','用法  ',1)

    def error(self,message):
        # Avoid reflecting arbitrary input (including private text) in structured errors.
        if 'required' in message:
            fields=message.partition('required: ')[2]
            hint='缺少必要参数'+(' '+fields if fields else '')
        elif 'invalid choice' in message:
            hint='参数值或命令无效'
        elif 'not allowed' in message:
            hint='选项不能同时使用'
        else:
            hint='命令参数不完整或未识别'
        raise Block(hint+'，运行 '+self.prog+' --help 查看用法',2)

def parse():
    base=argparse.ArgumentParser(add_help=False,argument_default=argparse.SUPPRESS)
    base.add_argument('--home',type=Path,help='独立数据目录')
    base.add_argument('--json',action='store_true',help='输出 JSON')
    base.add_argument('--apply',action='store_true',help='执行已授权写入')
    base.add_argument('--digest',help='当前预览的完整摘要')
    parser=Arguments(prog='sesas',parents=[base],formatter_class=argparse.RawDescriptionHelpFormatter,
                     description=f'SESAS · {PRODUCT_NAME}\n默认只预览，演示请运行 demo --offline')
    sub=parser.add_subparsers(dest='cmd',required=True,metavar='命令')
    def add(name,desc,*args):
        p=sub.add_parser(name,help=desc,description=desc,parents=[base])
        for arg in args:
            p.add_argument(arg)
        return p
    add('doctor','检查运行环境与宿主验证状态')
    p=add('agent','本机智能体接入，从标准输入读取 JSON。查看 list、plan、inspect 或 history','op')
    p.add_argument('--user',required=True,help='宿主已核实的匿名用户编号')
    p.add_argument('--project',required=True,help='项目分区')
    p.add_argument('--skill-home',type=Path,help='获准只读的原 Skill 资料库')
    p.add_argument('--skill-id',help='只读引用的 Skill 实例编号')
    p.add_argument('--skill-project',type=Path,help='该 Skill 限定的项目位置')
    p.add_argument('--manual',action='append',nargs=2,metavar=('编号','说明文件'),
                   help='明确获准读取的技能编号与 SKILL.md 绝对路径，可重复')
    p.add_argument('--standard',action='append',nargs=4,metavar=('别名','范围','场景','文件'),
                   help='绑定获准读取的规范，范围 global/project/topic/skill，场景可用 *')
    p.add_argument('--history-purpose',choices=['初始化','补漏','回测','长期趋势'],default='初始化',
                   help='历史用途须与本次脱敏输入中的用途相同')
    p.add_argument('--history-file',nargs=4,metavar=('来源','起日','止日','脱敏文件'),
                   help='仅为本次预览或导入指定脱敏资料与日期，不扫描会话')
    p.add_argument('--write-standard',action='append',metavar='别名',help='仅允许本次审阅的指定文件写回')
    add('developer','本机公共改进审核。支持 summary、propose、publish、retire 和 rollback','op')
    p=add('agent-demo','离线对比两位用户实际执行的结果')
    p.add_argument('--offline',action='store_true',required=True)
    modes=p.add_mutually_exclusive_group()
    modes.add_argument('--working',action='store_true',help='演示当前任务的合成回传、交付核验和独立任务采用')
    modes.add_argument('--preferences',action='store_true',help='回放十二项无主动纠正的合成任务、试用及撤回')
    modes.add_argument('--history',action='store_true',help='演示按范围预览历史和隔离盲题')
    modes.add_argument('--native',action='store_true',help='演示旧编号、独立正文与退出保留')
    modes.add_argument('--standards',action='store_true',help='演示新建规范、去重并撤销')
    modes.add_argument('--revisions',action='store_true',help='演示连续修改、采用、独立验收和后续复核')
    add('scan','扫描指定目录，默认查找用户和项目入口').add_argument('roots',nargs='*')
    add('demo','运行双技能离线演示').add_argument('--offline',action='store_true',required=True)
    p=add('adopt','预览或接管独占、可写的技能目录','path')
    for flag in ('source','ref','project','sub'):
        p.add_argument('--'+flag,default='')
    p.add_argument('--network',action='store_true',help='允许获取指定公开 GitHub 来源')
    p=add('bind-source','补录原始提交，或核实已移动的来源','id','source','ref')
    p.add_argument('--relocate',action='store_true',help='新来源须能还原已记录的同一提交和全树')
    p.add_argument('--network',action='store_true')
    p.add_argument('--sub',default='')
    p=add('group','查看、保存或移除固定成员清单，分组不自动共享经验')
    p.add_argument('op',choices=['list','save','remove'])
    p.add_argument('name',nargs='?',help='匿名分组名称')
    p.add_argument('--members',nargs='+',help='按空格列出全部实例编号')
    p=add('policy','按实例或固定分组设置学习与升级策略')
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('id',nargs='?',help='单个编号或逗号分隔的多个实例编号')
    g.add_argument('--group',help='使用已核对的分组，执行前须核对变更摘要')
    p.add_argument('--learn',choices=LEARN)
    p.add_argument('--update',choices=UPDATE)
    for key,meaning in [('corrections','形成纠正建议的独立次数'),('successes','形成效果线索的独立成功次数'),
                        ('failures','提高优先级的独立失败次数'),('recoveries','失败后恢复的独立任务数'),
                        ('review_days','提示复核的天数'),('min_holdout','自动采用最少独立行为组数，不得小于 5')]:
        p.add_argument('--'+key.replace('_','-'),type=int,help=meaning+'，默认 '+str(DEFAULTS[key]))
    p=add('feedback','录入已脱敏的反馈，默认从标准输入读取','id')
    p.add_argument('--kind',default='correction',help='correction 纠正、failure 失败、recovered 修复、success 成功、temporary 临时')
    p.add_argument('--text',help='单行匿名内容，不传时从标准输入读取')
    p.add_argument('--task',default=None,help='同一任务的重试使用同一个编号')
    p.add_argument('--origin',help='分支或复述所对应的同一原始反馈编号')
    p.add_argument('--cause',choices=xp.ROUTE,help='遇到已有规范未执行或环境故障时不生成新规则')
    p.add_argument('--stage',choices=xp.STAGES,help='讨论、试用或选稿不作为已认可偏好')
    p.add_argument('--scope',choices=(*SCOPES,'turn'),default='skill')
    p.add_argument('--targets',nargs='+',help='按空格列出已核实的全部实例编号')
    p.add_argument('--remember',action='store_true',help='仅用户明确要求记录时使用，仍要审核和回归')
    p=add('profile','查看领域、能力与场景建议，确认共享范围','id')
    p.add_argument('--set',action='store_true',help='从标准输入读取多领域能力和共享选择')
    add('collaborate','从标准输入核对步骤、主辅职责、授权和反馈归属')
    p=add('sharing','查看或逐项核对跨技能经验','id')
    p.add_argument('--method',help='共享经验编号')
    p.add_argument('--review-digest',help='复核额外成本后提供的摘要')
    p.add_argument('--action',choices=('enable','pause','withdraw','rollback','revoke'),help='启用、暂停、单项撤回、回滚、整体撤回')
    add('cadence','查看本期整理、待处理条目与月度复核')
    add('organize','按积累量、周界集中整理，到期或证据足够时处理')
    add('record','从标准输入登记已核实的经验或原文索引','id')
    add('lookup','按当前实例和场景查阅有效经验','id','scene')
    add('learn','归纳待处理记录').add_argument('--pending',action='store_true')
    add('review','列出实例、规则、待审核候选和近期记录').add_argument('id',nargs='?',default='',help='仅核对这个实例')
    p=add('rules','规则列表、选用、驳回或撤销','op')
    p.add_argument('rid',nargs='?')
    p.add_argument('--instance',dest='id',default='',help='仅查看、暂停或恢复这个实例上的绑定')
    p.add_argument('--reason',default='')
    for name,title in [('check','核对上游'),('sync','生成和测试候选，保留现行版')]:
        p=add(name,title)
        g=p.add_mutually_exclusive_group(required=True)
        g.add_argument('id',nargs='?')
        g.add_argument('--all',action='store_true')
        g.add_argument('--group',help='仅对指定分组操作')
    for name,title in [('diff','查看候选差异'),('test','运行三方回放'),('approve','绑定摘要批准候选'),('deploy','发布批准的候选，多个编号用逗号分开'),('history','查询版本历史')]:
        parser_item=add(name,title,'id')
        if name=='approve':
            parser_item.add_argument('--review-digest',help='复核成本上升后提供本次成本摘要')
    add('budget','从标准输入设置当前实例的耗时和 Token 上限','id')
    add('measure','从标准输入导入当前实例已获准的配对用量','id')
    p=add('case','从标准输入添加一条断言，或列出、停用及恢复原用例','id')
    g=p.add_mutually_exclusive_group()
    g.add_argument('--list',action='store_true',help='列出所有用例和当前状态')
    g.add_argument('--retire',metavar='用例编号',help='保留记录并停用旧用例')
    g.add_argument('--restore',metavar='用例编号',help='恢复已停用的用例')
    p.add_argument('--reason',default='',help='停用或恢复的依据')
    add('rollback','恢复指定历史发布','id').add_argument('--to',required=True)
    add('report','输出中文报告').add_argument('--html',action='store_true')
    add('export','将版本和经验导出到新的压缩包','path')
    p=add('import','核对或导入备份至新目录','path')
    guard=p.add_mutually_exclusive_group()
    guard.add_argument('--current',type=Path,help='现有权威库目录')
    guard.add_argument('--epoch',default='',help='独立保存的最新治理摘要')
    p=add('extract','复制历史发布到新目录','id','release','path')
    p.add_argument('--filtered',action='store_true',help='预览排除失效规则的副本')
    p=add('rebind','核对并重新绑定恢复目录','id','path')
    p.add_argument('--filtered',action='store_true',help='只绑定排除失效规则后的已核对内容')
    p.add_argument('--project',default='',help='项目已搬迁时指定已核对的新根目录')
    add('reconcile','处理外部修改','id').add_argument('mode',choices=['inspect','import','rebuild','upstream'])
    add('recover','恢复意外中断的事务')
    add('queue','仅核对或处理排队信号，不学习、同步或发布')
    add('worker','消费队列、同步并按周期生成报告')
    add('hook','仅供宿主调用')
    add('schedule','预览或管理本机计划任务').add_argument('op',choices=['plan','enable','disable'])
    p=add('hooks','管理 Codex 钩子，信任由本人处理')
    p.add_argument('op',choices=['plan','install','remove'])
    p.add_argument('--codex-home',type=Path,required=True)
    p=add('suggest','使用已配置的本地离线模型给匿名规则提建议','id')
    p.add_argument('--model',required=True)
    p.add_argument('--calls',type=int,default=0)
    p.add_argument('--bytes',type=int,default=0,help='当天本项目请求及响应的字节上限')
    p.add_argument('--timeout',type=int,default=12,help='单次等待上限 1 至 60 秒，默认 12 秒')
    add('uninstall','停止本库管理，保留经验和审计').add_argument('--mode',choices=['keep','restore','detach'],default='keep')
    parser.set_defaults()
    a=parser.parse_args()
    if a.cmd in ('agent','developer'):
        require(hasattr(a,'home'),'须用 --home 指定独立的智能体资料目录',2)
    a.apply=getattr(a,'apply',False)
    a.digest=getattr(a,'digest','')
    if not hasattr(a,'home'):
        root=Path(os.getenv('LOCALAPPDATA',Path.home()/'.local/share'))
        a.home=root/DATA_DIRECTORY
        # 不在旧库旁悄悄新建空库，也不自动迁移或接管。
        if (a.cmd not in ('agent-demo','demo','doctor','scan','hook') and
                not (a.home/'state.sqlite3').is_file() and
                any((root/name/'state.sqlite3').is_file() for name in PRIOR_DIRECTORIES)):
            raise Block('检测到旧版资料库。请用 --home 明确指定资料目录，或备份后将原目录改为 '+DATA_DIRECTORY+'。',3)
    a.home=trusted(a.home)
    return a

def roots():
    home=Path.home()
    codex=Path(os.getenv('CODEX_HOME',home/'.codex'))
    yield home/'.agents'/'skills'
    yield codex/'skills'
    yield codex/'plugins'/'cache'
    for p in [Path.cwd(),*Path.cwd().parents]:
        yield p/'.agents'/'skills'
        if (p/'.git').exists():
            break

def preview(s,fn):
    with tempfile.TemporaryDirectory(dir=s.home.parent) as tmp:
        t=Path(tmp).resolve()
        for flag in ('sandbox','restored'):
            if (s.home/flag).exists():
                (t/flag).touch()
        with contextlib.closing(Store.memory(t,source=s)) as shadow:
            return dict(status='preview',items=fn(shadow))

def execute(a):
    cmd,home,apply=a.cmd,a.home,a.apply
    if cmd in ('agent','developer','agent-demo'):
        from .agent_cli import run
        return run(a)
    if cmd=='doctor':
        return doctor()
    if cmd=='scan':
        require(all(Path(root).is_dir() for root in a.roots),'显式指定的扫描目录不存在或无法访问',2)
        out=list(scan(a.roots or roots()))
        known={}
        if (home/'state.sqlite3').is_file():
            with contextlib.closing(Store(home,True)) as s:
                known={Path(r['path']):r for r in s.sql('select * from instances')}
        for item in out:
            row=known.get(Path(item['path']))
            if row:
                item.update(id=row['id'],source=json.loads(row['info'])['source'],learn=row['learn'],updating=row['updating'],active=row['active'])
            else:
                item.update(source='未核对',active=None)
        return out
    if cmd=='demo':
        return demo(home)
    if cmd=='hook':
        if apply:
            capture(home,json.loads(sys.stdin.buffer.read(1048576)))
        return {}
    if cmd=='import':
        return restore(home,a.path,apply,a.digest,a.current,a.epoch)
    if cmd=='hooks':
        return hooks(home,a.codex_home,a.op,apply,a.digest)
    if cmd=='schedule':
        return schedule(home,a.op,apply,a.digest)
    if cmd=='adopt':
        require(not a.project or Path(a.project).is_absolute(),'项目必须指定完整的项目目录',2)
    if cmd=='adopt' and not (home/'state.sqlite3').exists():
        from types import SimpleNamespace
        with contextlib.closing(sqlite3.connect(':memory:')) as db:
            db.execute('create table instances(path text)')
            preview_info=adopt(SimpleNamespace(home=home,sql=db.execute),a.path,a.source,a.ref,a.project,a.sub,a.network)
            if not apply:
                return preview_info
            require(a.digest==preview_info['digest'],'先核对当前数据目录、来源及接管摘要',3)
    require((home/'state.sqlite3').exists() or (cmd=='adopt' and apply and a.digest),'尚未接管技能，请先运行 scan 与 adopt 预览',3)
    with contextlib.closing(Store(home,not apply)) as s:
        require(s.version==2,'旧版数据请执行 recover --apply 自动备份后迁移',3)
        if apply and cmd!='recover':
            if cmd not in ('worker','deploy','rollback','sync','check'):
                ok=recover(s,strict=False)
                affected=set((getattr(a,'id','') or '').split(','))
                if cmd=='policy' and a.group:
                    affected.update(group_ids(s,a.group))
                if cmd in ('uninstall','export') or affected.intersection(ok.get('blocked',{})):
                    require(ok['status']=='recovered','尚有未解决的目录事务，请执行 recover')
        require(not (s.home/'restored').exists() or cmd in ('rebind','extract','history'),'备份处于隔离状态，请核对恢复目录')
        return process(a,s)

def process(a,s):
    cmd,apply=a.cmd,a.apply
    i=getattr(a,'id',None)
    ids=[i] if i else [r[0] for r in s.sql('select id from instances')]
    if cmd=='adopt':
        return adopt(s,a.path,a.source,a.ref,a.project,a.sub,a.network,apply,a.digest)
    if cmd=='bind-source':
        return bind_source(s,i,a.source,a.ref,a.sub,a.network,apply,a.digest,relocate=a.relocate)
    if cmd=='extract':
        return extract(s,i,a.release,a.path,apply,a.digest,filtered=a.filtered)
    if cmd=='rebind':
        return rebind(s,i,a.path,apply,a.digest,project=a.project,filtered=a.filtered)
    if cmd=='reconcile':
        return reconcile(s,i,a.mode,apply,a.digest)
    if cmd=='group':
        if a.op=='list':
            require(not a.members,'列举分组不能指定新成员',2)
            return groups(s,a.name)
        return change_group(s,a.op,a.name,a.members,apply,a.digest)
    if cmd=='policy':
        settings={k:getattr(a,k) for k in DEFAULTS if getattr(a,k,None) is not None}
        if a.group is not None:
            return group_policy(s,a.group,a.learn,a.update,apply,a.digest,settings)
        return policy(s,i.split(','),a.learn,a.update,apply,settings=settings)
    if cmd in ('check','sync') and a.group is not None:
        ids=group_ids(s,a.group)
    if cmd=='review':
        return review(s,i)
    if cmd in ('budget','measure'):
        raw=sys.stdin.buffer.read(262145)
        require(len(raw)<=262144,'测量记录超过 256 KiB',2)
        return skill_meter(s,i,cmd,json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique_fields),apply,a.digest)

    if cmd=='lookup':
        return xp.lookup(s,i,a.scene)
    if cmd=='profile':
        return co.profile(s,i,json.load(sys.stdin) if a.set else None,apply,a.digest)
    if cmd=='sharing':
        if a.action:
            require(a.method,'请选择共享经验编号',2)
            return co.link(s,i,a.method,a.action,apply,a.digest,a.review_digest)
        return co.options(s,i)
    if cmd=='cadence':
        return co.cadence(s)
    if cmd=='organize':
        with lock(s,'worker') if apply else contextlib.nullcontext():
            return co.organize(s) if apply else preview(s,co.organize)
    if cmd=='collaborate':
        data=json.load(sys.stdin)
        fn=lambda db:co.ingest(db,co.submit(db,data))
    elif cmd=='record':
        data=json.load(sys.stdin)
        fn=lambda db:xp.record(db,i,data)
    elif cmd=='rules':
        if a.op=='list':
            return rule_list(s,i,a.rid)

        if a.op in ('pause','resume'):
            return binding(s,i,a.rid,a.op,a.reason,apply,a.digest)
        require(not i,'单实例请用 pause 或 resume，revoke 会撤回所有目标',2)
        state={'select':'selected','reject':'rejected','revoke':'revoked'}.get(a.op)
        require(state and a.rid,'使用 list、select、reject、pause、resume 或 revoke',2)
        fn=lambda db:decision(db,a.rid,state,a.reason)
    elif cmd=='feedback':
        text=a.text or sys.stdin.readline().strip()
        fn=lambda db:co.ingest(db,feedback(db,i,a.task,a.kind,text,a.scope,a.targets,origin=a.origin,
                                          cause=a.cause,stage=a.stage,remember=a.remember))
    elif cmd=='case':
        if a.list:
            return case_rows(s,i)
        if a.retire or a.restore:
            return change_case(s,i,a.retire or a.restore,'retire' if a.retire else 'restore',a.reason,apply,a.digest)
        require(not a.reason,'请指定 --retire 或 --restore',2)
        c=json.load(sys.stdin)
        fn=lambda db:dict(case=case_add(db,i,c))
    elif cmd=='learn':
        def fn(db):
            made=learn(db)
            if not a.pending:
                return made
            return [r for r in rule_list(db) if r['state']=='proposed']+[r for r in made if r.get('kind')=='共享待核']
    elif cmd=='check':
        return batch(s,ids,check=True)
    elif cmd=='sync':
        fn=lambda db:batch(db,ids)
    elif cmd=='history':
        return release_history(s,i)
    elif cmd=='diff':
        return diff(s,i)
    elif cmd=='test':
        return evaluate(s,i,apply)
    elif cmd=='approve':
        if not apply:
            return dict(diff(s,i),test=evaluate(s,i,False))
        test=approve(s,i,a.digest,review_digest=a.review_digest)
        return dict(status='approved',comparison=test['comparison'])
    elif cmd=='deploy':
        return publish(s,i.split(',')) if apply else [diff(s,p) for p in i.split(',')]
    elif cmd=='rollback':
        if not apply:
            return dict(target=a.to,digest=sha(safe_release(s,i,a.to)),excluded=len(release(s,i,a.to)['R'])-len(safe_release(s,i,a.to)['R']))
        return publish(s,rollback={i:a.to})
    elif cmd=='report':
        return report(s)
    elif cmd=='export':
        require_drained(s)
        return export(s,a.path) if apply else dict(destination=a.path,status='preview')
    elif cmd=='recover':
        return recover(s) if apply else dict(pending=len(list((s.home/'journal').glob('*.json'))))
    elif cmd=='queue':
        return queue(s,apply)
    elif cmd=='worker':
        return worker(s) if apply else dict(status='preview',targets=ids)
    elif cmd=='suggest':
        row=instance(s,i)
        provider=LocalProvider(s,row['info']['project'],a.model,a.calls,a.bytes,a.timeout)
        if not apply:
            return dict(provider='本机 Ollama',model=a.model,calls=a.calls,bytes=a.bytes,timeout=a.timeout,
                        notice='仅读取已脱敏的一行，请先核实本机服务已禁用云功能。建议不会自动写入规则')
        require(row['learn'] in ACTIVE,'当前学习策略不允许分析',3)
        value=sys.stdin.readline(1024).strip()
        require(not xp.covered(s,i,value),'反馈已有依据或已停用，不能传给模型',3)
        result=provider.suggest(value)
        require(not xp.covered(s,i,result['text']),'建议已有依据或已停用',3)
        return result
    elif cmd=='uninstall':
        targets={j:s.one('select id from releases where i=? and parent is null',j)['id'] for j in ids}
        if apply:
            if a.mode=='restore' and targets:
                publish(s,rollback=targets)
            policy(s,ids,'off','off',True)
            if a.mode=='detach':
                with s.db:
                    for j in ids:
                        s.sql('insert or replace into jobs values(?,?,?)','detach:'+j,time.time(),'{}')
        return dict(mode=a.mode,targets=targets,notice='经验保留。宿主钩子和定时任务分别通过 hooks remove 与 schedule disable 解除。')
    else:
        raise Block('未知操作',2)
    return fn(s) if apply else preview(s,fn)

def readable(x):
    names=dict(old_thresholds='原门槛',thresholds='学习与复核门槛',corrections='独立纠正次数',successes='独立成功次数',
               failures='提高优先级的失败次数',recoveries='失败后恢复次数',review_days='复核间隔天数',min_holdout='最低保留组数',
               queued_signals='排队反馈数',delayed_signals='已等待超过两天',queued_markers='排队事件标记',invalid_packets='异常队列项',
               share='允许共享',areas='能力列表',suggestions='待核实的能力',domain='领域',ability='能力',confirmed='已确认',remember='明确要求记录',
               pending_groups='待整理主题数',cycle='最近整理',daily='轻量整理日期',monthly_review='本月复核',week='周次',created_count='新增候选数',candidates='本次候选编号',
               processed_packets='已处理的队列项',delayed='延迟超过两天',group='分组',members='成员',id='编号',name='名称',proposal='候选',release='发布版本',digest='审核摘要',changes='变化',source='来源',
               status='状态',items='内容',path='路径',active='当前版本',learn='学习',updating='升级',rules='规则',
               proposals='候选清单',instances='实例',audit='操作记录',risks='风险',reason='原因',error='问题',steps='过程',
               before='之前',after='之后',report='报告',cleanup='清理',targets='影响范围',text='内容',passed='全部断言通过',
               results='结果',reasons='自动发布限制',preview='仅预览',baseline='原始提交',scope='范围',state='状态',
               evidence='证据',model='模型',cost='费用',holdout='保留集组数',current='现行版',upstream='作者版',
               candidate='候选版',kind='类型',scene='场景',strength='强度',alternatives='备选',value='结论',project='项目',
               recent_tests='最近回归',rule_count='现行规则数',last_week='近七天记录',pending='待处理',
               monthly='长期未核对或已由作者覆盖',invalid_count='失效候选数',available='另有新版',
               i='实例编号',signals='证据类型与记录时间',stamp='时间戳',created='创建时间戳',origin='来源实例',
               revision='修订次序',priority='优先级',previous='前一条',paused='暂停的实例',seal='审批摘要',
               action='操作',detail='详情',removed_pending='已清理的待处理反馈',unverified_pending='无法确认的队列文件',
               rule='规则',notice='说明',applied='已执行',case='用例',family='用例组',split='数据集',runner='回放版本',
               other='其他选择',stage='阶段',effect='本次效果',exception='例外',counterexample='反例',verify='验证办法',
               next='后续处理',event='记录编号',commit='来源提交',parent='上一版本',releases='发布版本清单',
               transaction='发布事务',test_digest='测试摘要',restored_from='回滚来源',time='操作时间戳',
               run='运行记录',target='目标',mode='方式',excluded='排除的失效规则',references='重新定位的引用',channel='反馈渠道',confidence='证据性质',late='入队后版本已有变化',cause='原因分类',relocate='来源搬迁',filtered_restore='过滤后恢复',policy='启用状态',epoch='治理摘要',files='文件',
               changed='已变更文件',count='数量',redacted='已隐藏',restore_by_rollback='重建前版本',recovery='恢复差异',
               impact='冲突影响',rule_ids='冲突规则',failed_cases='受影响用例',current_value='现行结果',simulated_value='模拟结果',
               probe='验证方式',rule_effect='规则独立改变结果',rule_checks='作用域与写入检查',included='在指定范围生效',excluded_elsewhere='范围外排除',present_in_body='原文已覆盖',
               timeout='单次等待秒数',recovery_files='恢复文件',snapshot='现场版本',code='退出码',reason_code='原因编号')
    states=dict(awaiting_review='待审阅',active='已生效',no_change='无变化',preview='预览',approved='已批准',
                blocked='受阻',proposed='待选择',selected='已选用',revoked='已撤回',rejected='已驳回',
                stale='已失效',disabled='已关闭',available='有新版',protected='受保护',discovered='已发现',invalid='异常',
                option='选项值',literal='检查文本',off='已关闭',observe='仅观察',hook='钩子',manual='手工反馈',suggest='仅建议',review='人工审阅',auto='符合条件时自动采用',
                notify='只提醒',detached='已解除',disputed='证据冲突',superseded='已替代',recorded='已记录',
                duplicate='已存在',enabled='使用中',retired='已停用',suppressed='已停用',temporary='仅本次',
                correction='纠正',success='成功线索',failure='失败线索',recovered='恢复',environment='环境故障',
                review_age_or_covered='需核对时效或作者是否已吸收',train='训练集',holdout='保留集',
                project_skill='本项目的当前技能',skill='当前技能',project='当前项目',category='指定类别',
                deploy='发布',rollback='回滚',adopt='接管',policy='权限调整',publication='发布依据',drift='外部修改',
                drift_import='现场已记录',bind_source='来源已核实',case_retire='用例停用',case_restore='用例恢复',
                resume='恢复绑定',pause='暂停绑定',insight='经验登记',index='原文索引',refresh='索引更新')
    names.update(METER_LABELS)
    states['global']='指定的全部目标'
    if isinstance(x,list):
        return [readable(item) for item in x]
    if isinstance(x,dict):
        if 'ticket' in x and 'advice' in x:
            x=dict(x,decision={'pass':'成本符合','review':'等待成本复核','block':'禁止采用'}[x['decision']])
        return {names.get(k,k):states.get(v,v) if k in ('state','status','learn','updating','kind','split','scope','action','channel','probe') and isinstance(v,str) else
                [states.get(z,z) for z in v] if k in ('before','after') and type(v) is list and all(isinstance(z,str) for z in v) else
                v if k in ('changes','recovery','releases','files') and type(v) is dict else readable(v) for k,v in x.items()}
    return x

def review_text(info):
    """The default view is for people. Keep machine-readable details available in --json."""
    lines=[]
    for row in info['instances']:
        lines.append(row['name']+'  '+row['status']+'  '+row['reason'])
        lines.append('  实例 '+row['id']+'  当前版本 '+row['active'])
        settings=readable(row)
        lines.append(f"  学习 {settings['学习']} · 升级 {settings['升级']} · 近七天 {row['last_week']} 条记录 · 当前 {row['rule_count']} 条规则")
        impact=row.get('impact',{})
        if impact.get('rule_ids'):
            lines.append('  冲突规则 '+'、'.join(impact['rule_ids']))
        if impact.get('failed_cases'):
            lines.append('  受影响用例 '+'、'.join(impact['failed_cases']))
        if row['available'] and row['status']!='有新版':
            lines.append('  另有作者新版可检查')
        for q in info['proposals']:
            if q['i']!=row['id']:
                continue
            label='未回放' if q['passed'] is None else ('通过' if q['passed'] else '未通过')
            lines.append('  候选 '+q['id']+' · '+readable(q)['状态']+' · 回归'+label)
            if q.get('comparison'):
                lines.append('  '+comparison_summary(q['comparison']))
    for item in info.get('focus',[]):
        lines.append('下次核对 '+item['reason']+' · '+str(item['count'])+' 次独立变更')
    if info.get('followup'):
        lines.append('启用后复核 '+comparison_summary(info['followup']))
    for r in info['rules']:
        if r['state'] in ('proposed','disputed'):
            lines.append(readable(r)['状态']+'  '+r['id']+'  '+r.get('text','')+' · '+str(len(r.get('signals',[])))+' 条证据')
    if info['monthly']:
        lines.append('建议核对 '+str(len(info['monthly']))+' 条规则的时效或重复情况')
    lines.append('使用 rules list 查看证据，diff 查看候选差异，history 查看版本。')
    return '\n'.join(lines)

def main():
    code=0
    a=None
    try:
        a=parse()
        result=execute(a)
        if a and a.cmd=='hook':
            print('{}')
            return 0
        items=result if isinstance(result,list) else [result]
        if isinstance(result,dict) and result.get('status')=='preview' and isinstance(result.get('items'),list):
            items=[dict(x,preview=True) if isinstance(x,dict) else x for x in result['items']]
        code=max([x.get('code',0) for x in items if isinstance(x,dict)]+[0])
        if a.cmd in ('agent','developer') and (result.get('status')=='blocked'
                or a.op=='validate' and not result['test']['passed']):
            code=5
        if a.cmd in ('agent','developer') and result.get('status')=='review':
            code=3
        if a.cmd=='test' and not result['passed']:
            code=5
    except Exception as exc:
        if a and a.cmd=='hook':
            print('{}')
            return 0
        code=exc.code if isinstance(exc,Block) else (2 if isinstance(exc,(ValueError,KeyError,TypeError)) else 6)
        msg={FileNotFoundError:'文件或目录不存在',PermissionError:'没有权限或文件正被占用',KeyError:'缺少必填字段',
             json.JSONDecodeError:'输入不是有效的 JSON',TypeError:'字段类型不匹配',ValueError:'输入值无效'}
        items=[dict(error=str(exc) if isinstance(exc,Block) else msg.get(type(exc),type(exc).__name__))]
    status={0:'ok',2:'invalid',3:'review',4:'conflict',5:'failed',6:'error'}[code]
    if getattr(a,'json',False) or (a is None and '--json' in sys.argv[1:]):
        print(pack(dict(schema_version=1,run_id=uid(),status=status,items=items,warnings=[])))
    else:
        print({0:'操作完成',2:'参数错误',3:'需要审阅',4:'发生冲突',5:'验证失败',6:'运行失败'}[code])
        for item in items:
            if not code and a.cmd=='review':
                print(review_text(item))
            elif a and a.cmd in ('agent','developer','agent-demo') and 'error' not in item:
                from .agent_cli import display
                print(json.dumps(display(item),ensure_ascii=False,indent=2))
            else:
                print(json.dumps(readable(item),ensure_ascii=False,indent=2))
    return code
