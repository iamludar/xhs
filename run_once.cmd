@echo off
setlocal
set "PROJECT_ROOT=%~dp0"
set "ANDROID_HOME=%PROJECT_ROOT%.tools\android-sdk"
set "ANDROID_SDK_ROOT=%ANDROID_HOME%"
set "PATH=%ANDROID_HOME%\platform-tools;%PATH%"
python "%PROJECT_ROOT%monitor.py" --once
