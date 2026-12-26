from .host import *
from .report import report,write_report

def demo(dest):
    with tempfile.TemporaryDirectory(prefix='skillevo-') as tmp:
        root=Path(tmp).resolve()
        with contextlib.closing(Store(root/'state')) as s:
            (s.home/'sandbox').touch()
            repos={}
            def commit(name,body):
                repo=root/name
                if not repo.exists():
                    repo.mkdir()
                    git(repo,'init','--template=','.')
                raw=('---\nname: '+name+'\ndescription: 离线演示\n---\n'+body+'\n').encode()
                (repo/'SKILL.md').write_bytes(raw)
                git(repo,'add','SKILL.md')
                git(repo,'-c','user.name=demo','-c','user.email=demo@example.invalid','commit','-qm','demo')
                return git(repo,'rev-parse','HEAD').decode().strip(),raw
            for name,body in [('票务报价','版本=1'),('韩语翻译','词汇=旧')]:
                ref,raw=commit(name,body)
                live=root/'skills'/name
                live.mkdir(parents=True)
                (live/'SKILL.md').write_bytes(raw)
                args=s,live,str(root/name),ref,'演示项目'
                q=adopt(*args,apply=True,confirm=adopt(*args)['digest'])
                repos[name]=q['id']
            a,b=repos.values()
            policy(s,[a,b],'review','review',True)
            feedback(s,a,'one','temporary','仅本次报价加价')
            require(not learn(s),'临时规则被记住')
            for line in ['ratio=1.08','step=100','round=up']:
                feedback(s,a,'two','correction',line,'project',remember=True)
            feedback(s,b,'three','correction','使用敬语',remember=True)
            for r in learn(s):
                decision(s,r['id'],'selected')
            for value,n in [(10100,11000),(10000,10800)]:
                case_add(s,a,dict(family='金额',split='train',kind='scale',key='ratio',input=value,expected=n))
            case_add(s,b,dict(family='隔离',split='holdout',kind='absent',key='ratio=',expected=True))
            def apply_one(i,update):
                q=stage(s,i,selected(s,i),update)
                approve(s,q['proposal'],q['digest'])
                publish(s,[q['proposal']])
            for i in (a,b):
                apply_one(i,False)
            before=instance(s,a)['active']
            first=sha(release(s,a))
            case_add(s,a,dict(family='币种',split='holdout',kind='option',key='currency',expected='KRW'))
            steps=['本次要求未持久化','项目纠正已回放，10100 → 11000，10000 → 10800']
            for n in (2,3):
                commit('票务报价',f'版本={n}\ncurrency=KRW')
                apply_one(a,True)
                require(stage(s,a)['status']=='no_change','重复更新')
                steps.append(f'第 {n} 版已合并，保留币种和个人规则，重复同步无变化')
            commit('票务报价','版本=4\ncurrency=KRW\nround=down')
            commit('韩语翻译','词汇=新版')
            results=batch(s,[a,b],worker=True)
            require('语义冲突' in results[0].get('reason',''),'应拦截方向相反的规则')
            impacts=results[0]['impact']['failed_cases']
            require(len(impacts)==1 and impacts[0]['current_value']==11000 and impacts[0]['simulated_value']==10900,
                    '报价对照与预期不符')
            steps.append('仅在副本试算作者新取整规则，10100 的结果会从 11000 变为 10900，10000 不变')
            q=results[1]
            approve(s,q['proposal'],q['digest'])
            publish(s,[q['proposal']])
            steps.append('报价向下取整被拦截，韩语翻译独立更新成功')
            generated=report(s,True)
            publish(s,rollback={a:before})
            after=sha(release(s,a))
            require(after==first,'回滚校验失败')
            steps.append('已回滚报价，四项摘要一致。报告记录回滚前的冲突现场')
            dest=Path(dest)/'reports'/('demo-'+uid()[:8]+'.html')
            dest=write_report(dest,Path(generated['path']).read_bytes())
            return dict(steps=steps,before=first,after=after,report=str(dest),cleanup='临时仓库已自动清理，报告可单独删除')
