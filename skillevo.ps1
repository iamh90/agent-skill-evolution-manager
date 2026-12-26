$ErrorActionPreference='Stop'
$python=$env:SKILLEVO_PYTHON
if(!$python){
    $python=Get-ChildItem -Path 'C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime*\dependencies\python\python.exe' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if(!$python){$python=(Get-Command python -CommandType Application -ErrorAction Stop).Source}
$bundledGit=Join-Path (Split-Path (Split-Path $python)) 'native\git\cmd'
$previous=$env:Path
$previousEncoding=[Console]::OutputEncoding
$previousPipe=$OutputEncoding
try {
    if(!(Get-Command git -ErrorAction SilentlyContinue) -and (Test-Path -LiteralPath "$bundledGit\git.exe")){$env:Path="$bundledGit;$previous"}
    $OutputEncoding=[Text.UTF8Encoding]::new($false)
    [Console]::OutputEncoding=$OutputEncoding
    $entry=Join-Path $PSScriptRoot 'run.py'
    if($MyInvocation.ExpectingInput){
        $input | & $python -B -X utf8 $entry @args
    }else{
        & $python -B -X utf8 $entry @args
    }
    $result=$LASTEXITCODE
}finally{
    $env:Path=$previous
    $OutputEncoding=$previousPipe
    [Console]::OutputEncoding=$previousEncoding
}
exit $result
