param([Parameter(Mandatory)][string]$Zip)
$ErrorActionPreference = 'Stop'
$env:AIR6_CI = '1'
$root = Join-Path $env:RUNNER_TEMP 'air6check'
Expand-Archive -LiteralPath $Zip -DestinationPath $root
$dir = Join-Path $root 'Air6-r4-SPFT-RC1'
& "$dir\Verify.cmd"
if ($LASTEXITCODE -ne 0) { throw 'Verify.cmd failed on the release archive' }
. "$dir\Prepare.ps1" -VerifyOnly
function Expect-Failure([string]$Label,[scriptblock]$Action) {
    try { & $Action } catch { Write-Host "EXPECTED REJECTION: $Label"; return }
    throw "Accepted bad input: $Label"
}
$fixture = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'air6-r4-probe.txt')
Check-Device $fixture
foreach ($i in @(0,1,2,27,28,40,41,45,46,47,48,49,50,51)) {
    $bad = $fixture.Clone()
    $bad[$i] = 'mismatch'
    Expect-Failure "device row $i" { Check-Device $bad }
}
Expect-Failure 'short USB read' { Check-Device $fixture[0..46] }
$dummy = Join-Path $root 'test-only.bin'
[IO.File]::WriteAllText($dummy,'CI fixture, no real DA or hardware')
$sum = (Get-FileHash $dummy -Algorithm SHA256).Hash
Expect-Failure 'wrong DA hash' { Write-Package $dummy ('0'*64) }
if (Test-Path "$dir\READY") { throw 'READY after error' }
Write-Package $dummy $sum
$base = "$dir\READY\download_agent"
[xml]$x = Get-Content -Raw -LiteralPath "$base\flash.xml"
$sc = Join-Path $base $x.'flash-mode'.scatter
Check-File $sc $hashes['scatter.in']
Check-File (Join-Path $base $x.'flash-mode'.dagent) $sum
Check-File "$dir\READY\rootfs_b.img" $hashes['rootfs_b.img']
Expect-Failure 'stale READY' { Write-Package $dummy $sum }
Remove-Item -LiteralPath "$dir\READY" -Recurse -Force
$payload = "$dir\payload"
[IO.File]::Move("$payload\flash.in","$root\flash.in")
Expect-Failure 'missing XML' { Check-Package }
[IO.File]::Move("$root\flash.in","$payload\flash.in")
$file = [IO.File]::OpenWrite("$payload\rootfs_b.img")
try { $file.Position = 536870911; $file.WriteByte(55) } finally { $file.Dispose() }
& "$dir\Verify.cmd"
if ($LASTEXITCODE -eq 0) { throw 'Accepted corrupted image' }
$global:LASTEXITCODE = 0
Write-Host 'PASS: Windows preflight and path resolution. No SP Flash Tool, DA or hardware exercised.'
