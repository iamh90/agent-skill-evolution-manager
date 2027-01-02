[CmdletBinding()]
param([Parameter(Mandatory)][string]$Destination,[switch]$Apply,[switch]$Remove)
$ErrorActionPreference='Stop'
$target=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
$target=[IO.Path]::GetFullPath($target).TrimEnd([IO.Path]::DirectorySeparatorChar)
$dir=[IO.DirectoryInfo]$target
while($null -ne $dir){
    if($dir.Exists -and ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw '路径含链接，保留原有目录。'}
    if(!$Remove -and $dir.Name -in @('skills','.system','plugins','plugin-cache')){throw '请将程序安装到技能扫描范围之外。'}
    $dir=$dir.Parent
}
if([IO.Path]::GetFileName($target) -ne 'sesas'){throw '程序目录名须为 sesas。'}
$files=@('sesas.ps1','run.py','install.ps1','requirements.lock','README.md','README.zh-CN.md','README.ko.md','README.en.md','docs/logo.svg','skill/sesas/SKILL.md')
$files+=@('__init__','__main__','signals','preferences','dialogue','trials','working','work_routes','work_session','workbench','reflection','experiments','agent_adapters','agent_cli','agent_learning','agent_policy','agent_public','agent_store','agent_versions','agents','archive','cli','coordination','core','demo','discovery','standards','standard_changes','native','retrospective','revisions','evaluate','experience','host','learning','merge','release','report','restore') | ForEach-Object {'sesas/'+$_+'.py'}
$files+=@('CHANGELOG.md','plan.md','research.md','经验治理.md','验收.md') | ForEach-Object {'docs/'+$_}
$optional=@('续测.md','candidate.log','reference.log','regression.log','ps51.log','demo.log','host-check.log','cli-invocation.log',
            'perf-before.log','perf-after.log','perf-large.log','perf-workload.log','perf-workload-before.log','previous-release.log','installed-flow.log','perf-queue.log',
            'preview/wireframe.html','preview/review-fixtures.html')
foreach($name in $optional){
    if(Test-Path -LiteralPath (Join-Path $PSScriptRoot ('docs/'+$name)) -PathType Leaf){$files+='docs/'+$name}
}
if('docs/demo.log' -in $files){
    $report=(Get-Content -LiteralPath (Join-Path $PSScriptRoot 'docs/demo.log') -Raw -Encoding UTF8|ConvertFrom-Json).items[0].report
    $name=[IO.Path]::GetFileName($report.Replace('\','/'))
    if($name -notmatch '^demo-[0-9a-f]{8}\.html$'){throw '未识别演示文件。'}
    $files+='docs/preview/reports/'+$name
}
# 安装当前说明直接引用的演示和摘要，兼容旧版演示日志。
$guide=($files | Where-Object {$_ -like 'README*.md'} | ForEach-Object {
    Get-Content -LiteralPath (Join-Path $PSScriptRoot $_) -Raw -Encoding UTF8
}) -join [Environment]::NewLine
foreach($reportLink in [regex]::Matches($guide,'\]\((docs/preview/reports/demo-[0-9a-f]{8}\.(?:html|json))\)')){
    $rel=$reportLink.Groups[1].Value
    if($rel -notin $files){$files+=$rel}
}
function Remove-SesasEmptyDirectories([string]$Root){
    foreach($rel in @('docs/preview/reports','docs/preview','docs','skill/sesas','skill','sesas','.')){
        $folder=[IO.Path]::GetFullPath((Join-Path $Root $rel))
        if((Test-Path -LiteralPath $folder -PathType Container) -and !(Get-ChildItem -LiteralPath $folder -Force)){
            [IO.Directory]::Delete($folder)
        }
    }
}
if($Remove){
    $manifest=Join-Path $target 'install.json'
    if(!(Test-Path -LiteralPath $manifest -PathType Leaf)){throw '未找到安装清单，保留原件。'}
    if(Get-ChildItem -LiteralPath $target -Recurse -Force -Attributes ReparsePoint){throw '目录含链接，保留原件。'}
    # Windows PowerShell 5.1 sends the JSON array as one pipeline object.
    $owned=Get-Content -LiteralPath $manifest -Raw -Encoding UTF8|ConvertFrom-Json
    $seen=@{}
    foreach($entry in $owned){
        if($entry.name -notin $files -or $seen.ContainsKey($entry.name)){throw '安装清单条目异常。'}
        $seen[$entry.name]=$true
        $f=Join-Path $target $entry.name
        if((Get-FileHash -LiteralPath $f).Hash -ne $entry.hash){throw '程序文件已变化，保留现有安装。'}
    }
    if(!$seen.ContainsKey('run.py') -or !$seen.ContainsKey('install.ps1')){throw '安装清单不完整。'}
    if($Apply){
        foreach($entry in $owned){Remove-Item -LiteralPath (Join-Path $target $entry.name)}
        Remove-Item -LiteralPath $manifest
        Remove-SesasEmptyDirectories $target
        return "已移除清单内的程序文件。个人资料库与额外文件保留。$target"
    }
    return "将只移除核对一致的程序文件。个人资料库与额外文件保留。$target"
}
if(Test-Path -LiteralPath $target){throw '目标已存在，请使用未占用的独立程序目录。'}
$record=foreach($rel in $files){
    $file=Join-Path $PSScriptRoot $rel
    [pscustomobject]@{name=$rel;hash=(Get-FileHash -LiteralPath $file).Hash}
}
if(!$Apply){return "将复制 $($record.Count) 个程序和说明文件，不接管技能或配置。$target"}
$parent=[IO.Path]::GetDirectoryName($target)
$stage=Join-Path $parent ('.sesas-install-'+[guid]::NewGuid().ToString('N'))
if(Test-Path -LiteralPath $stage){throw '暂存目录冲突。'}
[IO.Directory]::CreateDirectory($stage)|Out-Null
$created=@()
try{
    foreach($entry in $record){
        $to=Join-Path $stage $entry.name
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($to))|Out-Null
        [IO.File]::Copy((Join-Path $PSScriptRoot $entry.name),$to,$false)
        $created+=$to
        if((Get-FileHash -LiteralPath $to).Hash -ne $entry.hash){throw '程序复制校验失败。'}
    }
    $manifest=Join-Path $stage 'install.json'
    $record|ConvertTo-Json|Set-Content -Encoding UTF8 -LiteralPath $manifest
    $created+=$manifest
    if((Get-Content -Raw -Encoding UTF8 -LiteralPath $manifest|ConvertFrom-Json).Count -ne $record.Count){throw '安装清单核对失败。'}
    if((Resolve-Path -LiteralPath $stage).Path -ne $stage -or [IO.Path]::GetDirectoryName($stage) -ne $parent -or (Test-Path -LiteralPath $target)){throw '安装位置发生变化。'}
    [IO.Directory]::Move($stage,$target)
}finally{
    if(Test-Path -LiteralPath $stage){
        foreach($path in $created){if(Test-Path -LiteralPath $path -PathType Leaf){Remove-Item -LiteralPath $path}}
        Remove-SesasEmptyDirectories $stage
    }
}
"已安装程序和英文、简体中文、韩文说明，未更改任何技能或宿主设置。$target"
