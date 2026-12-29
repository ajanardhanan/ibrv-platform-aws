<#
.SYNOPSIS
  Tears down all Ibrv Platform AWS resources in Account 635891300000 to stop ongoing costs.
#>
param(
  [string]$ExpectedAccountId = "635891300000"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$tfDir = Join-Path $root "infra\terraform"

$identity = aws sts get-caller-identity --output json | ConvertFrom-Json
if ($identity.Account -ne $ExpectedAccountId) {
  throw "Safety stop! Active AWS account is '$($identity.Account)', expected '$ExpectedAccountId'."
}

Push-Location $tfDir
terraform destroy -auto-approve
Pop-Location
Write-Host "All Ibrv Platform resources destroyed in AWS account $ExpectedAccountId." -ForegroundColor Green
