# 数据工坊 · Windows 打包脚本（PowerShell 7）
#
# 用法（在仓库根目录或任意位置）：
#     pwsh -File build\build_win.ps1
#
# 产出：
#     build\dist\数据工坊\数据工坊.exe       onedir 可执行目录
#     build\release\数据工坊_安装包_v1.1.0.exe  Inno Setup 安装包（本机装有 ISCC 时）
#     build\release\selfcheck_windows.txt      打包产物自检结果
#
# 可用环境变量：
#     PYTHON  指定 Python 解释器路径（默认优先本机 3.13，其次 PATH 里的 python）

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:PYTHONUTF8 = '1'

$py = $env:PYTHON
if (-not $py) {
    $prefer = 'D:\ruanjianxiazai\python\Python313\python.exe'
    $py = if (Test-Path $prefer) { $prefer } else { 'python' }
}
Write-Host "[数据工坊] Python: $py"
& $py --version
if ($LASTEXITCODE -ne 0) { throw '找不到可用的 Python' }

Write-Host '[数据工坊] 1/4 生成图标与启动画面…'
& $py make_assets.py
if ($LASTEXITCODE -ne 0) { throw 'make_assets.py 失败' }

Write-Host '[数据工坊] 2/4 PyInstaller 打包（约 15~18 分钟）…'
& $py -m PyInstaller build\build_v3.spec --noconfirm --clean --distpath build\dist --workpath build\work
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller 打包失败' }

$exeDir = Join-Path $Root 'build\dist\数据工坊'
$exe = Join-Path $exeDir '数据工坊.exe'
if (-not (Test-Path $exe)) { throw "未找到打包产物：$exe" }

Write-Host '[数据工坊] 3/4 自检打包产物…'
$relDir = Join-Path $Root 'build\release'
New-Item -ItemType Directory -Force -Path $relDir | Out-Null
$scOut = Join-Path $relDir 'selfcheck_windows.txt'
if (Test-Path $scOut) { Remove-Item $scOut -Force }
$p = Start-Process -FilePath $exe -ArgumentList "--selfcheck=$scOut" -Wait -PassThru
if ($p.ExitCode -ne 0) {
    if (Test-Path $scOut) { Get-Content $scOut -Encoding UTF8 | Select-Object -Last 40 }
    throw "打包产物自检失败（exit=$($p.ExitCode)）"
}
Write-Host '  自检通过：'
Get-Content $scOut -Encoding UTF8 | Select-Object -Last 12 | ForEach-Object { Write-Host "  $_" }
Remove-Item (Join-Path $exeDir 'selfcheck.txt') -Force -ErrorAction SilentlyContinue

Write-Host '[数据工坊] 4/4 Inno Setup 生成安装包…'
$isccCands = @(
    'C:\Users\b2005\AppData\Local\Programs\Inno Setup 6\ISCC.exe',
    (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe')
)
$iscc = $isccCands | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if ($iscc) {
    & $iscc (Join-Path $PSScriptRoot 'installer.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup 编译失败' }
    $setup = Join-Path $relDir '数据工坊_安装包_v1.1.0.exe'
    if (Test-Path $setup) {
        $mb = [math]::Round((Get-Item $setup).Length / 1MB, 1)
        Write-Host "[数据工坊] 完成：$setup（$mb MB）"
    }
} else {
    Write-Warning '未找到 Inno Setup 6（ISCC.exe），已跳过安装包；onedir 目录在 build\dist\数据工坊\'
}