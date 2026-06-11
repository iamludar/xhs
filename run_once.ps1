$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$AndroidHome = Join-Path $ProjectRoot ".tools\android-sdk"
$PlatformTools = Join-Path $AndroidHome "platform-tools"

$env:ANDROID_HOME = $AndroidHome
$env:ANDROID_SDK_ROOT = $AndroidHome
$env:PATH = "$PlatformTools;$env:PATH"

python (Join-Path $ProjectRoot "monitor.py") --once
