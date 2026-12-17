# Verify exact outbound IPv4 address used by VIGIL private Delta Exchange requests
$ipv4 = (Invoke-RestMethod -Uri "https://api.ipify.org?format=json").ip
Write-Host "VIGIL Server Egress IPv4 (Add this IP to Delta Exchange API Key Whitelist): $ipv4"

