$ErrorActionPreference = 'Stop'
$baseUrl = 'http://127.0.0.1:18741'
function Test-HarnessInsightsReady {
    try {
        $health = Invoke-WebRequest -UseBasicParsing -Uri "$baseUrl/health" -TimeoutSec 2 -MaximumRedirection 0
        return $health.Content -eq 'Harness Insights 2'
    } catch { return $false }
}
try {
    if (-not (Test-HarnessInsightsReady)) {
        $python = (Get-Command python.exe).Source
        $server = Join-Path $PSScriptRoot 'server.py'
        $process = Start-Process -FilePath $python -ArgumentList @('-B', ('"' + $server + '"'), '--widget') -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru
        for ($i=0; $i -lt 20; $i++) {
            Start-Sleep -Milliseconds 350
            if (Test-HarnessInsightsReady) { break }
            if ($process.HasExited) { throw 'Comprueba Python 3.11+ y la disponibilidad del puerto 18741.' }
        }
        if (-not (Test-HarnessInsightsReady)) { throw 'El servidor local no responde.' }
    }
    $target = "$baseUrl/#0"
    $windows = @(
        "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
        "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe"
        "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
        "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
        "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
    )
    $browser = $windows | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
    if ($browser) {
        Start-Process -FilePath $browser -ArgumentList @("--app=$target", '--start-maximized')
    } else {
        Start-Process -FilePath $target
    }
} catch {
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show($_.Exception.Message,'Harness Insights') | Out-Null
}
