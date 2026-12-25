# One-click Windows Task Scheduler setup for automated Mon-Fri NSE scans (IST)
$Base = "C:\Users\MOHAN\Documents\StockAnalyzer\scripts"

$tasks = @(
    @{ Name = "StockAnalyzer_Morning";   Time = "08:40"; Script = "$Base\run_morning.bat" },
    @{ Name = "StockAnalyzer_PostOpen";  Time = "09:35"; Script = "$Base\run_post_open.bat" },
    @{ Name = "StockAnalyzer_Evening";   Time = "16:30"; Script = "$Base\run_evening.bat" }
)

foreach ($t in $tasks) {
    $action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$($t.Script)`""
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At $t.Time
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
    Register-ScheduledTask -TaskName $t.Name -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
    Write-Host "Scheduled $($t.Name) Mon-Fri at $($t.Time) -> $($t.Script)" -ForegroundColor Green
}
Write-Host "`nAll 3 daily NSE scans scheduled successfully!" -ForegroundColor Cyan
