# بيثبّت ملف التثبيت بصمت ويفتح التطبيق ويتأكد إنه اشتغل (على أجهزة GitHub)
param([string]$Setup)
$ErrorActionPreference = "Stop"
Start-Process -FilePath $Setup -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/CURRENTUSER" -Wait
$app = Join-Path $env:LOCALAPPDATA "Programs\SoundLoader"
Get-ChildItem $app | Format-Table Name
$exe = Join-Path $app "python\SoundLoader.exe"
$lnk = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\ساوند لودر.lnk"
if (!(Test-Path $exe)) { throw "SoundLoader.exe مش موجود" }
if (!(Test-Path $lnk)) { throw "اختصار قايمة Start مش موجود" }
Start-Process -FilePath $exe -ArgumentList "`"$app\app\soundloader.py`"" -WorkingDirectory "$app\app"
$log = Join-Path $env:LOCALAPPDATA "SoundLoader\SoundLoader.log"
$lock = Join-Path $env:APPDATA "SoundLoader\instance.json"
for ($i = 0; $i -lt 60; $i++) { Start-Sleep 2; if ((Test-Path $lock) -and (Test-Path $log) -and (Select-String -Path $log -Pattern "127.0.0.1" -Quiet)) { break } }
Get-Content $log -Encoding UTF8
$info = Get-Content $lock -Raw | ConvertFrom-Json
$r = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$($info.port)/"
Write-Host "UI status:" $r.StatusCode
if ($r.StatusCode -ne 200 -or $r.Content -notmatch "ساوند") { throw "الواجهة ما اشتغلتش" }
$h = @{ "X-Token" = $info.token; "Content-Type" = "application/json" }
$init = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$($info.port)/api/init" -Headers $h -Body "{}"
Write-Host "platform:" $init.platform
Get-Process | Where-Object { $_.Path -like "*SoundLoader*" -or $_.ProcessName -like "msedgewebview2*" } | Format-Table ProcessName, Id, MainWindowTitle
Write-Host "OK — التطبيق اتثبّت واشتغل"
