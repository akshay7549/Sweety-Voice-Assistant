param(
 [Parameter(Mandatory=$true)][string[]]$Files,
 [Parameter(Mandatory=$true)][ValidatePattern('^[A-Fa-f0-9]{40}$')][string]$CertificateThumbprint,
 [Parameter(Mandatory=$true)][string]$SignTool,
 [ValidatePattern('^https?://[^\s]+$')][string]$TimestampUrl='http://timestamp.digicert.com'
)
$ErrorActionPreference='Stop'
if(-not (Test-Path -LiteralPath $SignTool -PathType Leaf)){throw 'Windows SDK SignTool executable missing'}
$certificate=Get-Item -LiteralPath ('Cert:\CurrentUser\My\'+$CertificateThumbprint)
if(-not $certificate.HasPrivateKey -or $certificate.NotAfter -le (Get-Date) -or $certificate.NotBefore -gt (Get-Date)){throw 'Current-user signing certificate/private key unavailable or expired'}
if(-not ($certificate.EnhancedKeyUsageList.ObjectId -contains '1.3.6.1.5.5.7.3.3')){throw 'Certificate is not for code signing'}
foreach($file in $Files){
 $target=(Resolve-Path -LiteralPath $file).Path
 if([IO.Path]::GetExtension($target) -ne '.exe'){throw 'Only explicit EXE files can be signed'}
 & $SignTool sign /sha1 $CertificateThumbprint /s My /fd SHA256 /tr $TimestampUrl /td SHA256 $target
 if($LASTEXITCODE -ne 0){throw 'SignTool signing failed'}
 & $SignTool verify /pa /all $target
 if($LASTEXITCODE -ne 0){throw 'SignTool trust verification failed'}
 $signature=Get-AuthenticodeSignature -LiteralPath $target
 if($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Thumbprint -ne $CertificateThumbprint -or -not $signature.TimeStamperCertificate){throw 'Publisher or timestamp verification failed'}
 $hash=(Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant()
 [IO.File]::WriteAllText([IO.Path]::ChangeExtension($target,'.sha256'),($hash+'  '+[IO.Path]::GetFileName($target)+"`n"),[Text.Encoding]::ASCII)
 $metadata=[IO.Path]::ChangeExtension($target,'.json')
 if(Test-Path -LiteralPath $metadata){
  $artifact=Get-Content -LiteralPath $metadata -Raw|ConvertFrom-Json
  $artifact.signed=$true;$artifact.sha256=$hash;$artifact.bytes=(Get-Item -LiteralPath $target).Length
  [IO.File]::WriteAllText($metadata,($artifact|ConvertTo-Json -Depth 8),[Text.UTF8Encoding]::new($false))
 }
 @{file=[IO.Path]::GetFileName($target);signature='Valid';timestamped=$true;sha256=$hash}|ConvertTo-Json -Compress
}
