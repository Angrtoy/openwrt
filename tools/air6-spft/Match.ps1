# Optional offline matching only. Ignore the input's download selections and paths.
param([Parameter(Mandatory)][string]$Source)
$ErrorActionPreference = 'Stop'
function Layout([string]$Path) {
    $doc = New-Object System.Xml.XmlDocument
    $doc.XmlResolver = $null
    $doc.Load($Path)
    $rows = $doc.SelectNodes('/root/storage_type[@name="EMMC"]/partition_index')
    foreach ($p in $rows) {
        if ($p.region -ne 'EMMC_USER' -or $p.partition_name -in 'pgpt','sgpt') { continue }
        '{0} {1} {2}' -f $p.partition_name, [long]$p.physical_start_addr, [long]$p.partition_size
    }
}
$inputMap = (Layout $Source) -join '|'
$index = 10
foreach ($name in 'Factory','39Wrt','OpenWrt','AirOS','Single','Stock43') {
    $index++
    if ($inputMap -ceq ((Layout "$PSScriptRoot\files\$name\scatter.in") -join '|')) {
        Write-Host "Matched $name"
        exit $index
    }
}
Write-Host 'No matching Air6 layout found. Check which scatter you supplied.'
exit 1
