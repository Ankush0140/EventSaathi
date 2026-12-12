[CmdletBinding()]
param(
    [ValidateSet('Diagnose', 'Preflight', 'Recover', 'Fallback')]
    [string]$Mode = 'Diagnose',
    [ValidateSet('Campus', 'Hotspot')]
    [string]$Network = 'Hotspot',
    [string]$Address,
    [string]$RunDirectory,
    [string]$CaDirectory,
    [string]$CertificateParent,
    [string]$TlsDirectory,
    [string]$ImageIdFile
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$project = 'eventsaathi-finale-lan'
$volume = 'eventsaathi-finale-lan_eventsaathi-https-data'
$fallbackProject = 'eventsaathi-finale-local-rehearsal-20261212215821'
$fallbackVolume = $fallbackProject + '_eventsaathi-data'
$repo = Split-Path -Parent $PSScriptRoot

function Invoke-Docker {
    param([string[]]$Arguments)
    $ErrorActionPreference = 'Continue'
    $result = & docker @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Docker command failed ($($Arguments[0])). Check Docker Desktop and the Compose plugin." }
    $result
}

function Read-DockerJson {
    param([string[]]$Arguments)
    (Invoke-Docker $Arguments | Out-String) | ConvertFrom-Json
}

function Read-Container {
    param([string]$Project, [string]$Service)
    $ids = @(Invoke-Docker @('ps', '-aq', '--filter', "label=com.docker.compose.project=$Project",
                              '--filter', "label=com.docker.compose.service=$Service"))
    if ($ids.Count -ne 1) { throw "Expected exactly one existing $Service container in $Project." }
    @(Read-DockerJson @('inspect', $ids[0]))[0]
}

function Assert-Volume {
    param($Container, [string]$Project, [string]$Name, [string]$Key)
    $mount = @($Container.Mounts | Where-Object { $_.Destination -eq '/data' })
    $stored = @(Read-DockerJson @('volume', 'inspect', $Name))[0]
    if ($mount.Count -ne 1 -or $mount[0].Type -ne 'volume' -or $mount[0].Name -ne $Name -or
        $stored.Name -ne $Name -or $stored.Labels.'com.docker.compose.project' -ne $Project -or
        $stored.Labels.'com.docker.compose.volume' -ne $Key) {
        throw "Unexpected database volume for $Project. Recovery aborted."
    }
}

function Assert-Image {
    param([string]$Reference, [string]$Expected)
    $id = Invoke-Docker @('image', 'inspect', '--format', '{{.Id}}', $Reference)
    if ($id -ne $Expected) { throw "Local image $Reference does not match the tested image ID. No pull or rebuild will be attempted." }
}

function Test-Health {
    param([string]$Url)
    try {
        (Invoke-RestMethod -Uri "$Url/api/health" -TimeoutSec 8 -ErrorAction Stop).status -eq 'ok'
    } catch {
        Write-Warning "Health check failed at $Url. $($_.Exception.Message)"
        $false
    }
}

function Resolve-Directory {
    param([string]$Path, [string]$Label)
    if (-not $Path -or -not (Test-Path -LiteralPath $Path -PathType Container)) {
        throw "Supply an existing $Label directory."
    }
    (Resolve-Path -LiteralPath $Path).Path
}

function Resolve-CertMount {
    param($Proxy)
    $mount = @($Proxy.Mounts | Where-Object { $_.Destination -eq '/certs' })
    if ($mount.Count -ne 1 -or $mount[0].Type -ne 'bind' -or $mount[0].RW) {
        throw 'Expected the existing read-only certificate bind mount.'
    }
    $source = $mount[0].Source
    if ($source -match '^/(?:run/desktop/mnt/host|mnt/host|host_mnt)/([a-zA-Z])/(.*)$') {
        $source = $Matches[1] + ':/' + $Matches[2]
    }
    Resolve-Directory $source 'currently mounted TLS'
}

function Read-Certificate {
    param([string]$Directory, [string]$Root, [string]$Ip)
    $leaf = Join-Path $Directory 'fullchain.pem'
    $key = Join-Path $Directory 'privkey.pem'
    foreach ($path in @($leaf, $key, $Root)) {
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw 'Expected TLS certificate, key, or CA file missing.' }
    }
    $check = @'
const fs = require('node:fs');
const { X509Certificate, createPrivateKey } = require('node:crypto');
try {
  const [leafPath, keyPath, rootPath, ip] = process.argv.slice(2);
  const leaf = new X509Certificate(fs.readFileSync(leafPath));
  const root = new X509Certificate(fs.readFileSync(rootPath));
  if (!root.ca || !leaf.checkIssued(root) || !leaf.verify(root.publicKey) ||
      !leaf.checkPrivateKey(createPrivateKey(fs.readFileSync(keyPath)))) process.exit(2);
  const valid = c => Date.parse(c.validFrom) <= Date.now() && Date.now() < Date.parse(c.validTo);
  process.stdout.write(JSON.stringify({
    rootThumbprint: root.fingerprint.replaceAll(':', ''),
    rootValid: valid(root),
    valid: valid(leaf),
    matches: Boolean(leaf.checkIP(ip))
  }));
} catch { process.exit(3); }
'@
    $result = $check | & node - $leaf $key $Root $Ip
    if ($LASTEXITCODE -ne 0) { throw 'The TLS files could not be read, or the certificate, key and original CA do not match.' }
    $result | ConvertFrom-Json
}

function Assert-Config {
    param([string[]]$Compose, [string]$Ip, [string]$TlsPath, $Backend, $Proxy)
    $config = Read-DockerJson ($Compose + @('config', '--format', 'json'))
    $app = $config.services.eventsaathi
    $edge = $config.services.proxy
    $mount = @($app.volumes | Where-Object { $_.target -eq '/data' })
    $cert = @($edge.volumes | Where-Object { $_.target -eq '/certs' })
    $forwarded = [array]::IndexOf($app.command, '--forwarded-allow-ips')
    if ($config.name -ne $project -or $config.volumes.'eventsaathi-https-data'.name -ne $volume -or
        $mount.Count -ne 1 -or $mount[0].type -ne 'volume' -or $mount[0].source -ne 'eventsaathi-https-data' -or
        $app.environment.EVENTSAATHI_AUTH_MODE -ne 'https' -or $app.PSObject.Properties['ports'] -or
        @($app.networks.PSObject.Properties.Name).Count -ne 1 -or -not $config.networks.backend.internal -or
        $config.networks.backend.ipam.config[0].subnet -ne '172.30.239.0/28' -or
        $app.networks.backend.ipv4_address -ne '172.30.239.3' -or
        $edge.networks.backend.ipv4_address -ne '172.30.239.2' -or
        $forwarded -lt 0 -or $app.command[$forwarded + 1] -ne '172.30.239.2' -or
        $edge.environment.EVENTSAATHI_HTTPS_HOST -ne $Ip -or @($edge.ports).Count -ne 1 -or
        $edge.ports[0].host_ip -ne $Ip -or $edge.ports[0].published -ne '8443' -or $edge.ports[0].target -ne 443 -or
        $cert.Count -ne 1 -or $cert[0].type -ne 'bind' -or -not $cert[0].read_only -or
        [IO.Path]::GetFullPath($cert[0].source) -ne [IO.Path]::GetFullPath($TlsPath)) {
        throw 'Resolved Compose configuration does not match the isolated finale HTTPS deployment.'
    }
    $appRef = "$project-eventsaathi"
    if ($app.PSObject.Properties['image']) { $appRef = $app.image }
    Assert-Image $appRef $Backend.Image
    Assert-Image $edge.image $Proxy.Image
}

function Assert-PortFree {
    param([string]$Ip)
    $busy = @(Get-NetTCPConnection -State Listen -ErrorAction Stop |
        Where-Object { $_.LocalPort -eq 8443 -and $_.LocalAddress -in @($Ip, '0.0.0.0', '::', "::ffff:$Ip") })
    if ($busy.Count) { throw "TCP 8443 already has a listener for $Ip or a wildcard bind. Leave it running and use localhost." }
}

try {
    if ($Mode -ne 'Fallback') {
        $connected = @(Get-NetIPInterface -AddressFamily IPv4 -ConnectionState Connected)
        $connectedIndices = @($connected | ForEach-Object { $_.InterfaceIndex })
        $addresses = @(Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred | Where-Object {
            $_.InterfaceIndex -in $connectedIndices -and
            $_.IPAddress -match '^(10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)' -and -not $_.SkipAsSource
        })
        Write-Host 'Connected interfaces with private IPv4 addresses. Confirm the trusted interface before using it.'
        $addresses | Select-Object InterfaceAlias, InterfaceIndex, IPAddress, PrefixLength | Format-Table -AutoSize | Out-Host
    }

    if ($Mode -in @('Diagnose', 'Fallback')) {
        $fallbackOk = Test-Health 'http://localhost:3306'
        if ($fallbackOk) { Write-Host 'Localhost health OK. Use separate manager and member profiles at http://localhost:3306.' }
    }

    Get-Command docker -CommandType Application | Out-Null
    $dockerContext = Invoke-Docker @('context', 'show')
    $endpoint = @(Read-DockerJson @('context', 'inspect', $dockerContext))[0].Endpoints.docker.Host
    if ($endpoint -notlike 'npipe:*' -or ($env:DOCKER_HOST -and $env:DOCKER_HOST -notlike 'npipe:*')) {
        throw 'Select the local Windows Docker Desktop context. Remote Docker endpoints are unsupported.'
    }
    $engine = Invoke-Docker @('info', '--format', '{{.ServerVersion}}')
    Write-Host "Docker Engine $engine"
    if ($Mode -in @('Diagnose', 'Fallback')) {
        $local = Read-Container $fallbackProject 'eventsaathi'
        Assert-Volume $local $fallbackProject $fallbackVolume 'eventsaathi-data'
        $localBinding = @($local.HostConfig.PortBindings.'3000/tcp')
        if ($localBinding.Count -ne 1 -or $localBinding[0].HostIp -ne '127.0.0.1' -or $localBinding[0].HostPort -ne '3306') {
            throw 'Local fallback binding does not match 127.0.0.1:3306.'
        }
        if ($Mode -eq 'Fallback') {
            if (-not $fallbackOk) { throw 'Localhost fallback failed its health check.' }
            return
        }
    }

    $backend = Read-Container $project 'eventsaathi'
    $proxy = Read-Container $project 'proxy'
    Assert-Volume $backend $project $volume 'eventsaathi-https-data'
    $binding = @($proxy.HostConfig.PortBindings.'443/tcp')
    if ($binding.Count -ne 1 -or $binding[0].HostPort -ne '8443') { throw 'Unexpected existing HTTPS mapping.' }
    $oldIp = $binding[0].HostIp
    Write-Host "Finale currently binds $oldIp on TCP 8443. Backend image $($backend.Image)."
    if ($Mode -eq 'Diagnose') {
        if (Test-Health "https://${oldIp}:8443") { Write-Host 'Finale HTTPS health OK.' }
        return
    }

    if (-not $Address -or $Address -notin @($addresses | ForEach-Object { $_.IPAddress })) {
        throw 'Pass -Address with a private IPv4 address from the connected trusted interface.'
    }
    if (-not $ImageIdFile -or -not (Test-Path -LiteralPath $ImageIdFile -PathType Leaf)) {
        throw 'Pass -ImageIdFile with the verified snapshot .image-id sidecar.'
    }
    $pin = (Get-Content -LiteralPath $ImageIdFile -Raw).Trim()
    if ($pin -notmatch '^sha256:[0-9a-f]{64}$' -or $pin -ne $backend.Image) { throw 'The finale backend differs from the tested image pin.' }
    $run = Resolve-Directory $RunDirectory 'original finale run-files'
    $ca = Resolve-Directory $CaDirectory 'original mkcert CA'
    $root = Join-Path $ca 'rootCA.pem'
    $oldTls = Resolve-CertMount $proxy
    Get-Command node -CommandType Application | Out-Null
    $existing = Read-Certificate $oldTls $root $Address
    if (-not $existing.rootValid) { throw 'The original mkcert CA is outside its validity period.' }
    $thumb = $existing.rootThumbprint
    if (-not (Test-Path "Cert:\CurrentUser\Root\$thumb") -and -not (Test-Path "Cert:\LocalMachine\Root\$thumb")) {
        throw 'The original mkcert root is missing from the Windows trusted root stores.'
    }

    $candidateTls = $oldTls
    $issue = -not ($existing.matches -and $existing.valid)
    if ($TlsDirectory) {
        $candidateTls = Resolve-Directory $TlsDirectory 'candidate TLS'
        $candidate = Read-Certificate $candidateTls $root $Address
        if (-not ($candidate.matches -and $candidate.valid)) { throw 'The supplied TLS certificate is expired or has no matching IP SAN.' }
        $issue = $false
    }
    if ($issue) {
        $parent = Resolve-Directory $CertificateParent 'private certificate output parent'
        if ($parent.TrimEnd('\') -eq $repo -or $parent.StartsWith($repo + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw 'The certificate output parent must be outside the checkout.'
        }
        if (-not (Test-Path -LiteralPath (Join-Path $ca 'rootCA-key.pem') -PathType Leaf)) {
            throw 'The existing mkcert CA signing key is unavailable.'
        }
        Get-Command mkcert -CommandType Application | Out-Null
    }

    $base = Join-Path $repo 'compose.https.yml'
    $override = Join-Path $run 'finale-https.override.yml'
    $empty = Join-Path $run 'compose.empty.env'
    foreach ($path in @($base, $override, $empty)) {
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw 'An original finale Compose or env file is missing.' }
    }
    if ((Get-Item -LiteralPath $empty).Length -ne 0) { throw 'The original Compose environment file is not empty.' }
    $compose = @('compose', '--project-directory', $repo, '--env-file', $empty, '-f', $base, '-f', $override, '-p', $project)
    $priorHost = $env:EVENTSAATHI_HTTPS_HOST
    $priorBind = $env:EVENTSAATHI_HTTPS_BIND
    $priorTls = $env:EVENTSAATHI_TLS_DIR
    $priorCa = $env:CAROOT
    try {
        $env:EVENTSAATHI_HTTPS_HOST = $Address
        $env:EVENTSAATHI_HTTPS_BIND = $Address
        # A certificate that would be issued later is not needed to resolve Compose.
        $env:EVENTSAATHI_TLS_DIR = $candidateTls
        $assigned = @(Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred | Where-Object { $_.IPAddress -eq $Address })
        if ($assigned.Count -ne 1) { throw 'The selected address changed or is assigned more than once. Run diagnostics again.' }
        Assert-Config $compose $Address $candidateTls $backend $proxy
        $url = "https://${Address}:8443"
        if ($Address -eq $oldIp -and (Test-Health $url)) {
            Write-Host 'The selected finale address is already healthy. No change needed.'
            return
        }
        Assert-PortFree $Address
        Write-Host "Preflight passed for $Network at $url. New certificate required: $issue."
        if ($Mode -eq 'Preflight') { return }
        Write-Host "Current rollback address: $oldIp. Retained TLS directory: $oldTls"
        Write-Host 'Continue only on your trusted private network. Compose may replace containers to rebind the port.'
        if ((Read-Host "Type RECOVER $Address to select this address and authorize the change") -cne "RECOVER $Address") {
            throw 'Recovery cancelled. No files or deployments were changed.'
        }
        if ($issue) {
            $candidateTls = (New-Item -ItemType Directory -Path (Join-Path $parent ("finale-tls-$Address-" + [guid]::NewGuid()))).FullName
            $env:CAROOT = $ca
            & mkcert -cert-file (Join-Path $candidateTls 'fullchain.pem') -key-file (Join-Path $candidateTls 'privkey.pem') $Address
            if ($LASTEXITCODE -ne 0) { throw 'mkcert failed. Existing certificates and deployment are intact.' }
            $issued = Read-Certificate $candidateTls $root $Address
            if (-not ($issued.matches -and $issued.valid)) { throw 'The new certificate failed validation.' }
        }
        $env:EVENTSAATHI_TLS_DIR = $candidateTls
        $assigned = @(Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred | Where-Object { $_.IPAddress -eq $Address })
        if ($assigned.Count -ne 1) { throw 'The selected address changed or is assigned more than once. Run diagnostics again.' }
        Assert-Config $compose $Address $candidateTls $backend $proxy
        Assert-PortFree $Address
        Invoke-Docker ($compose + @('up', '-d', '--no-build', '--pull', 'never', '--wait', '--wait-timeout', '120')) | Out-Host
        $updated = Read-Container $project 'eventsaathi'
        Assert-Volume $updated $project $volume 'eventsaathi-https-data'
        if ($updated.Image -ne $pin) { throw 'Post-start backend image differs from the pin.' }
        if (-not (Test-Health $url)) { throw 'Finale HTTPS health failed. Use localhost and follow the documented rollback.' }
        Write-Host "Finale HTTPS healthy at $url. Test Android now."
    } finally {
        $env:EVENTSAATHI_HTTPS_HOST = $priorHost
        $env:EVENTSAATHI_HTTPS_BIND = $priorBind
        $env:EVENTSAATHI_TLS_DIR = $priorTls
        $env:CAROOT = $priorCa
    }
} catch {
    Write-Error -ErrorAction Continue "$($_.Exception.Message) See docs/PHASE6_3.md for fallback and rollback."
    exit 1
}
