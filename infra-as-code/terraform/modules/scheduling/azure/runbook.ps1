<#
.SYNOPSIS
    Night down / morning up for the AKS cluster: stop and start the listed User
    node pools (default), or the whole cluster when no pools are listed.

.DESCRIPTION
    Called by two schedules:
      - night:   Action = Stop
      - morning: Action = Start

    NODE-POOL MODE (NodePools = "mainpool")
    ---------------------------------------
    Only the listed pools are stopped. The control plane, the System pool
    (kube-system + Kargo, ingress-nginx, ARC controller/listeners) and the ARC
    runners pool keep running, so Kargo and GitHub Actions work 24/7.

    A pool is STOPPED by PUTting the agent pool back with
    properties.powerState.code = "Stopped" (what `az aks nodepool stop` does).
    AKS then CORDONS AND DRAINS every node, respecting PodDisruptionBudgets, and
    deallocates the VMs (seen 2026-12-19: a stop with Elasticsearch PDBs in place
    hung on "Eviction blocked by Too Many Requests"). Keep blocking PDBs out.

    A pool with the cluster autoscaler on (mainpool) is stopped with the
    autoscaler OFF: the runbook records min-max in the pool tag
    "schedule-autoscale", turns the autoscaler off, waits 120 s, then
    stops; the morning start restores the autoscaler from the tag. (AKS does not
    stop the autoscaler before draining, so leaving it on lets it add nodes
    mid-stop that the stop never removes.) A stop that leaves VMs behind (count
    > 0 afterwards) fails the job.

    WHY NOT SCALE TO 0
    ------------------
    The original runbook called Update-AzAksNodePool -NodeCount 0, which deletes
    the nodes; a stopped pool keeps its VMs (deallocated) and comes back at its
    previous node count. Managed disks, PVCs and cluster state are preserved.

    PDB PRE-CHECK: AKS refuses a pool stop with HTTP 400 UnsatisfiablePDB while
    ANY PodDisruptionBudget in the cluster has maxUnavailable: 0 (seen
    2026-12-19 with backbone-3-0/vault), whichever pool its pods are on. Keep such
    PDBs out of the cluster. If the stop is refused, the runbook turns the pool's
    autoscaler back on before failing.

    WHOLE-CLUSTER MODE (NodePools empty)
    ------------------------------------
    Stop-AzAksCluster / Start-AzAksCluster, the previous behaviour.

.NOTES
    Auth: the Automation Account's system-assigned managed identity, which holds
    "Azure Kubernetes Service Contributor Role" on the cluster (covers
    managedClusters/* incl. agentPools write, stop and start) and Network
    Contributor on the AKS subnet (subnets/join, re-checked on agent pool writes).

    Automation lowercases parameter names, so the job schedules pass
    subscriptionid / resourcegroup / clustername / action / nodepools. PowerShell
    parameter binding is case-insensitive, so these bind to the parameters below.
#>

param(
    [Parameter(Mandatory = $true)][string]$SubscriptionId,
    [Parameter(Mandatory = $true)][string]$ResourceGroup,
    [Parameter(Mandatory = $true)][string]$ClusterName,
    [Parameter(Mandatory = $true)][ValidateSet("Start", "Stop")][string]$Action,
    [string]$NodePools = ""
)

$ErrorActionPreference = "Stop"
# Stop-/Start-AzAksCluster implement ShouldProcess with a High confirm impact.
# A runbook is non-interactive, so leaving this at the default would block.
$ConfirmPreference = "None"

$ApiVersion = "2024-09-01"
$AutoscaleTag = "schedule-autoscale"
$PoolTimeoutMinutes = 30
# Pause between turning the autoscaler off and stopping (see Stop-Pool).
$SettleSeconds = 120

Write-Output "Connecting with managed identity..."
Disable-AzContextAutosave -Scope Process | Out-Null
Connect-AzAccount -Identity | Out-Null
Set-AzContext -Subscription $SubscriptionId | Out-Null
Write-Output "Subscription: $SubscriptionId"
Write-Output "Action:       $Action"
Write-Output "Node pools:   $(if ($NodePools) { $NodePools } else { '(none: whole cluster)' })"

$cluster = Get-AzAksCluster -ResourceGroupName $ResourceGroup -Name $ClusterName
$power = $cluster.PowerState.Code
$state = $cluster.ProvisioningState
Write-Output "Cluster BEFORE: power=$power provisioning=$state"

# Azure rejects stop/start while another long-running operation is in flight,
# and the resulting failure is opaque. Fail early with something readable.
if ($state -ne "Succeeded") {
    throw "Cluster '$ClusterName' is in provisioning state '$state', not 'Succeeded'. Refusing to $Action -- another operation is probably still running. No change made."
}

# ---------------------------------------------------------------------------
# Whole-cluster mode (previous behaviour)
# ---------------------------------------------------------------------------
if ([string]::IsNullOrWhiteSpace($NodePools)) {
    # Idempotency: schedules can double-fire.
    if ($Action -eq "Stop" -and $power -eq "Stopped") { Write-Output "Cluster is already Stopped. Nothing to do."; return }
    if ($Action -eq "Start" -and $power -eq "Running") { Write-Output "Cluster is already Running. Nothing to do."; return }

    if ($Action -eq "Stop") {
        Write-Output "Stopping cluster (deallocates all node VMs and the control plane; no pod eviction)..."
        Stop-AzAksCluster -ResourceGroupName $ResourceGroup -Name $ClusterName | Out-Null
    }
    else {
        Write-Output "Starting cluster (node pools return to their previous counts)..."
        Start-AzAksCluster -ResourceGroupName $ResourceGroup -Name $ClusterName | Out-Null
    }
    $after = Get-AzAksCluster -ResourceGroupName $ResourceGroup -Name $ClusterName
    Write-Output "Cluster AFTER: power=$($after.PowerState.Code) provisioning=$($after.ProvisioningState)"
    Write-Output "Done."
    return
}

# ---------------------------------------------------------------------------
# Node-pool mode
# ---------------------------------------------------------------------------
# Pool operations need a running cluster. A cluster left Stopped by the old
# whole-cluster schedule is started first (on Start only).
if ($power -ne "Running") {
    if ($Action -eq "Start") {
        Write-Output "Cluster is $power; starting the cluster first..."
        Start-AzAksCluster -ResourceGroupName $ResourceGroup -Name $ClusterName | Out-Null
    }
    else {
        Write-Output "Cluster is $power, so every pool is already down. Nothing to do."
        return
    }
}

$basePath = "/subscriptions/$SubscriptionId/resourceGroups/$ResourceGroup/providers/Microsoft.ContainerService/managedClusters/$ClusterName/agentPools"

# Set a property on a JSON-derived object whether or not it already exists
# (e.g. minCount/maxCount are absent while the autoscaler is off).
function Set-Prop($Obj, [string]$Name, $Value) {
    $Obj | Add-Member -NotePropertyName $Name -NotePropertyValue $Value -Force
}

function Get-Pool([string]$Name) {
    $r = Invoke-AzRestMethod -Method GET -Path "$basePath/$($Name)?api-version=$ApiVersion"
    if ($r.StatusCode -ne 200) { throw "GET agent pool '$Name' failed: HTTP $($r.StatusCode) $($r.Content)" }
    return ($r.Content | ConvertFrom-Json -Depth 50)
}

# PUT the pool's properties back with the given changes applied (the same
# read-modify-write `az aks nodepool stop/start/update` does), then wait.
function Set-Pool([string]$Name, [scriptblock]$Change, [string]$What) {
    $props = (Get-Pool $Name).properties
    foreach ($ro in "provisioningState", "currentOrchestratorVersion", "nodeImageVersion") {
        $props.PSObject.Properties.Remove($ro)
    }
    & $Change $props
    $body = @{ properties = $props } | ConvertTo-Json -Depth 50
    Write-Output "  $($Name): $What..."
    $r = Invoke-AzRestMethod -Method PUT -Path "$basePath/$($Name)?api-version=$ApiVersion" -Payload $body
    if ($r.StatusCode -notin 200, 201, 202) { throw "PUT agent pool '$Name' ($What) failed: HTTP $($r.StatusCode) $($r.Content)" }

    $deadline = (Get-Date).AddMinutes($PoolTimeoutMinutes)
    do {
        Start-Sleep -Seconds 20
        $p = (Get-Pool $Name).properties
        if ($p.provisioningState -eq "Failed") { throw "Agent pool '$Name' went to Failed during: $What" }
    } while ($p.provisioningState -ne "Succeeded" -and (Get-Date) -lt $deadline)
    if ($p.provisioningState -ne "Succeeded") { throw "Agent pool '$Name' still '$($p.provisioningState)' after $PoolTimeoutMinutes min: $What" }
    Write-Output "  $($Name): done (power=$($p.powerState.code) count=$($p.count) autoscale=$($p.enableAutoScaling))"
}

# Turn the autoscaler back on from the min-max saved in the pool tag (if any).
function Restore-Autoscaler([string]$Name) {
    $p = (Get-Pool $Name).properties
    $range = if ($p.tags) { $p.tags.$AutoscaleTag } else { $null }
    if (-not $range) { return }
    $min, $max = $range.Split("-") | ForEach-Object { [int]$_ }
    Set-Pool $Name {
        param($x)
        Set-Prop $x "enableAutoScaling" $true
        Set-Prop $x "minCount" $min
        Set-Prop $x "maxCount" $max
        if ($x.count -lt $min) { Set-Prop $x "count" $min }
        if ($x.count -gt $max) { Set-Prop $x "count" $max }
        $x.tags.PSObject.Properties.Remove($AutoscaleTag)
    } "autoscaler back on ($min-$max)"
}

function Stop-Pool([string]$Name) {
    $p = (Get-Pool $Name).properties
    if ($p.mode -eq "System") { throw "Agent pool '$Name' is a System pool; System pools cannot be stopped. Remove it from the schedule." }
    if ($p.powerState.code -eq "Stopped") { Write-Output "  $($Name): already Stopped."; return }

    # A pool stop cordons + drains the nodes it lists when it starts, then removes
    # them. Any node that joins after that listing survives the stop and keeps
    # running all night. Two ways that happened on unified-dev (2026-12-20):
    #  - autoscaler left ON during the stop (job 57893c6a): the drained pods went
    #    Pending and the cluster autoscaler scaled the pool 12 -> 16 mid-drain;
    #    4 VMs survived. AKS does not stop the autoscaler before draining.
    #  - autoscaler turned off immediately before the stop (job a03e73e8): that
    #    write sent back a count the autoscaler had just lowered, AKS re-created a
    #    node to match it, and the node registered after the stop's listing.
    # So: autoscaler off first, then wait for any such node to register, then stop.
    $autoscalerTurnedOff = $false
    if ($p.enableAutoScaling) {
        $range = "$($p.minCount)-$($p.maxCount)"
        Set-Pool $Name {
            param($x)
            if (-not $x.tags) { Set-Prop $x "tags" ([pscustomobject]@{}) }
            Set-Prop $x.tags $AutoscaleTag $range
            Set-Prop $x "enableAutoScaling" $false
            Set-Prop $x "minCount" $null
            Set-Prop $x "maxCount" $null
        } "autoscaler off (saved min-max $range)"
        $autoscalerTurnedOff = $true
        Write-Output "  $($Name): waiting $SettleSeconds s so any node AKS adds to match the count registers before the stop lists the nodes..."
        Start-Sleep -Seconds $SettleSeconds
    }
    try {
        Set-Pool $Name { param($x) Set-Prop $x "powerState" ([pscustomobject]@{ code = "Stopped" }) } "stop (drain, then remove the VMs)"
    }
    catch {
        # The pool is still running (e.g. AKS refused the stop with UnsatisfiablePDB):
        # do not leave it with the autoscaler off until the morning Start.
        if ($autoscalerTurnedOff) {
            try { Restore-Autoscaler $Name }
            catch { Write-Error -ErrorAction Continue "  $($Name): could not restore the autoscaler: $($_.Exception.Message)" }
        }
        throw
    }

    # In both runs above the pool's count after the stop equalled the number of
    # leftover VMs (1 and 4), so count > 0 is taken as "VMs survived the stop" and
    # fails the job loudly instead of letting them run unnoticed all night.
    # (Expected 0 after a clean stop -- confirm on the first supervised run.)
    $after = (Get-Pool $Name).properties
    if ([int]$after.count -gt 0) {
        throw "Agent pool '$Name' is Stopped but still reports count=$($after.count): VMs that joined during the stop are still running. Run Start, then Stop again."
    }
}

function Start-Pool([string]$Name) {
    $p = (Get-Pool $Name).properties
    if ($p.powerState.code -ne "Running") {
        Set-Pool $Name { param($x) Set-Prop $x "powerState" ([pscustomobject]@{ code = "Running" }) } "start (previous node count)"
    }
    else {
        Write-Output "  $($Name): already Running."
    }
    # Stop left the autoscaler off with min-max in the tag: turn it back on.
    Restore-Autoscaler $Name
}

# One pool failing must not leave the others in the wrong state: carry on, then
# fail the job at the end so the failure is visible in the Automation job list.
$failed = @()
foreach ($pool in ($NodePools -split "," | ForEach-Object { $_.Trim() } | Where-Object { $_ })) {
    Write-Output "Pool '$pool': $Action"
    try {
        if ($Action -eq "Stop") { Stop-Pool $pool } else { Start-Pool $pool }
    }
    catch {
        Write-Error -ErrorAction Continue "Pool '$pool': $($_.Exception.Message)"
        $failed += $pool
    }
}

if ($failed.Count -gt 0) {
    throw "$Action failed for pool(s): $($failed -join ', '). The other pools were processed."
}
if ($Action -eq "Start") {
    Write-Output "Note: nodes are provisioning. Workloads need several more minutes to become Ready."
}
Write-Output "Done."
