<#
.SYNOPSIS
Uploads local reference images to Magi-2 V.1 through its RunPod MCP endpoint.
.DESCRIPTION
Run from PowerShell with no arguments to choose images in a file picker.
Paste the connector URL from the Magi-2 Page when prompted. The URL is kept in
memory only. The script prints image IDs and never queues a GPU job.
.EXAMPLE
.\Send-Magi2Image.ps1 -Files 'D:\refs\face.png','D:\refs\location.jpg'
#>
param([string[]]$Files)

$ErrorActionPreference = 'Stop'
if (!$Files) {
    Add-Type -AssemblyName System.Windows.Forms
    $picker = New-Object System.Windows.Forms.OpenFileDialog
    $picker.Title = 'Choose Magi-2 reference images'
    $picker.Filter = 'Images (*.png;*.jpg;*.jpeg;*.webp)|*.png;*.jpg;*.jpeg;*.webp'
    $picker.Multiselect = $true
    try {
        if ($picker.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) { return }
        $Files = $picker.FileNames
    } finally {
        $picker.Dispose()
    }
}

$localImages = foreach ($file in $Files) {
    $item = Get-Item -LiteralPath $file
    if ($item.PSIsContainer -or $item.Extension -notin @('.png', '.jpg', '.jpeg', '.webp') -or $item.Length -lt 1 -or $item.Length -gt 12MB) {
        throw "Choose a PNG, JPEG or WebP file up to 12 MB. Invalid file: $($item.Name)"
    }
    $item
}

$secret = Read-Host 'Paste the MCP URL from the Magi-2 Page' -AsSecureString
$entry = New-Object System.Net.NetworkCredential('', $secret)
$endpoint = [uri]$entry.Password.Trim()
if (!$endpoint.IsAbsoluteUri -or $endpoint.Scheme -ne 'https' -or $endpoint.UserInfo -or
    $endpoint.Host -notmatch '^[a-z0-9]+-3001\.proxy\.runpod\.net$' -or
    $endpoint.AbsolutePath -notmatch '^/mcp/[a-f0-9]{48}$' -or $endpoint.Query -or $endpoint.Fragment) {
    throw 'Paste the HTTPS connector URL shown on the RunPod Magi-2 Page.'
}
$headers = @{Accept = 'application/json, text/event-stream'}

function Invoke-KendoMcp([string]$Method, [hashtable]$Parameters, [int]$Id = 0) {
    $payload = @{jsonrpc = '2.0'; method = $Method}
    if ($Id) { $payload.id = $Id }
    if ($Parameters) { $payload.params = $Parameters }
    try {
        $reply = Invoke-RestMethod -Uri $endpoint -Method Post -Headers $headers -ContentType 'application/json' `
            -Body ($payload | ConvertTo-Json -Depth 8 -Compress) -TimeoutSec 65
    } catch {
        throw "Could not complete $Method. Confirm the Magi-2 Pod is running and the connector URL is current."
    }
    if ($reply.error) { throw $reply.error.message }
    $reply.result
}

$init = Invoke-KendoMcp 'initialize' @{
    protocolVersion = '2025-03-26'
    capabilities = @{}
    clientInfo = @{name = 'magi2-local-upload'; version = '1.0.0'}
} 1
$headers['MCP-Protocol-Version'] = $init.protocolVersion
$null = Invoke-KendoMcp 'notifications/initialized' @{}
$id = 1
foreach ($item in $localImages) {
    $result = Invoke-KendoMcp 'tools/call' @{
        name = 'magi2_upload_image'
        arguments = @{base64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($item.FullName))}
    } (++$id)
    if ($result.isError) { throw $result.content[0].text }
    [pscustomobject]@{file = $item.Name; image = $result.structuredContent.reference_image}
}
