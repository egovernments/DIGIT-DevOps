# disk-attach-remediation

A self-healing CronJob for unified-dev (AKS) that clears pods stuck on **Azure
managed-disk attach failures that a reschedule fixes** — i.e. the target node is at
its per-node data-disk LUN cap (`Standard_D4as_v5` = 8) or the disk is still attached
elsewhere (`Multi-Attach`). These happen when a burst reschedule (a whole-pool
node-image reimage, or any mass pod movement) bin-packs more than 8 disk-bound pods
onto one node while other nodes sit near-empty.

## What it does (every 30 min)

1. Finds pods with a recent `FailedAttachVolume` event whose message matches the
   disk-attach-relocation signatures (`Multi-Attach`, `cannot find Lun`,
   `in current disk list`, `could not be found on node`). It ignores every other
   failure (image pull, config, etc.).
2. Keeps only the ones still not Ready.
3. Cordons the nodes currently at the LUN cap, so a freed pod cannot re-pack a full
   node (the bulk-delete mistake).
4. Deletes the stuck pods **one at a time** with a pause → each reschedules onto a
   node with a free LUN.
5. Uncordons the nodes (always, via a trap; a stale cordon from a killed run is
   recovered at the start of the next run via the `disk-attach-remediation/cordoned`
   node annotation).

## Scope and tuning

- Env knobs on the CronJob: `LUN_CAP` (8), `MAX_DELETE` (15/run), `PAUSE` (20s).
- Image `alpine/k8s:1.34.1` (already pulled in-cluster; has kubectl + jq).
- RBAC: delete pods + read events cluster-wide, patch nodes (cordon),
  list volumeattachments.

## Caveat

This is a **reactive backstop**, not a cure. It shortens the outage after a reshuffle;
it does not prevent the reshuffle. The durable fixes are to stop the unattended
whole-pool node-image reimage (`nodeOsUpgradeChannel`) and/or give per-node LUN
headroom (larger SKU). A disk that is genuinely *deleted* in Azure (not just over-cap)
cannot be fixed by rescheduling — such a pod would be re-flagged each run; `MAX_DELETE`
bounds the churn and the Job log shows it.
