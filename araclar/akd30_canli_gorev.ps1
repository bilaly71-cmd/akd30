# BIST30 gün içi AKD döngüsünü Görev Zamanlayıcı'ya kurar: hafta içi 09:55 başlar, <aralık> dk'da bir çeker, 18:15'te biter.
# Kullanım: powershell -ExecutionPolicy Bypass -File araclar\akd30_canli_gorev.ps1 [-Aralik 5|15]   · Kaldır: Unregister-ScheduledTask akd30-canli -Confirm:$false
param([int]$Aralik = 1)
$kok = "C:\dev\takas-analiz"   # çalışma klasörü (veri + .venv); kod C:\dev\akd30
$arg = '/c ".venv\Scripts\python.exe C:\dev\akd30\araclar\akd30_canli.py --aralik ' + $Aralik + ' >> C:\dev\akd30\logs\akd30_canli.log 2>&1"'
$a = New-ScheduledTaskAction -Execute "cmd.exe" -Argument $arg -WorkingDirectory $kok
$t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 09:55
$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 9) -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "akd30-canli" -Action $a -Trigger $t -Settings $s -Force `
  -Description "BIST30 gün içi AKD, $Aralik dk'da bir, 18:15'e kadar (C:\dev\akd30\araclar\akd30_canli.py)" | Out-Null
"Kuruldu: akd30-canli, $Aralik dk. Sonraki çalışma: " + (Get-ScheduledTask akd30-canli | Get-ScheduledTaskInfo).NextRunTime
