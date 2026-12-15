# WAN interface playbook: decision tree

How `playbooks/juniper/wan_interfaces.yml` decides what to do, what it changes on the device, and how to undo it.
It covers the role `junos_wan_interface` and the manual rollback playbook
`playbooks/juniper/wan_interfaces_rollback.yml` with its role `junos_wan_rollback`. Task names in this document are
the exact task names of the roles.

## Inputs

| Input | Where it comes from | Effect |
| --- | --- | --- |
| `junos_username`, `junos_password` | Prompts 1 and 2 | NETCONF login used by every device task. |
| `change_number` | Prompt 3 | Ends up in every commit comment as `CHANGE#<number>` and identifies this run's commits in the switch's commit history. |
| `juniper_interfaces` | Device metadata (`inventories/<env>/host_vars/<device>/metadata.yml`) | Every interface of this device that the run configures: name, description, IPv4 address (`wan.ipv4_cidr`, required), unit, OSPF area, MPLS family, deactivated protocols, optional CoS. |
| `wan_defaults` | Role `junos_wan_interface` (`vars/main.yml`) | Fallbacks for unit, OSPF area, MPLS family and the deactivated protocols. |
| `junos_wan_interface_post_check_commands` | Role default, overridden in the device's `metadata.yml` | The `show` commands of the post-check. |
| `junos_wan_interface_confirm_minutes` | Role `junos_wan_interface`, default 10 | Minutes until Junos reverts a commit that was not confirmed. |

Any prompted value passed with `-e` skips its prompt (`-e change_number=CHG123`).

## Decision tree

```mermaid
flowchart TD
    start(["Run playbooks/juniper/wan_interfaces.yml"]) --> p_user["Prompt: Enter Junos username"]
    p_user --> p_pass["Prompt: Enter Junos password (not echoed)"]
    p_pass --> p_change["Prompt: Enter Change Number"]
    p_change --> t00["Stop when a requested interface cannot be configured"]
    t00 --> d_pre{"Any interface in group metadata missing wan.ipv4_cidr?"}
    d_pre -->|"yes"| stop_addr[/"Stop, exit 2: names interface and device. No device contacted, nothing changed."/]
    d_pre -->|"no"| t01["Collect target interface names"]
    t01 --> t02["Skip this device when it defines no interfaces"]
    t02 --> d_def{"This device defines an interface?"}
    d_def -->|"no"| t02b["Leave this device untouched"]
    t02b --> stop_skip(["Device skipped; next device continues"])
    d_def -->|"yes"| t02c["Read interface list to verify target ports exist"]
    t02c --> t02d["Fail if a target interface does not exist on the switch"]
    t02d --> d_port{"Every target port present in show interfaces terse?"}
    d_port -->|"no"| stop_port[/"Stop, exit 2: lists missing port(s). Nothing changed."/]
    d_port -->|"yes"| t03["Pre-check existing interface and protocol configurations"]
    t03 --> d_rpc{"get-configuration answered?"}
    d_rpc -->|"no"| stop_pre[/"Stop, exit 2: task failed. Nothing changed."/]
    d_rpc -->|"yes"| t04["Parse existing configuration per interface"]
    t04 --> t04b["Dry-run the WAN interface configuration before prompting"]
    t04b --> t04c["Dry-run WAN interface template configuration (check mode + diff)"]
    t04c --> d_dry{"Switch accepted the dry-run load?"}
    d_dry -->|"no"| t04d["Stop when the switch rejects the dry-run configuration"]
    t04d --> stop_dry[/"Stop, exit 2: Junos validation error. Nothing changed."/]
    d_dry -->|"yes, diff shown"| t05["Ask whether to keep or delete existing interface configuration"]
    t05 --> d_cfg{"Any target with existing interface config?"}
    d_cfg -->|"no, prompts skipped"| t09b["Read the commit history before making changes"]
    d_cfg -->|"yes, one prompt per such target"| d_keep{"Any answer 'keep'?"}
    d_keep -->|"yes"| t06["Exit playbook when user chooses to keep existing config"]
    t06 --> stop_keep(["Play ends, exit 0. Nothing changed."])
    d_keep -->|"no"| t07["Fail if the answer for an existing configuration was neither 'keep' nor 'delete'"]
    t07 --> d_ans{"Any answer other than 'keep' or 'delete'?"}
    d_ans -->|"yes, also empty answer"| stop_ans[/"Stop, exit 2: Answer is neither 'keep' nor 'delete'. Nothing changed."/]
    d_ans -->|"no, every answer 'delete'"| t08["Ask second confirmation before deleting existing interface config"]
    t08 --> t09["Fail if second deletion confirmation was not 'YES'"]
    t09 --> d_yes{"Every second answer exactly 'YES'?"}
    d_yes -->|"no"| stop_yes[/"Stop, exit 2: Deletion not confirmed with 'YES'. Nothing changed."/]
    d_yes -->|"yes"| t09b
    t09b --> t09c["Fail if another confirmed commit is already pending"]
    t09c --> d_pend{"Entry 0 has a pending confirmed commit?"}
    d_pend -->|"yes"| stop_pend[/"Stop, exit 2: another confirmed commit is pending. Nothing changed."/]
    d_pend -->|"no"| t09d["Record the newest commit as the run marker"]
    t09d --> t10["Save the current configuration before changing anything"]
    t10 --> d_bk{"Backup file written?"}
    d_bk -->|"no"| stop_bk[/"Stop, exit 2: backup failed. Nothing changed."/]
    d_bk -->|"yes, under backup/"| t10b["Read the configuration right before making changes"]
    t10b --> t11["Apply the change with automatic rollback"]

    subgraph blk["block"]
        t11a["Delete confirmed existing interface configurations: commit confirmed"]
        t11b["Apply WAN interface template configuration: commit confirmed"]
        t11v1["Verify the applied configuration matches the template (check mode + diff)"]
        t11v2["Fail if the switch configuration still differs from the template"]
        t11c["Post-check interface configuration and protocol participation"]
        t11d["Fail if active protocol state remains on a target interface"]
        t11h["Read the commit history before confirming"]
        t11e["Confirm the committed change before the revert timer expires"]
        t11a --> t11b --> t11v1 --> t11v2 --> t11c --> t11d --> t11h --> t11e
    end
    t11 --> t11a

    subgraph rsc["rescue"]
        r0["Record the task that failed"]
        r_hr["Read the commit history before deciding on rollback"]
        r_h1["Read the commit history in rescue"]
        r_hf["Note that the commit history could not be read in rescue"]
        r1d{"History ok, marker found, 1..49 commits, all tagged with CHANGE#?"}
        r_rb["Attempt automatic rollback when only this run committed"]
        r1["Roll back the commits of this run"]
        r1ok["Record that the automatic rollback succeeded"]
        r1no["Note that the automatic rollback failed"]
        r2["Stop with the failure and the rollback outcome"]
        r0 --> r_hr --> r_h1
        r_h1 -->|"ok"| r1d
        r_h1 -.->|"read failed"| r_hf --> r2
        r1d -->|"no: 0 commits, missing marker, or foreign commit"| r2
        r1d -->|"yes"| r_rb --> r1
        r1 -->|"ok"| r1ok --> r2
        r1 -.->|"rollback failed"| r1no --> r2
    end
    t11a -.->|"task failed"| r0
    t11b -.->|"task failed"| r0
    t11v1 -.->|"task failed"| r0
    t11v2 -.->|"diff found"| r0
    t11c -.->|"task failed"| r0
    t11d -.->|"post-check failed"| r0
    t11h -.->|"task failed"| r0
    t11e -.->|"task failed"| r0

    subgraph alw["always"]
        a_h["Refresh the commit history for the summary"]
        a_h1["Read the commit history for the report"]
        a_hok["Record that the final commit history read succeeded"]
        a_hno["Note that the final commit history read failed"]
        a_c["Read the configuration after the run for the report"]
        a_c1["Read the configuration after the run"]
        a_cok["Record that the post-run configuration read succeeded"]
        a_cno["Note that the post-run configuration read failed"]
        a_i["Read target interface link states for the report"]
        a_i1["Read interface states after the run"]
        a_iok["Record that the interface state read succeeded"]
        a_ino["Note that the interface state read failed"]
        a_rep["Report configuration changes and interface states"]
        s1["Summarise the run"]
        a_h --> a_h1
        a_h1 -->|"ok"| a_hok --> a_c
        a_h1 -.->|"failed"| a_hno --> a_c
        a_c --> a_c1
        a_c1 -->|"ok"| a_cok --> a_i
        a_c1 -.->|"failed"| a_cno --> a_i
        a_i --> a_i1
        a_i1 -->|"ok"| a_iok --> a_rep
        a_i1 -.->|"failed"| a_ino --> a_rep
        a_rep --> s1
    end
    t11e -->|"all tasks passed"| a_h
    r2 -.->|"after the rescue"| a_h
    s1 --> d_sum{"Did the block fail?"}
    d_sum -->|"no"| ok(["Exit 0: Change applied and confirmed."])
    d_sum -->|"yes"| stop_resc[/"Exit 2: Run failed; see the messages above."/]

    t11a -.->|"controller killed, SSH lost or host unreachable"| ext[/"No rescue runs. Junos reverts the last unconfirmed commit after 10 minutes."/]
    t11b -.->|"controller killed, SSH lost or host unreachable"| ext
    ext --> advice["Check show system commit, then use manual rollback if needed and re-run"]
```

## Step by step

### 1. Prompts

The play asks three things: `Enter Junos username`, `Enter Junos password` (not echoed) and `Enter Change Number`.
Nothing has been read from or written to the device at this point. A run configures every interface of each device's
metadata; there is no prompt to limit it to some of them.

### 2. Per-device validation

The play runs with `serial: 1`: every device of `juniper_wan` is asked, checked and changed on its own, and the run
moves to the next device when the previous one is finished (applied and confirmed, stopped by an answer, or
skipped). Each device reads its interface data from its own `metadata.yml`
(`inventories/<env>/host_vars/<device>/metadata.yml`); `hosts.yml` lists every device with its IP in `ansible_host`.
To run against one device only, add `--limit <device-ip>`.

1. `Stop when a requested interface cannot be configured` (runs on each device before any device task). The play
   configures every interface of the group's metadata, so an entry without `wan.ipv4_cidr` stops the whole play with
   `<name> on <device> has no wan.ipv4_cidr in metadata.yml.`, followed by `Nothing was changed.`
2. `Collect target interface names`: every name in this device's metadata, in the order of `metadata.yml`.
3. `Skip this device when it defines no interfaces` prints a message when `juniper_interfaces` is missing or empty;
   `Leave this device untouched` then ends the play for this device only. The run continues with the next device and
   ends with `failed=0`.

### 3. Pre-flight port check, pre-check and dry run

All three steps are read-only (nothing is committed) and run before the first prompt. If any step fails, the play
stops with `Nothing was changed.` and writes no backup file and no end-of-run report.

1. `Read interface list to verify target ports exist` runs `show interfaces terse`.
2. `Fail if a target interface does not exist on the switch` checks every target name against the interface column of
   `show interfaces terse` (`^<name>\s+\S+\s+\S+`, so logical units such as `ge-0/0/4.0` or longer prefixes such as
   `ge-0/0/40` do not match `ge-0/0/4`, and empty output fails safe). A missing port stops the run immediately.
3. `Pre-check existing interface and protocol configurations`. One NETCONF `get-configuration` with `display set`
   returns the whole running configuration. It is a single call on purpose: `junos_command` drops everything after
   `|` and reports an empty sub-hierarchy as `Display format 'set' is not supported by remote device`.
4. `Parse existing configuration per interface`. For each target interface the role collects the `set`/`deactivate
   interfaces` lines and the `set`/`deactivate protocols ospf|ldp|mpls|rsvp` lines that mention the interface. An
   interface has "existing configuration" when it has at least one interface line.
5. `Dry-run the WAN interface configuration before prompting` wraps `Dry-run WAN interface template configuration` in
   a `block`/`rescue`. It loads `wan_interface_dry_run.j2` (`src_format: set`) with `check_mode: true` and `diff:
   true`: Junos locks, loads, validates, returns the candidate diff, discards, and unlocks without committing. For
   any target that already has interface configuration, `wan_interface_dry_run.j2` emits `delete interfaces <name>`
   before including `wan_interface.j2` so switches whose unused ports carry `family ethernet-switching` (such as the
   EX2300) validate the true net change without a false family conflict while still validating every template line.
   If Junos rejects any line, `Stop when the switch rejects the dry-run configuration` stops the run with the switch
   error and `Nothing was changed.`

### 4. Keep or delete

1. `Ask whether to keep or delete existing interface configuration`. One prompt per target that has existing
   configuration; it prints the host, the interface, the found lines and the protocol lines (or `None`). Targets
   without configuration skip the prompt. With a non-interactive stdin the prompt is skipped and the answer is
   empty.
2. `Exit playbook when user chooses to keep existing config`. If any answer is `keep` (case-insensitive) the play
   ends for this host with nothing changed, whatever was answered for the other interfaces.
3. `Fail if the answer for an existing configuration was neither 'keep' nor 'delete'`. Any other answer, including
   the empty one of a non-interactive run, stops the play before anything changes.
4. `Ask second confirmation before deleting existing interface config`. Every interface answered `delete` is asked
   again: `Type 'YES' in uppercase to proceed (anything else aborts)`.
5. `Fail if second deletion confirmation was not 'YES'`. Anything but exactly `YES` stops the play with nothing
   changed.

### 5. Pre-change commit marker, backup and configuration snapshot

These tasks run only after all pre-flight checks and prompts succeed, right before the change block:

1. `Read the commit history before making changes` calls RPC `get-commit-information` with `display: json`.
2. `Fail if another confirmed commit is already pending` inspects sequence `0` (the newest entry). If its `comment`
   contains `commit confirmed, rollback in`, another session has a pending confirmed commit that this run's first
   commit would permanently confirm, so the play stops with `Nothing was changed.` Historical confirmed commits keep
   that phrase in older entries even after they were confirmed, so only entry `0` indicates an active pending timer.
3. `Record the newest commit as the run marker` records entry `0`'s `date-time` in
   `junos_wan_interface_commit_marker`. Every commit-count and rollback decision later in the run compares the
   switch's commit history against this marker instead of trusting Ansible task `changed` flags.
4. `Save the current configuration before changing anything` writes the running configuration in `set` format to
   `backup/<host>_config.<YYYY-MM-DD@HH:MM:SS>` relative to the role/working directory. It stays a separate read-only
   task so a backup failure stops before any commit. The file contains the hashed secrets of the device: keep it out
   of any repository. Paths that stopped earlier (`keep`, missing IPv4 address, missing port, rejected dry run,
   invalid answer, missing `YES`, pending confirmed commit) write no file.
5. `Read the configuration right before making changes` runs `get-configuration` with `display: set` right before the
   change block (the earlier pre-check read predates the interactive prompts). The end-of-run report diffs this
   snapshot against the configuration read at the end of the run.

### 6. The change, inside `Apply the change with automatic rollback`

Every task of the block that fails goes to the rescue section below.

1. `Delete confirmed existing interface configurations`. For each interface confirmed with `YES`:
   `delete interfaces <name>`, committed as `commit confirmed` with a 10-minute timer and the comment
   `CHANGE#<number> Pre-clean delete <name>`. One commit per interface.
2. `Apply WAN interface template configuration`. The template `wan_interface.j2` is rendered for the target
   interfaces only (description, unit and address, MPLS family, class-of-service, then for each protocol of
   `deactivate_protocols` a `set protocols … interface` line followed by its `deactivate` line). The `set` lines are
   loaded and committed as `commit confirmed` with the comment
   `CHANGE#<number> WAN Interface <names> Configuration`. When the rendered lines are already in the configuration
   nothing is committed and the task reports `changed: false`.
3. `Verify the applied configuration matches the template` loads `wan_interface.j2` again with `check_mode: true`
   and `diff: true` (discarded, nothing committed).
4. `Fail if the switch configuration still differs from the template` asserts that the verification load reported
   `changed: false`. Any remaining difference fails the block and triggers automatic rollback in `rescue`.
5. `Post-check interface configuration and protocol participation`. For each target: `show configuration interfaces
   <name>` followed by every command of `junos_wan_interface_post_check_commands`. The `| match` filter of the
   original commands was removed because the module drops it; the filtering happens in the next task.
6. `Fail if active protocol state remains on a target interface`. For every interface and every check command the
   output must not mention the interface name (as a whole word). One mention fails the play after all combinations
   were checked.
7. `Read the commit history before confirming` refreshes `get-commit-information` JSON from the switch so the
   confirming commit condition reflects real commits on the switch rather than task `changed` flags.
8. `Confirm the committed change before the revert timer expires`. Runs only when the commit history shows at least
   one commit tagged `CHANGE#<number>` since the marker: a plain `commit` cancels the revert timer. The confirming
   entry appears at sequence `0` (newest) with neither a `comment` nor a `CHANGE#` log.

### 7. Rescue: truthful automatic rollback

`junos_wan_interface_commits_made` counts commit-history entries newer than `junos_wan_interface_commit_marker` whose
`log` matches `^CHANGE#<number>(\s|$)`. Every read and rollback task in `rescue` is wrapped in a nested
`block`/`rescue` so both module failures and unhandled NETCONF `ConnectionError` exceptions are caught without using
`ignore_errors`.

1. `Record the task that failed` saves `ansible_failed_task['name']` and `ansible_failed_result['msg']` before nested
   rescue blocks can overwrite them.
2. `Read the commit history before deciding on rollback` runs `Read the commit history in rescue`
   (`get-commit-information`, `display: json`). If that read fails, `Note that the commit history could not be read
   in rescue` records that history is unavailable so no rollback is attempted.
3. `Attempt automatic rollback when only this run committed` runs only when the rescue history read succeeded, the
   starting marker is still present in the history, there are 1 to 49 commits since the marker, at least one entry
   carries this run's `CHANGE#<number>` tag, and there are no foreign commits since the marker. The sole allowed
   untagged entry is sequence `0` when the failed task itself is `Confirm the committed change before the revert
   timer expires` (confirming commits carry no tag). When safe, `Roll back the commits of this run` runs
   `rollback <depth>` (the total number of commits since the marker) with comment
   `CHANGE#<number> Rollback after failed run`; `Record that the automatic rollback succeeded` records success, or
   nested rescue `Note that the automatic rollback failed` records failure.
4. `Stop with the failure and the rollback outcome` stops the play with the failed task, its message, and one of six
   outcomes:
   - History unreadable in rescue: no rollback attempted; check `show system commit`, pending timer, or manual
     rollback playbook.
   - Starting marker not found in history: no rollback attempted; check `show system commit`, pending timer, or
     manual rollback playbook.
   - Zero commits since marker: `Commits made by this run: 0. The switch's commit history shows no commit from this
     run. Nothing was committed, nothing to roll back.`
   - Foreign commit(s) present (or rollback guard not satisfied): automatic rollback skipped, prints the commits
     since the marker, notes the revert timer, and points to `show system commit` and
     `playbooks/juniper/wan_interfaces_rollback.yml`.
   - Automatic rollback succeeded: prints commit count, rollback depth, and
     `The device is back at its configuration from before this run.`
   - Automatic rollback failed: prints `Automatic rollback failed.`, notes the 10-minute timer and manual rollback
     playbook, and warns that after a delete run the timer may only undo the apply.

An unreachable host does not enter the rescue section. The timer of the last unconfirmed commit then runs out
after 10 minutes. A fresh run is undone completely; a delete + apply run is only undone back to the state after
the delete, because the apply commit confirmed the delete commit. See the failure modes.

### 8. End-of-run report and summary (`always`)

Every exit from the change block (success, failure, or rollback) executes the `always` section. Each read is wrapped
in its own nested `block`/`rescue` so a connection failure during reporting degrades gracefully instead of masking
the real run outcome:

1. `Refresh the commit history for the summary` runs `Read the commit history for the report`
   (`Record that the final commit history read succeeded` / `Note that the final commit history read failed`).
2. `Read the configuration after the run for the report` runs `Read the configuration after the run`
   (`get-configuration`, `display: set`; `Record that the post-run configuration read succeeded` /
   `Note that the post-run configuration read failed`).
3. `Read target interface link states for the report` runs `Read interface states after the run`
   (`show interfaces terse`; `Record that the interface state read succeeded` /
   `Note that the interface state read failed`).
4. `Report configuration changes and interface states` prints:
   - Target interfaces and whether the run succeeded or failed;
   - Added (`+`) and removed (`-`) lines per target interface compared to the snapshot right before the change block;
   - Non-target changed lines as a count only (never printed, because the full configuration contains hashed secrets);
   - After a rollback, explicit verification of whether the switch configuration is `identical to the configuration
     before the run` or how many lines still differ;
   - Every commit since the run marker;
   - Admin and link state of each target interface from `show interfaces terse` (down links are reported and do not
     fail the run).
5. `Summarise the run` prints the target interfaces, backup path, commits made (or `unknown (history unreadable)`),
   and either `Change applied and confirmed.` or `Run failed; see the messages above.`

## Outcomes

| Path | Commits made | Device afterwards | How to undo |
| --- | --- | --- | --- |
| Missing IPv4 address (stopped before any device task), missing port, pre-check failure, dry run rejected, `keep`, invalid answer, missing `YES`, pending confirmed commit of another session, backup failure | 0 | Unchanged; no end-of-run report | Nothing to undo. |
| Device defines no interface | 0 | Skipped, unchanged | Nothing to undo. |
| Fresh interface, verify and post-check pass | apply, then confirming commit | New configuration active, timer off; report printed | Manual rollback playbook; count entries (normally `2`). |
| `delete` + `YES`, verify and post-check pass | one per deleted interface, apply, confirming commit | Old interface configuration removed, new one active; report printed | Manual rollback playbook; count entries (normally `deletes + 2`). |
| Junos rejects apply `set` lines, post-apply verify finds a diff, post-check fails, or a post-check command errors | 0, or commits verified in history (rolled back when all belong to this run) | Configuration from before the run; report verifies `identical to the configuration before the run` | Done by the rescue section; if rollback was skipped or failed, use the timer or manual rollback playbook. |
| Foreign commit occurred during the run before a failure | This run's commits plus the foreign commit | Left untouched by rescue (no automatic rollback); report printed | Review `show system commit` and use the manual rollback playbook with care. |
| Controller killed, SSH lost or host unreachable after a commit | Unconfirmed | Change active for at most 10 minutes; Junos then reverts the last unconfirmed commit: a fresh run completely, a delete + apply run only back to the state after the delete | Wait for the timer and check `show system commit`; after a delete run use the manual rollback playbook to reach the state before the run; re-run to apply again. |

## Manual rollback

To roll back one device only, add `--limit <device-ip>` to the command.

`playbooks/juniper/wan_interfaces_rollback.yml` asks for `junos_username`, `junos_password` and `change_number`,
then runs the role `junos_wan_rollback`:

1. `Show the commit history` runs `show system commit`; `Print the commit history` prints it, newest entry first.
2. `Ask for the rollback ID`: `Enter rollback ID (1-49; 0 or Enter aborts):`.
3. `Exit when no rollback ID was given`: Enter, `0` or a non-interactive stdin ends the play without changing
   anything.
4. `Fail if the answer is not a rollback ID`: anything but a whole number from 1 to 49, written without leading
   zeros or a sign (`07`, `+2` and `-3` are rejected too), stops the play.
5. `Roll back the device` runs `rollback <ID>` as a new commit with the comment
   `CHANGE#<number> Rollback <ID> requested by operator`.
6. `Show the commit history again` and `Print the commit history after the rollback` show the result.
7. `Show the interface configuration after the rollback` and
   `Print the interface configuration after the rollback` print every interface of `juniper_interfaces`.

Which ID to use (verified against `show system commit` on `10.0.0.203`):

- Count the entries in the printed history from entry `0` (top, newest) down to and including the oldest entry of the
  run you want to undo. That count is the rollback ID (equivalently, the sequence number of the entry right below
  the oldest entry of that run).
- The commits made by this playbook carry `CHANGE#<number>` in their log: `Pre-clean delete <interface>`,
  `WAN Interface <interfaces> Configuration`, `Rollback after failed run`, `Rollback <ID> requested by operator`.
  The confirming commit of a successful run is a plain entry without `CHANGE#` at sequence `0`, **directly above**
  (newer than) the apply entry.
- Historical confirmed commits keep `commit confirmed, rollback in 10mins` in their entry even after confirmation;
  only entry `0` having that text means a confirmed commit is currently pending.
- A fresh run therefore creates 2 entries (apply `1`, confirming `0` -> rollback `2`), and a `delete` + apply run
  with `D` deleted interfaces creates `D + 2` entries (for example, 1 deleted interface -> rollback `3`; 4 deleted
  interfaces -> rollback `6`).
- `rollback <ID>` restores the whole configuration from ID commits ago: a change someone else committed in between
  is undone as well.
- An ID beyond the device's commit history makes `Roll back the device` fail; the play stops and nothing changes.

## Failure modes

| What happens | Why | What the device does | What to do |
| --- | --- | --- | --- |
| `<name> on <device> has no wan.ipv4_cidr in metadata.yml` | An entry of the group's metadata has no IPv4 address. | Nothing; the play stops before any device task. | Add `wan.ipv4_cidr` to the entry, or remove the entry when the interface must not be configured. |
| Device skipped (`left untouched`) | The device's `metadata.yml` defines no interface (`juniper_interfaces` is missing or empty). | Nothing on this device. | Nothing to repair; define the interfaces in that device's `metadata.yml` to configure them there. |
| `Target interface(s) not present on <device>` | A target name is not in `show interfaces terse` on that switch (for example a non-existent port). | Nothing; stops before pre-check, dry run, prompt or backup. | Fix the interface name in that device's `metadata.yml`. |
| `Dry run of the WAN interface configuration failed` | Junos rejected a template line during check-mode validation (bad IP/prefix, unsupported feature, invalid statement). | Nothing committed; candidate discarded. Stops before the first prompt. | Fix the device's `metadata.yml` or template; re-run. |
| `Answer '' … is neither 'keep' nor 'delete'` | Stdin was not a terminal, so the prompt was skipped, or the answer was mistyped. | Nothing. | Run from a terminal. |
| `Deletion of … not confirmed with 'YES'` | Second confirmation was not exactly `YES`. | Nothing. | Nothing to repair; re-run. |
| `A confirmed commit is already pending on <device>` | Entry `0` of `show system commit` has an active `commit confirmed, rollback in` timer from another session. | Nothing; stops before backup or any commit so the other session's change is not accidentally confirmed. | Confirm or roll back the pending commit on the switch first, then re-run. |
| Apply task fails (`Junos rejects the lines`) | The platform does not accept a line during the live load. | Nothing committed for the apply; any earlier deletes visible in commit history are rolled back by rescue. | Fix the inventory entry or the template; re-run. |
| Post-apply verification fails (`switch configuration still differs from the template`) | Re-loading `wan_interface.j2` in check mode after apply still reports a diff. | Rolled back by the rescue section. | Inspect the diff printed above and check the template or platform behaviour. |
| Post-check fails | The interface is mentioned in the output of a check command: a protocol is still active on it. | Rolled back by the rescue section. | Check the template's `deactivate_protocols` for that protocol. |
| A post-check command errors | The platform does not know the command (RPC error). | Rolled back by the rescue section. | Override `junos_wan_interface_post_check_commands` for that device in `metadata.yml`. |
| A commit succeeds on the switch while its task result is lost or reports `changed: false` | Connection/unlock glitch after commit. | Rescue reads `get-commit-information` from the switch, sees the real commit(s) tagged `CHANGE#<number>`, and rolls back the true depth. | Review the end-of-run report to verify `identical to the configuration before the run`. |
| Another change is committed during the run | Another administrator's commit appears above the marker without this run's `CHANGE#` tag (and confirms any pending confirmed commits). | Rescue skips automatic rollback so the other administrator's commit is not silently undone, and lists every commit since the marker. | Review `show system commit` and use the manual rollback playbook with care (it undoes everything in between). |
| Commit history unreadable in rescue (or starting marker rolled off 50-entry history) | Connection error during rescue or >50 commits occurred. | No automatic rollback attempted. | Check `show system commit`; any pending confirmed commit reverts after 10 minutes, or run `playbooks/juniper/wan_interfaces_rollback.yml`. |
| Rollback fails | The device refused `rollback <N>`. | The last unconfirmed commit reverts when its timer runs out (10 minutes); a delete made before it stays. | Run the manual rollback playbook to reach the state before the run. |
| Play dies after a commit | Controller killed, SSH lost or host unreachable: the rescue section never runs. | The last unconfirmed commit reverts when its timer runs out (10 minutes); earlier deletes stay. | Check `show system commit`; after a delete run use the manual rollback playbook; re-run the playbook to apply again. |
| Timer runs out between the apply and the confirming commit | The post-check took longer than the timer (10 minutes). | Junos reverts the apply; the confirming commit then has nothing left to confirm. | Not reachable in practice; re-run to apply again. |

## Post-check commands

Role default (`roles/junos_wan_interface/defaults/main.yml`, where a device's `metadata.yml` can override it):
`show ospf neighbor`, `show ldp neighbor`, `show mpls interface`, `show rsvp session`. The metadata of `10.0.0.203`
overrides the list with the first, second and fourth command because the EX2300 at `10.0.0.203` rejects
`show mpls interface`. A command the device rejects is an RPC error and takes the rollback path, so override the list
in the device's `metadata.yml` when a platform differs. The check compares each output against the interface name,
as a whole word.
