# renut-ultimate (2026-12-12): one Ryujinx run of a BOLT probe NRO (docs/bolt-switch.md, "The probe"), with the base's own
# emulator data folder. The probe writes sdmc:/switch/bolt-probe/probe.log (and counters_1.bin when instrumented); this
# copies them to -Out. Refuses to start while any Ryujinx runs; stops only the process it started.
#   powershell -File tools/switch/bolt/probe/run_probe_ryujinx.ps1 -Nro out\bolt\probe\probe_instr.nro -Out out\bolt\probe\run1
param([Parameter(Mandatory)][string]$Nro, [Parameter(Mandatory)][string]$Out, [int]$Seconds = 60)
$ryu = "D:\New folder\Ryubing-src\ryubing\build\Ryujinx.exe"
$data = "D:\New folder\ryu-data\renut-ultimate"
$probeSd = Join-Path $data "sdcard\switch\bolt-probe"
if (Get-Process -Name Ryujinx -ErrorAction SilentlyContinue) { Write-Output "a Ryujinx is running (another port's?): not starting"; exit 2 }
if (-not (Test-Path $Nro)) { Write-Output "no NRO at $Nro"; exit 4 }
New-Item -ItemType Directory -Force $probeSd | Out-Null
foreach ($f in @("probe.log", "counters_1.bin")) { $p0 = Join-Path $probeSd $f; if (Test-Path $p0) { Remove-Item -Force $p0 } }
New-Item -ItemType Directory -Force $Out | Out-Null
$nroCopy = Join-Path $probeSd "bolt-probe.nro"
Copy-Item $Nro $nroCopy -Force
$env:DOTNET_ROOT = "D:\New folder\dotnet10"
$p = Start-Process -FilePath $ryu -ArgumentList @("-r", "`"$data`"", "`"$nroCopy`"") -PassThru -WindowStyle Minimized `
     -RedirectStandardOutput (Join-Path $Out "ryujinx_stdout.txt") -RedirectStandardError (Join-Path $Out "ryujinx_stderr.txt")
Write-Output "started Ryujinx pid $($p.Id)"
$log = Join-Path $probeSd "probe.log"
$deadline = (Get-Date).AddSeconds($Seconds)
while ((Get-Date) -lt $deadline -and -not $p.HasExited) {
    Start-Sleep -Seconds 2
    if ((Test-Path $log) -and (Select-String -Path $log -Pattern '^END=OK' -Quiet)) { Start-Sleep -Seconds 2; break }
}
if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force; Write-Output "stopped pid $($p.Id)" }
Start-Sleep -Seconds 2
foreach ($f in @("probe.log", "counters_1.bin")) { $p0 = Join-Path $probeSd $f; if (Test-Path $p0) { Copy-Item $p0 $Out -Force } }
if (Test-Path (Join-Path $Out "probe.log")) { Get-Content (Join-Path $Out "probe.log") } else { Write-Output "no probe.log" }
$ryuLogs = Join-Path $data "Logs"
$last = Get-ChildItem $ryuLogs -Filter *.log -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
if ($last) { Copy-Item $last.FullName (Join-Path $Out "ryujinx.log") -Force }
