// 仅限合成的本机演示。执行 node tests/probe_agent.mjs <python.exe>，不需安装 npm 依赖。
import {spawnSync} from 'node:child_process';
import {mkdtempSync, rmSync, existsSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,dirname,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';

const python=process.argv[2];
assert(python, '指定已核实的 Python 3.12 解释器');
const run=fileURLToPath(new URL('../run.py',import.meta.url));
const root=mkdtempSync(join(tmpdir(),'sesas-node-'));
const home=join(root,'资料');
const area={domain:'开发',ability:'汇总',scene:'交付'};
const target={id:'summary',area};

function request(operation,payload,digest) {
  const argv=['-B','-X','utf8',run,'agent',operation,'--home',home,
              '--user','示例用户','--project','示例项目','--json'];
  if (digest) argv.push('--apply','--digest',digest);
  const child=spawnSync(python,argv,{input:JSON.stringify(payload),encoding:'utf8',
                        cwd:root,windowsHide:true,timeout:20000});
  assert.equal(child.status,0,child.stdout||child.stderr);
  const envelope=JSON.parse(child.stdout);
  assert.equal(envelope.schema_version,1);
  assert.equal(envelope.status,'ok');
  return envelope.items[0];
}

// 真实应用必须在预览和确认之间做授权决策。此处仅批准临时夹具自身的写入。
function fixture(operation,payload) {
  const draft=request(operation,payload);
  assert.equal(draft.applied,false);
  return request(operation,payload,draft.digest);
}

let calls=0;
function execute(task) {
  const {policy,snapshot}=request('plan',target);
  assert.equal(policy.confirm,false);
  ++calls;
  const lines=['已完成','变更明细'];
  const result=policy.format==='brief'?lines[0]:lines.join('\n');
  const {receipt}=fixture('finish',{...target,task,step:'汇总',role:'主',executed:true,
                                     success:!!result,snapshot});
  return {result,receipt};
}

try {
  fixture('register',{id:'summary',name:'汇总专员',kind:'agent',platform:'node',
                      access:'partner',areas:[area],mode:'review',confirm:false,author:'初版'});
  const first=execute('首次');
  const {rule}=fixture('feedback',{receipts:[first.receipt],step:'汇总',stage:'用户认可',cause:'缺失',
                                 key:'format',value:'brief',note:'记住这次修复：首行先给结论'});
  assert.equal(first.result,execute('待审').result);
  fixture('case',{...target,family:'另一个汇总',input:'通过\n复核三项',expect:{output:'通过'}});
  const activation=fixture('enable',{id:target.id,rule});
  assert(activation.test.passed);
  const next=execute('再执行');
  assert.equal(next.result,'已完成');
  assert.notEqual(first.result,next.result);
  fixture('withdraw',{id:target.id,rule});
  assert.equal(first.result,execute('撤回后').result);
  assert.equal(calls,4);
  console.log(JSON.stringify({calls,before:first.result,after:next.result,restored:true}));
} finally {
  // 目录由本进程唯一创建，固定前缀，清理不跨 shell。
  assert(root.startsWith(join(tmpdir(),'sesas-node-')) && root.length>join(tmpdir(),'sesas-node-').length);
  assert.equal(dirname(resolve(root)),resolve(tmpdir()));
  rmSync(root,{recursive:true,force:true});
  assert(!existsSync(root));
}
