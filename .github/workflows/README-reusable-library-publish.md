# Reusable Library Publish

`reusable-library-publish.yaml` (`on: workflow_call`) tests a Maven library and
deploys it to Nexus. Any repo can call it, so the publishing rules live in one
place. Libraries don't go through `reusable-build.yaml`: that engine builds
container images, and a library's `FROM scratch` Dockerfile never reaches Nexus.

Callers pin `@reusable-build-v1` like the build engine. The tag moves to
`master` automatically when this file changes (`promote-reusable-tag.yaml`).

## Rules

The run stops before `mvn deploy` if any rule fails. The job summary lists
every failure.

| # | Rule | Stops |
|---|---|---|
| 1 | The calling workflow runs from the repo's default branch. The code to publish is chosen with `build_branch`. | A feature branch with an edited caller that skips the checks. |
| 2 | The version is `<major>.<minor>.<patch>[-<qualifier>][-SNAPSHOT]`. `SNAPSHOT` appears only as the final `-SNAPSHOT`. | `1.0.34-SNAPSHOT-osun`, `1.0.24-dev-snapshot`, `1.0.6-SNAPSHOT_dev_temp`: Maven treats these as releases. |
| 3 | Branches in `publish_branches` (default: the default branch) may publish any valid version. Any other branch may publish only a qualified snapshot, `X.Y.Z-<name>-SNAPSHOT`. | A feature branch replacing `1.0.37-SNAPSHOT`, which services use, or cutting a release. |
| 4 | Compared with the highest plain version in Nexus (`X.Y.Z` or `X.Y.Z-SNAPSHOT`, in either repository), `<major>.<minor>.<patch>` is that version or lower, or the next patch, minor or major bump. A plain snapshot whose release exists is refused. | `9.9.9-…` after `1.0.37`. |
| 5 | The version isn't in Nexus yet. Snapshots included, so one version means one build. | A second, different jar under the same snapshot version. |

How the Nexus data is read:
- Rules 4 and 5 read `maven-metadata.xml` from the pom's `distributionManagement` repositories.
- If Nexus can't be reached, the run fails rather than skipping the check.
- Qualified versions such as `1.0.38-impel-stock-4-SNAPSHOT` don't set the highest version. Feature lines therefore can't push the main line ahead.

### Escape hatches

These are inputs to the reusable workflow. A repo exposes them only if it chooses to.

| Input | Effect |
|---|---|
| `allow_snapshot_overwrite: true` | Lets an existing snapshot version get a new build. Releases are never overwritten. |
| `allow_version_jump: true` | Skips rule 4, for a deliberate renumbering. |

### Why snapshots aren't overwritten

Maven snapshots are mutable by design. Each deploy of `1.0.37-SNAPSHOT` adds a
new timestamped build, and consumers silently get the newest. Rule 5 turns that
off: every change gets a new version (`1.0.38-SNAPSHOT`, or
`1.0.38-<name>-2-SNAPSHOT` on a feature line). The version a service declares
then names exactly one build.

The job summary records the Nexus build (for example `1.0.38-20261201.101500-1`)
and the commit it came from.

## Inputs

| Input | Default | |
|---|---|---|
| `library_path` | required | Directory with the library's `pom.xml` (one module) |
| `build_branch` | the run's ref | Branch whose code is built |
| `publish_branches` | the default branch | Comma or space list for rule 3 |
| `dry_run` | `false` | All checks plus `mvn verify`, no deploy |
| `allow_snapshot_overwrite` | `false` | See above |
| `allow_version_jump` | `false` | See above |
| `settings_path` | `<library_path>/settings.xml`, else generated | Maven settings. A generated file has one `<server>` per `distributionManagement` id, with `${nexus.user}`/`${nexus.password}`. |
| `java_version` / `java_distribution` | `17` / `temurin` | JDK |
| `runs_on` | `ubuntu-latest` | Runner. Maven is installed if the runner has none. |

Secrets: `NEXUS_USERNAME` and `NEXUS_PASSWORD`, which are passed to Maven as
`-Dnexus.user` and `-Dnexus.password`.

## Adopting it in a repo

1. Copy `templates/consumer/library/.github/workflows/publish-library.yaml` to
   the repo's default branch.
2. List the libraries and set `library_path`.
3. Add the secrets `NEXUS_USERNAME` and `NEXUS_PASSWORD`.
4. Optional: set the repo variable `LIBRARY_PUBLISH_BRANCHES`, for example
   `master develop`.
5. Run it with **Use workflow from** set to the default branch, and choose the
   branch to publish in **Build from branch**.

## Limits

- **Rules 1 and 3 hold only for the reviewed caller.** Someone with write
  access can still add a different workflow on a branch that uses the
  repo-level Nexus secrets directly. To close that, move `NEXUS_USERNAME` and
  `NEXUS_PASSWORD` into a GitHub environment that only the default branch may
  use.
- **Existing malformed versions stay in Nexus,** such as `1.0.34-SNAPSHOT-osun`
  in releases. The rules only stop new ones; removing old ones is a Nexus admin
  task, after checking nothing depends on them.
