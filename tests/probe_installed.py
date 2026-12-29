"""在 Windows 的独立临时目录中安装并走完中文命令行流程。"""
import json,os,shutil,subprocess,sys,tempfile
from pathlib import Path

def exercise():
    if not __debug__ or os.name!='nt':
        raise RuntimeError('需要 Windows 和启用断言的 Python')
    src=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='sesas-install-') as temp:
        root=Path(temp).resolve()
        unpack=src
        shell=shutil.which('pwsh')
        assert shell
        user=root/'test-user'
        user.mkdir()
        env={k:v for k,v in os.environ.items() if k.upper() not in ('SESAS_PYTHON','PSMODULEPATH')}
        env.update(HOME=str(user),USERPROFILE=str(user),CODEX_HOME=str(user/'codex'),
                   PSModulePath=str(Path(shell).resolve().parent/'Modules'),PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1')
        def run(at,*args):
            cp=subprocess.run([str(v) for v in args],cwd=at,env=env,capture_output=True,timeout=120,stdin=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            assert cp.returncode==0,(cp.returncode,cp.stdout.decode('utf8','replace')[-1200:],cp.stderr.decode('utf8','replace')[-1200:])
            return cp.stdout.decode(console_encoding if any(Path(str(a)).name=='install.ps1' for a in args) else 'utf-8-sig')
        console_encoding='cp'+run(unpack,shell,'-NoProfile','-NonInteractive','-Command','[Console]::OutputEncoding.CodePage').strip()
        def ps(at,script,*args):
            return run(at,shell,'-NoProfile','-NonInteractive','-File',at/script,*args)
        program=root/'中文 临时路径'/'self-evolution-system-for-agents-and-skills'
        assert '将复制' in ps(unpack,'install.ps1','-Destination',program)
        assert not program.exists()
        assert '已安装程序' in ps(unpack,'install.ps1','-Destination',program,'-Apply')
        db=root/'隔离资料'
        def cli(*args,database=db,content=None,expect=0):
            cmd=[sys.executable,'-B','-X','utf8','run.py',*map(str,args),'--home',str(database),'--json']
            cp=subprocess.run(cmd,env=env,cwd=program,timeout=40,capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),
                              input=json.dumps(content,ensure_ascii=False).encode('utf-8') if content is not None else b'')
            assert cp.returncode==expect,(args[0],cp.returncode,cp.stdout.decode('utf-8','replace')[-600:],cp.stderr.decode('utf-8','replace')[-600:])
            data=json.loads(cp.stdout)
            if args[0]=='hook':
                assert data=={}
                return []
            assert data['schema_version']==1 and data['run_id']
            return data['items']
        def checked(*args,database=db):
            q=cli(*args,database=database)[0]
            return cli(*args,'--apply','--digest',q['digest'],database=database)[0]
        work=cli('agent-demo','--offline','--working')[0]
        assert len(work['合成任务'])==8 and work['独立依据']==3 and work['撤回恢复']
        assert not work['额外模型调用'] and work['实际宿主用量'] is None
        assert all((program/'sesas'/name).is_file() for name in
                   ('working.py','work_routes.py','work_session.py'))
        print('安装版交付核对、例外与撤回通过。')
        # 独立用户和脱敏项目，核实安装版实际读入、预览和显示，未配置任何真实宿主。
        work_db=root/'演示资料'
        def app(op,**fields):
            return cli('agent',op,'--user','测试甲','--project','排版',content=fields,database=work_db)[0]
        def setup(op,**fields):
            preview=app(op,**fields)
            return cli('agent',op,'--user','测试甲','--project','排版','--apply','--digest',
                       preview['digest'],content=fields,database=work_db)[0]
        area=dict(domain='写作',ability='排版',scene='简讯')
        ctx=dict(领域='写作',能力='排版',场景='简讯',技能='无',来源='要求',层级='偏好')
        actor='稿件校验'
        setup('register',id=actor,name=actor,kind='agent',platform='local',access='owned',
              author='初版',mode='review',areas=[area],confirm=False)
        setup('pref-grant',id=actor,area=area,sources=['Codex','要求'],directory=str(root))
        setup('work-scope',id=actor,mode='隔离试用',allow=[{'全部':True}],exclude=[],
              actions=['读取','学习','生成','测试'],budget=dict(max_ms=120000,max_tokens=65536,require_usage=False))
        assert app('work-check',id=actor,context=ctx)['matched']
        assert not app('work-queue',id=actor)['items']
        data=dict(id=actor,context=ctx,authorized=True,rows=[dict(root='试题',path=path,conditions='同版本',
                  metrics=dict(effect=path=='working',regression=False,elapsed_ms=1000,input_tokens=64,output_tokens=16))
                  for path in ('native','working')])
        assert app('work-compare',**data)['arms']['native']['decision']=='gain'
        result=subprocess.run([sys.executable,'-B','-X','utf8','run.py','agent','work-compare',
               '--user','测试甲','--project','排版','--home',str(work_db)],cwd=program,env=env,
               input=json.dumps(data).encode(),capture_output=True,timeout=20,
               creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        view=result.stdout.decode('utf8')
        assert result.returncode==0 and all(s in view for s in ('有改善','未配对数','原生对照','证据不足','退化')),(
                view[-300:],result.stderr.decode('utf-8','replace')[-300:])
        print('安装版中文范围、专项列表、对照计量与未验提示通过。')
        silent=cli('agent-demo','--offline','--preferences')[0]
        assert silent['合成任务']==12 and silent['独立候选']==2 and not silent['重复通知']
        assert silent['采用前']==silent['撤回后']!=silent['模拟批准后']
        assert all((program/'sesas'/name).is_file() for name in
                   ('preferences.py','signals.py','dialogue.py','experiments.py','reflection.py'))
        print('安装版静默流程和偏好复测正常，未安装宿主钩子。')
        past=cli('agent-demo','--offline','--history')[0]
        assert past['passed'] and past['added']==0 and past['tasks']==3 and past['before']!=past['after']
        print('安装版脱敏历史、重复导入、隔离题面和后续任务通过。')
        standards=cli('agent-demo','--offline','--standards')[0]
        assert standards['before']==standards['paused']!=standards['after']
        assert standards['removed']==1 and standards['reason']=='补验收'
        print('安装版规范从零建立、后续任务生效、精简与恢复通过。')
        native=cli('agent-demo','--offline','--native')[0]
        assert native['gaps']==1 and not native['repeated'] and '〔规范' not in native['entry']
        assert '仅保留首行' in native['document'] and native['managed']!=native['detached']
        print('安装版旧编号迁移、重复整理及退出保留文档通过。')
        revisions=cli('agent-demo','--offline','--revisions')[0]
        assert revisions['regression']=='blocked' and revisions['verdict']=='有改善'
        assert revisions['button']['tasks']==1 and revisions['evidence']==3
        print('安装版连续修改、三项证据、独立正反例、后续任务及退化拦截通过。')
        live=root/'实例甲'
        sibling=root/'实例乙'
        def install_fixture(path,name):
            path.mkdir()
            (path/'SKILL.md').write_text(f'---\nname: {name}\ndescription: 虚构演练\n---\n保留原文\n',encoding='utf8')
            (path/'sample.bin').write_bytes(b'\0\xfe\xff')
            return checked('adopt',path)
        one=install_fixture(live,'demo-a')
        two=install_fixture(sibling,'demo-b')
        i,j=one['id'],two['id']
        original=(live/'SKILL.md').read_bytes()
        other=(sibling/'SKILL.md').read_bytes()
        checked('group','save','日常操作','--members',i,j)
        checked('policy','--group','日常操作','--corrections','2','--learn','review','--update','off')
        sample=dict(hook_event_name='UserPromptSubmit',session_id='isolated',turn_id='old',prompt='$demo-a 认可：density=compact')
        cli('hook','--apply',content=sample)
        file=next((db/'spool').glob('*.json'))
        old=file.stat().st_mtime-7*86400
        os.utime(file,(old,old))
        assert cli('queue')[0]['delayed_signals']==1
        archive=root/'测试归档.zip'
        assert 'queue' in cli('export',archive,'--apply',expect=3)[0]['error']
        assert not archive.exists()
        assert cli('queue','--apply')[0]['processed_packets']==1
        assert cli('learn','--pending','--apply')==[]
        for task in ('独立纠正一','独立纠正二'):
            cli('feedback',i,'--origin',task,'--text','density=compact','--stage','用户认可','--cause','缺失','--apply')
            candidates=cli('learn','--pending','--apply')
            assert len(candidates)==1
            current=candidates[0]
            assert current['kind']==('历史线索' if task.endswith('一') else '待审核纠正')
        assert current['revision']==2 and len(current['evidence'])==3
        cli('rules','select',current['id'],'--apply')
        cli('case',i,'--apply',content=dict(kind='option',key='density',expected='compact',family='布局',split='train'))
        status=cli('sync','--group','日常操作','--apply')
        assert len(status)==2 and next(o for o in status if o['id']==j)['status']=='no_change'
        q=next(o for o in status if o['id']==i)
        p=q['proposal']
        assert 'density=compact' in str(cli('diff',p))
        test=cli('test',p)[0]
        assert test['passed'] and test['rule_checks'][0]['excluded_elsewhere'] and test['holdout']==0
        cli('approve',p,'--digest',q['digest'],'--apply')
        assert (live/'SKILL.md').read_bytes()==original
        rid=cli('deploy',p,'--apply')[0]['releases'][i]
        active=(live/'SKILL.md').read_bytes()
        assert active.count(b'density=compact')==1 and (sibling/'SKILL.md').read_bytes()==other
        assert cli('sync',i,'--apply')[0]['status']=='no_change'
        assert len(cli('history',i))==2
        cli('export',archive,'--apply')
        restored=root/'迁移演练'
        checked('import',archive,'--current',db,database=restored)
        for key,version,loc in [(i,rid,root/'新甲'),(j,two['release'],root/'新乙')]:
            checked('extract',key,version,loc,database=restored)
            checked('rebind',key,loc,database=restored)
            assert (loc/'sample.bin').read_bytes()==b'\0\xfe\xff'
        item=cli('policy',i,database=restored)[0]
        assert item['before']==['observe','off'] and item['thresholds']['corrections']==2
        assert (root/'新甲'/'SKILL.md').read_bytes()==active
        cli('rollback',i,'--to',one['release'],'--apply')
        assert (live/'SKILL.md').read_bytes()==original and (sibling/'SKILL.md').read_bytes()==other
        assert (root/'新甲'/'SKILL.md').read_bytes()==active
        assert len(cli('history',i))==3
        print('模拟双实例通过，含超期反馈保留、分组门槛、人工审批、发布、迁移两个实例和独立回滚。')
        area=dict(domain='开发',ability='回归',scene='交付')
        profile=dict(share=True,areas=[area])
        for skill in (i,j):
            p=cli('profile',skill,'--set',content=profile)[0]
            cli('profile',skill,'--set','--digest',p['digest'],'--apply',content=profile)
        for n in range(5):
            target=i if n%2 else j
            event=dict(steps=[dict(id=target,step='回归',role='主',proof='执行')],step='回归',area=area,
                       generalizable=True,stage='用户认可',scope='domain',task='task'+str(n),text='核对版本差异')
            result=cli('collaborate','--apply',content=event)[0]
            assert result.get('created_count',0)==int(n==4)
        assert not cli('lookup',j,'交付')
        rid=cli('sharing',j)[0]['id']
        checked('sharing',j,'--method',rid,'--action','enable')
        assert cli('lookup',j,'交付')[0]['value']=='核对版本差异'
        assert not cli('lookup',i,'交付') and not cli('lookup',j,'选稿')
        checked('sharing',j,'--method',rid,'--action','pause')
        assert not cli('lookup',j,'交付')
        checked('sharing',j,'--method',rid,'--action','rollback')
        assert cli('lookup',j,'交付')[0]['value']=='核对版本差异'
        checked('sharing',j,'--method',rid,'--action','withdraw')
        assert not cli('sharing',j)
        assert (live/'SKILL.md').read_bytes()==original and (sibling/'SKILL.md').read_bytes()==other
        print('安装版同领域五任务达标后即时整理，单项目标按场景引用、暂停、回滚、撤回均通过，未改正文。')
        marker=program/'自留说明.txt'
        marker.write_bytes(b'keep-user-file')
        ps(program,'install.ps1','-Destination',program,'-Remove')
        assert (program/'run.py').exists()
        assert '已移除' in ps(program,'install.ps1','-Destination',program,'-Remove','-Apply')
        assert list(program.iterdir())==[marker] and marker.read_bytes()==b'keep-user-file'
        assert not (user/'codex').exists()

        print('安装与卸载通过，用户自留文件未改写，未创建 Codex 配置目录。')

if __name__=='__main__':
    exercise()
