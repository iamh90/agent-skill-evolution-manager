from .host import *
from .report import report,write_report

def demo(dest):
    with tempfile.TemporaryDirectory(prefix='asem-') as tmp:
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
            for name,body in [('清单分页','版本=1'),('表格导出','格式=CSV')]:
                ref,raw=commit(name,body)
                live=root/'skills'/name
                live.mkdir(parents=True)
                (live/'SKILL.md').write_bytes(raw)
                args=s,live,str(root/name),ref,'演示项目'
                q=adopt(*args,apply=True,confirm=adopt(*args)['digest'])
                repos[name]=q['id']
            a,b=repos.values()
            policy(s,[a,b],'review','review',True)
            feedback(s,a,'one','temporary','仅本次按日期排序')
            require(not learn(s),'临时规则被记住')
            for line in ['ratio=0.1','step=1','round=up']:
                feedback(s,a,'two','correction',line,'project',remember=True)
            feedback(s,b,'three','correction','保留表头',remember=True)
            for r in learn(s):
                decision(s,r['id'],'selected')
            for value,n in [(21,3),(20,2)]:
                case_add(s,a,dict(family='每页十条',split='train',kind='scale',key='ratio',input=value,expected=n))
            case_add(s,b,dict(family='隔离',split='holdout',kind='absent',key='ratio=',expected=True))
            case_add(s,b,dict(family='表头',split='train',kind='contains',key='保留表头',expected=True))
            def apply_one(i,update):
                q=stage(s,i,selected(s,i),update)
                approve(s,q['proposal'],q['digest'])
                publish(s,[q['proposal']])
            for i in (a,b):
                apply_one(i,False)
            before=instance(s,a)['active']
            first=sha(release(s,a))
            case_add(s,a,dict(family='页码',split='holdout',kind='option',key='page_numbers',expected='on'))
            steps=['本次按日期排序的要求没有存为长期规则','每页 10 条，21 条需要 3 页，20 条正好 2 页']
            for n in (2,3):
                commit('清单分页',f'版本={n}\npage_numbers=on')
                apply_one(a,True)
                require(stage(s,a)['status']=='no_change','重复更新')
                steps.append(f'第 {n} 版保留了作者的页码设置和个人分页规则，重复同步无变化')
            kept=instance(s,a)['active']
            prior_export=instance(s,b)['active']
            commit('清单分页','版本=4\npage_numbers=on\nround=down')
            commit('表格导出','格式=CSV\n编码=UTF-8')
            results=batch(s,[a,b],worker=True)
            require('语义冲突' in results[0].get('reason',''),'应拦截方向相反的规则')
            impacts=results[0]['impact']['failed_cases']
            require(len(impacts)==1 and impacts[0]['current_value']==3 and impacts[0]['simulated_value']==2,
                    '分页对照与预期不符')
            steps.append('副本试算只给 21 条记录分了 2 页，会漏掉第 21 条。20 条仍是 2 页')
            q=results[1]
            approve(s,q['proposal'],q['digest'])
            publish(s,[q['proposal']])
            exported=instance(s,b)['active']
            require(instance(s,a)['active']==kept and exported!=prior_export,'两个技能的更新未正确隔离')
            body=load(s,release(s,b)['D'])['SKILL.md'][0].decode('utf-8-sig')
            require('编码=UTF-8' in body and '保留表头' in body and 'ratio=' not in body,'导出规则未正确合并')
            steps.append('清单分页保留 3 页，表格导出独立更新成功')
            generated=report(s,True)
            publish(s,rollback={a:before})
            after=sha(release(s,a))
            require(after==first,'回滚校验失败')
            require(instance(s,b)['active']==exported,'分页回滚不应改变表格导出')
            steps.append('清单分页已回滚，前后摘要一致。表格导出仍是新版，报告显示回滚前的状态')
            dest=Path(dest)/'reports'/('demo-'+uid()[:8]+'.html')
            dest=write_report(dest,Path(generated['path']).read_bytes())
            return dict(steps=steps,before=first,after=after,report=str(dest),cleanup='临时仓库已自动清理，报告可单独删除')
