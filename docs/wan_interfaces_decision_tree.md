# WAN interface playbook: decision tree

How `playbooks/juniper/wan_interfaces.yml` decides what to do, what it changes on the device, and how to undo it.
It covers the role `junos_wan_interface` and the manual rollback playbook
`playbooks/juniper/wan_interfaces_rollback.yml` with its role `junos_wan_rollback`. Task names in this document are
the exact task names of the roles.

## Inputs

| Input | Where it comes from | Effect |
| --- | --- | --- |
| `junos_username`, `junos_password` | Prompts 1 and 2 | NETCONF login used by every device task. |
| `change_number` | Prompt 3 | Ends up in every commit comment as `CHANGE#<number>`. |
| `wan_interface_selection` | Prompt 4, default empty | Empty (Enter): every interface in `juniper_interfaces`. Otherwise the typed names, comma-separated. |
| `juniper_interfaces` | Device metadata (`inventories/<env>/host_vars/<device>/metadata.yml`) | The interfaces this device may configure: name, description, IPv4 address (`wan.ipv4_cidr`, required), unit, OSPF area, MPLS family, deactivated protocols, optional CoS. |
| `wan_defaults` | Role `junos_wan_interface` (`vars/main.yml`) | Fallbacks for unit, OSPF area, MPLS family and the deactivated protocols. |
| `junos_wan_interface_post_check_commands` | Role default, overridden in the device's metadata.yml | The `show` commands of the post-check. |
| `junos_wan_interface_confirm_minutes` | Role `junos_wan_interface`, default 10 | Minutes until Junos reverts a commit that was not confirmed. |

Any prompted value passed with `-e` skips its prompt (`-e wan_interface_selection=ge-0/0/8`).

## Decision tree

```mermaid
flowchart TD
    start(["Run playbooks/juniper/wan_interfaces.yml"]) --> p_user["Prompt: Enter Junos username"]
    p_user --> p_pass["Prompt: Enter Junos password (not echoed)"]
    p_pass --> p_change["Prompt: Enter Change Number"]
    p_change --> p_iface["Prompt: Enter interface(s) to configure (Enter = all)"]
    p_iface --> t00["Stop when a requested interface cannot be configured"]
    t00 --> d_pre{"A name defined on no device, or an IPv4 address missing?"}
    d_pre -->|"yes"| stop_undef[/"Stop, exit 2: the message names the problem. No device contacted, nothing changed."/]
    d_pre -->|"no"| t01["Collect target interface names"]
    t01 --> d_sel{"Selection empty?"}
    d_sel -->|"yes"| all["Targets: every name in this device's metadata.yml"]
    d_sel -->|"no"| typed["Targets: the typed names this device defines"]
    all --> t02["Skip this device when it defines none of the requested interfaces"]
    typed --> t02
    t02 --> d_def{"This device defines a requested interface?"}
    d_def -->|"no"| t02b["Leave this device untouched"]
    t02b --> stop_skip(["Device skipped; the next device continues"])
    d_def -->|"yes"| t03["Pre-check existing interface and protocol configurations"]
    t03 --> d_rpc{"get-configuration answered?"}
    d_rpc -->|"no"| stop_pre[/"Stop, exit 2: task failed. Nothing changed."/]
    d_rpc -->|"yes"| t04["Parse existing configuration per interface"]
    t04 --> t05["Ask whether to keep or delete existing interface configuration"]
    t05 --> d_cfg{"Any target with existing interface config?"}
    d_cfg -->|"no, prompts skipped"| t10["Save the current configuration before changing anything"]
    d_cfg -->|"yes, one prompt per such target"| d_keep{"Any answer 'keep'?"}
    d_keep -->|"yes"| t06["Exit playbook when user chooses to keep existing config"]
    t06 --> stop_keep(["Play ends, exit 0. Nothing changed."])
    d_keep -->|"no"| t07["Fail if the answer for an existing configuration was neither 'keep' nor 'delete'"]
    t07 --> d_ans{"Any answer other than 'keep' or 'delete'?"}
    d_ans -->|"yes, also an empty answer"| stop_ans[/"Stop, exit 2: Answer is neither 'keep' nor 'delete'. Nothing changed."/]
    d_ans -->|"no, every answer 'delete'"| t08["Ask second confirmation before deleting existing interface config"]
    t08 --> t09["Fail if second deletion confirmation was not 'YES'"]
    t09 --> d_yes{"Every second answer exactly 'YES'?"}
    d_yes -->|"no"| stop_yes[/"Stop, exit 2: Deletion not confirmed with 'YES'. Nothing changed."/]
    d_yes -->|"yes"| t10
    t10 --> d_bk{"Backup file written?"}
    d_bk -->|"no"| stop_bk[/"Stop, exit 2: task failed. Nothing changed."/]
    d_bk -->|"yes, under backup/"| t11["Apply the change with automatic rollback"]

    subgraph blk["block"]
        t11a["Delete confirmed existing interface configurations: delete interfaces, commit confirmed"]
        t11b["Apply WAN interface template configuration: load the set lines, commit confirmed"]
        t11c["Post-check interface configuration and protocol participation"]
        t11d["Fail if active protocol state remains on a target interface"]
        t11e["Confirm the committed change before the revert timer expires: plain commit, only when a commit was made"]
        t11a --> t11b --> t11c --> t11d --> t11e
    end
    t11 --> t11a

    subgraph rsc["rescue"]
        r1d{"Commits made by this run?"}
        r1["Roll back the commits of this run"]
        r1ok{"rollback accepted by the device?"}
        r2["Stop with the failure and the rollback outcome"]
        r1d -->|"0"| r2
        r1d -->|"1 or more"| r1
        r1 --> r1ok
        r1ok -->|"yes"| r2
        r1ok -->|"no"| r2
    end
    t11a -.->|"task failed"| r1d
    t11b -.->|"task failed"| r1d
    t11c -.->|"task failed"| r1d
    t11d -.->|"post-check failed"| r1d
    t11e -.->|"task failed"| r1d

    subgraph alw["always"]
        s1["Summarise the run"]
    end
    t11e -->|"all tasks passed"| s1
    r2 -.->|"after the rescue"| s1
    s1 --> d_sum{"Did the block fail?"}
    d_sum -->|"no"| ok(["Exit 0: Change applied and confirmed."])
    d_sum -->|"yes"| stop_resc[/"Exit 2: Run failed; see the messages above."/]

    t11a -.->|"controller killed, SSH lost or host unreachable"| ext[/"No rescue runs. Junos reverts the last unconfirmed commit after 10 minutes."/]
    t11b -.->|"controller killed, SSH lost or host unreachable"| ext
    ext --> advice["Check show system commit, then re-run the playbook to apply again"]
```

## Step by step

### 1. Prompts

The play asks four things: `Enter Junos username`, `Enter Junos password` (not echoed), `Enter Change Number` and
`Enter interface(s) to configure (e.g. xe-0/0/1, comma-separated; press Enter for all defined in the inventory)`.
Nothing has been read from or written to the device at this point.

### 2. Per-device selection and validation

The play runs with `serial: 1`: every device of `juniper_wan` is asked, checked and changed on its own, and the run
moves to the next device when the previous one is finished (applied and confirmed, stopped by an answer, or
skipped). Each device reads its interface data from its own `metadata.yml`
(`inventories/<env>/host_vars/<device>/metadata.yml`); `hosts.yml` lists every device with its IP in `ansible_host`.
To run against one device only, add `--limit <device-ip>`.

1. `Stop when a requested interface cannot be configured` (runs on each device before any device task). A typed
   name that no device of the group defines, or a selected entry without `wan.ipv4_cidr`, stops the whole play with
   `Not defined on any device of juniper_wan: <names>. Defined: <names>.` or
   `<name> on <device> has no wan.ipv4_cidr in metadata.yml.`, followed by `Nothing was changed.`
2. `Collect target interface names`. An empty selection means every name in this device's metadata. A typed
   selection is split on commas, each name is trimmed, empty entries are dropped and duplicates are removed; the
   device keeps the typed names that its metadata defines.
3. `Skip this device when it defines none of the requested interfaces` prints a message naming the requested and the
   defined names; `Leave this device untouched` then ends the play for this device only. The run continues with the
   next device and ends with `failed=0`.

### 3. Pre-check

1. `Pre-check existing interface and protocol configurations`. One NETCONF `get-configuration` with `display set`
   returns the whole running configuration. It is a single call on purpose: `junos_command` drops everything after
   `|` and reports an empty sub-hierarchy as `Display format 'set' is not supported by remote device`.
2. `Parse existing configuration per interface`. For each target interface the role collects the `set`/`deactivate
   interfaces` lines and the `set`/`deactivate protocols ospf|ldp|mpls|rsvp` lines that mention the interface. An
   interface has "existing configuration" when it has at least one interface line.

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

### 5. Backup

`Save the current configuration before changing anything` writes the running configuration in `set` format to
`backup/<host>_config.<YYYY-MM-DD@HH:MM:SS>` relative to the directory the playbook was started from. The task
counts as `changed` because a file was written. It is a separate task from the commits because `backup: true`
overwrites the task's `changed` flag, and the rollback counts commits by that flag. The file contains the hashed
secrets of the device: keep it out of any repository. Paths that stopped earlier (`keep`, unknown name, invalid
answer, missing `YES`) write no file.

### 6. The change, inside `Apply the change with automatic rollback`

Every task of the block that fails goes to the rescue section below.

1. `Delete confirmed existing interface configurations`. For each interface confirmed with `YES`:
   `delete interfaces <name>`, committed as `commit confirmed` with a 10-minute timer and the comment
   `CHANGE#<number> Pre-clean delete <name>`. One commit per interface.
2. `Apply WAN interface template configuration`. The template `wan_interface.j2` is rendered for the selected
   interfaces only (description, unit and address, MPLS family, class-of-service, then for each protocol of
   `deactivate_protocols` a `set protocols … interface` line followed by its `deactivate` line). The `set` lines are
   loaded and committed as `commit confirmed` with the comment
   `CHANGE#<number> WAN Interface <names> Configuration`. When the rendered lines are already in the configuration
   nothing is committed and the task reports `changed: false`.
3. `Post-check interface configuration and protocol participation`. For each target: `show configuration interfaces
   <name>` followed by every command of `junos_wan_interface_post_check_commands`. The `| match` filter of the
   original commands was removed because the module drops it; the filtering happens in the next task.
4. `Fail if active protocol state remains on a target interface`. For every interface and every check command the
   output must not mention the interface name. One mention fails the play after all combinations were checked.
5. `Confirm the committed change before the revert timer expires`. Only when the run made at least one commit: a
   plain `commit` stops the timer. The entry in the commit history carries no `CHANGE#` comment.

### 7. Rescue: automatic rollback

`Commits made by this run` is the number of `changed` delete items plus one when the apply task changed.

1. `Roll back the commits of this run`. With at least one commit the role issues `rollback <N>` for exactly that
   number, committed with the comment `CHANGE#<number> Rollback after failed run`. The device is then back at its
   configuration from before the run. A failing rollback is swallowed here (`failed_when: false`) so the next task
   can report it.
2. `Stop with the failure and the rollback outcome`. The play stops with the failed task, its message, the number
   of commits and one of three endings:
   - `The device is back at its configuration from before this run.` (rollback done)
   - `Junos reverts the commit(s) itself in 10 minutes; otherwise run playbooks/juniper/wan_interfaces_rollback.yml.`
     Then `After a delete run the timer may only undo the apply; the rollback playbook reaches the state before the
     run.` (rollback failed; the timer of the last unconfirmed commit is still running)
   - `Nothing was committed, nothing to roll back.` (the failure came before any commit)

An unreachable host does not enter the rescue section. The timer of the last unconfirmed commit then runs out
after 10 minutes. A fresh run is undone completely; a delete + apply run is only undone back to the state after
the delete, because the apply commit confirmed the delete commit. See the failure modes.

### 8. Summary

`Summarise the run` always runs, also after a rollback, and prints the interfaces, the backup path, the number of
commits and either `Change applied and confirmed.` or `Run failed; see the messages above.`

## Outcomes

| Path | Commits made | Device afterwards | How to undo |
| --- | --- | --- | --- |
| Unknown interface name or missing IPv4 address (stopped before any device task), pre-check failure, `keep`, invalid answer, missing `YES`, backup failure | 0 | Unchanged | Nothing to undo. |
| Device defines none of the typed names | 0 | Skipped, unchanged | Nothing to undo. |
| Fresh interface, post-check passes | apply, then the confirming commit | New configuration active, timer off | Manual rollback playbook; count the entries. |
| `delete` + `YES`, post-check passes | one per deleted interface, apply, confirming commit | Old interface configuration removed, new one active | Manual rollback playbook; count the entries. |
| Junos rejects the `set` lines | 0, or the deletes so far (rolled back) | Configuration from before the run | Done by the rescue section. |
| Post-check fails or a post-check command errors | Rolled back by `rollback <N>` | Configuration from before the run | Done by the rescue section; if that failed too, the timer or the manual rollback playbook. |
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

Which ID to use:

- Count the entries in the printed history from the top down to and including the first entry of the run you want
  to undo. That count is the ID.
- The entries of a run carry `CHANGE#<number>` in their comment: `Pre-clean delete <interface>`, `WAN Interface
  <interfaces> Configuration`, `Rollback after failed run`, `Rollback <ID> requested by operator`. The confirming
  commit of a successful run is a plain entry without `CHANGE#` directly below the apply entry.
- A fresh run therefore normally needs `2` and a `delete` + apply run `3` (one more per deleted interface). This
  mapping is checked against the real history after the first run on the device.
- `rollback <ID>` restores the whole configuration from ID commits ago: a change someone else committed in between
  is undone as well.
- An ID beyond the device's commit history makes `Roll back the device` fail; the play stops and nothing changes.

## Failure modes

| What happens | Why | What the device does | What to do |
| --- | --- | --- | --- |
| `Not defined on any device of juniper_wan` | Typed name is in the metadata of no device. | Nothing; the play stops before any device task. | Add the interface to the `metadata.yml` of its device, with its IPv4 address, or correct the name. |
| Device skipped (`left untouched`) | The device's metadata defines none of the typed names. | Nothing on this device. | Add the interface to that device's `metadata.yml` to configure it there next time. |
| `Answer '' … is neither 'keep' nor 'delete'` | Stdin was not a terminal, so the prompt was skipped, or the answer was mistyped. | Nothing. | Run from a terminal. |
| `Deletion of … not confirmed with 'YES'` | Second confirmation was not exactly `YES`. | Nothing. | Nothing to repair; re-run. |
| Apply task fails (`Junos rejects the lines`) | The platform does not accept a line, for example `family mpls` or a `protocols` statement on an access switch. | Nothing committed for the apply; earlier deletes are rolled back by the rescue section. | Fix the inventory entry or the template; re-run. |
| Post-check fails | The interface is mentioned in the output of a check command: a protocol is still active on it. | Rolled back by the rescue section. | Check the template's `deactivate_protocols` for that protocol. |
| A post-check command errors | The platform does not know the command (RPC error). | Rolled back by the rescue section. | Override `junos_wan_interface_post_check_commands` for that inventory. |
| Rollback fails | The device refused `rollback <N>`. | The last unconfirmed commit reverts when its timer runs out (10 minutes); a delete made before it stays. | Run the manual rollback playbook to reach the state before the run. |
| Play dies after a commit | Controller killed, SSH lost or host unreachable: the rescue section never runs. | The last unconfirmed commit reverts when its timer runs out (10 minutes); earlier deletes stay. | Check `show system commit`; after a delete run use the manual rollback playbook; re-run the playbook to apply again. |
| A commit succeeds but its task result is lost | The connection dropped while the commit was running. | Nothing by itself. | `Commits made` counts one commit too few, so `rollback <N>` would stop one configuration short of the state before the run: check `show system commit` and use the manual rollback playbook with the right ID. |
| Timer runs out between the apply and the confirming commit | The post-check took longer than the timer (10 minutes). | Junos reverts the apply; the confirming commit then has nothing left to confirm. | Not reachable in practice; re-run to apply again. |
| Another change is committed during the run | Another administrator's commit confirms the pending confirmed commits. | Change stays. | Review `show system commit`; use the manual rollback playbook with care (it undoes everything in between). |

## Post-check commands

Role default (`roles/junos_wan_interface/defaults/main.yml`, where a device's metadata.yml can override it): `show ospf neighbor`, `show ldp neighbor`,
`show mpls interface`, `show rsvp session`. The metadata of 10.0.0.203 overrides the list with the first, second and
fourth command because the EX2300 at 10.0.0.203 rejects `show mpls interface`. A command the device rejects is an
RPC error and takes the rollback path, so override the list in the device's metadata.yml when a platform differs. The check
compares each output against the interface name, as a whole word.
