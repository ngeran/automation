# Junos code upgrade: decision tree

`playbooks/juniper/code_upgrade.yml` with the role `junos_code_upgrade` upgrades one Junos
device at a time (`serial: 1`, `max_fail_percentage: 0`):

1. It checks everything that can be checked **before the first change**.
2. It saves the rollback material (rescue configuration, full baseline) and validates the package.
3. It installs, then reboots in a **separate step** and waits for the device to come back.
4. It compares the state after the reboot with the state before it and writes a report.

Every run ends with one unambiguous line (`SUCCESS:`, `FAILED:`, `DONE:`, `DRY RUN PASSED:`,
`INSTALLED:` or `REBOOT SCHEDULED at`) and a failed run exits with code 2.

The original AWX project is kept untouched in `AWX-import/` for reference.

## 1. Where things live

| Path | Purpose |
| --- | --- |
| `playbooks/juniper/code_upgrade.yml` | The play: prompts, `serial`, the role call |
| `playbooks/juniper/code_upgrade_survey.json` | AWX survey that asks for the same variables |
| `roles/junos_code_upgrade/tasks/` | One file per phase (see section 6) |
| `roles/junos_code_upgrade/defaults/main.yml` | Every operator input and every threshold |
| `roles/junos_code_upgrade/filter_plugins/junos_upgrade.py` | Version order, platform map, storage, session counts |
| `roles/junos_code_upgrade/filter_plugins/junos_state.py` | Parsing of the captured state and the pre/post diff |
| `requirements.yml` | `juniper.device` (pinned, vendored in `collections/`) and `ansible.netcommon` |

## 2. How to run

### 2.1 Dry run from the command line (the default, nothing is changed)

```bash
nix develop -c ansible-playbook -i inventories/srx/hosts.yml playbooks/juniper/code_upgrade.yml
```

Answer `yes` to the dry-run question (the default). The play connects, runs every
pre-verification check, captures the baseline and runs `request system software validate` on the
device, then stops with `DRY RUN PASSED:`. A dry run never asks for approval and never writes to
the device: no rescue configuration is saved, no commit is made.

### 2.2 Real upgrade from the command line

Answer `no` to the dry-run question. After the pre-verification the play prints the plan and asks
you to type `UPGRADE`. Anything else stops the run before anything is changed.

A value passed with `-e` skips its prompt:

```bash
nix develop -c ansible-playbook -i inventories/srx/hosts.yml playbooks/juniper/code_upgrade.yml \
  -e change_number=CHG12345 \
  -e image_filename=junos-install-srxsme-mips-64-26.2R1-S2.3.tgz \
  -e expected_md5=bbeabd01932f42b1b580c08ee46079dd \
  -e expected_sha256=04f9a12746e1d2d18d18a22848403f6888b809b7cf44331d8b83f28ee00c6e6e
```

Credentials:

- Press Enter at the username prompt to use your SSH key, `ANSIBLE_NET_USERNAME` /
  `ANSIBLE_NET_PASSWORD`, or `--ask-pass`. The same modules read all of them.
- `junos_ssh_private_key_file` selects a key file (pass it with `-e`; it is not prompted).

### 2.3 Inventory for the SRX fleet

The development inventory only holds the EX2300 (`10.0.0.203`). Create a dedicated inventory for
the SRX devices:

```yaml
---
all:
  children:
    juniper_wan:
      hosts:
        mlrengbsmsrx01:
          ansible_host: 10.0.0.200
          ansible_port: 830
        mlrengbsmsrx02:
          ansible_host: 10.0.0.201
          ansible_port: 830
```

No `ansible_connection` or `ansible_network_os` is needed: the play runs with `connection: local`
and opens its own NETCONF session for every task. Hosts of the existing inventory (which set
`ansible_connection: netconf`) work too, because the play overrides it.

### 2.4 From AWX

`vars_prompt` cannot ask anything in AWX, so every value comes from the survey, from the job
template or from the credential:

1. Job template: playbook `code_upgrade.yml`. Attach a credential that provides the device login.
   AWX injects credentials as environment variables (`ANSIBLE_NET_*`), which `juniper.device` reads
   when the play passes no user and no password.
2. Survey: import `playbooks/juniper/code_upgrade_survey.json`. It asks for every prompted
   variable with the same names.
3. Job template extra variables: `{"junos_username": "", "junos_password": ""}`. With both
   defined the play never reaches a prompt, even when the credential questions are left empty.
4. Approval: answer `yes` to `confirm_upgrade` in the survey. Without it a non-interactive run
   stops at "Stop when the upgrade was not approved" before anything is changed. A workflow with
   an approval node in front of the job is the safer variant.
5. Job timeout: set it above install time plus `junos_code_upgrade_max_wait_minutes`. With
   `junos_code_upgrade_max_wait_minutes: 0` the job timeout is the only ceiling.
6. Artifacts are written under `$AWX_PRIVATE_DATA_DIR/artifacts/junos_code_upgrade/<host>/<change>/`
   inside the execution environment. They disappear with the job unless you collect them or point
   `junos_code_upgrade_artifacts_dir` at a path that is mounted into the execution environment.

## 3. Inputs

| Variable | Prompt | Default | Meaning |
| --- | --- | --- | --- |
| `change_number` | Change number | none (mandatory) | Must match `junos_code_upgrade_change_number_regex` (`CHG12345`, `INC-4711`). Names the artifact directory. |
| `image_filename` | Image file name | none | File name only, no directory: the image is expected in `/var/tmp` on the device. |
| `expected_md5` | Expected MD5 checksum | none | 32 hexadecimal characters; the image is rejected when the device computes another value. |
| `expected_sha256` | Expected SHA256 checksum | empty | Optional second checksum (`file checksum sha-256`). |
| `target_version` | Target version | empty | Empty: derived from the file name (`junos-install-srxsme-mips-64-26.2R1-S2.3.tgz` gives `26.2R1-S2.3`). |
| `dry_run` | Dry run | `yes` | `yes`: checks only, stops after the package validation. |
| `confirm_upgrade` | Approve in advance | `no` | `yes` skips the typed `UPGRADE` confirmation (needed in AWX). |
| `reboot` | Reboot after the install | `yes` | `no`: stop after the install (`INSTALLED:`), the reboot is left to the operator. |
| `reboot_delay` | Minutes to wait before the reboot | `0` | |
| `reboot_at` | Scheduled reboot time | empty | `HH:MM` in device time: `request system reboot at`. Needs `reboot: yes`. |
| `no_validate` | Skip the package validation | `no` | `yes`: neither the pre-check nor the install validates the package. |
| `no_copy` | The image is already on the device | `yes` | `no`: copy it from the controller when it is missing (see `image_local_path`). |
| `skip_space_check` | Word that skips the free-space check | empty | Must be exactly `junos_code_upgrade_skip_word` (`SKIPSPACE`); a wrong word does not skip anything. |
| `save_rescue` | Save a rescue configuration | `yes` | Only when the device has none. |

Inputs without a prompt (set them with `-e`, in the inventory or in group variables):

| Variable | Default | Meaning |
| --- | --- | --- |
| `image_local_path` | `junos_code_upgrade_image_local_dir/<image_filename>` | Controller file used by `no_copy: no`. |
| `unlink` | `no` | The device deletes the image from `/var/tmp` after a successful install (`unlink` in the install request). |
| `force_host` | `no` | Send `force-host` with the install; Junos ignores a host model mismatch inside the package (lab only). |
| `auto_cleanup` | `no` | Run `request system storage cleanup` when the device is short of space. It deletes temporary files, also in `/var/tmp`. |
| `allow_downgrade` | `no` | Without it a target version below the running version stops the run. |
| `post_check_strict` | `yes` | A difference after the reboot fails the run; `no` records it as a warning. |
| `junos_ssh_private_key_file` | empty | SSH key file for the NETCONF sessions. |

`--check` (Ansible check mode) is treated as a dry run.

## 4. Thresholds (`roles/junos_code_upgrade/defaults/main.yml`)

| Variable | Default | Meaning |
| --- | --- | --- |
| `junos_code_upgrade_install_timeout` | `3600` | Seconds the install may take. The SRX branch also updates its boot loader, so do not cut this short. |
| `junos_code_upgrade_validate_timeout` | `1800` | Seconds `request system software validate` may take. |
| `junos_code_upgrade_max_wait_minutes` | `120` | Ceiling of the reboot wait. `0`: no ceiling, the job timeout is the limit. |
| `junos_code_upgrade_poll_interval` | `30` | Seconds between two recovery polls. |
| `junos_code_upgrade_down_timeout` | `300` | Seconds to wait for the device to go down after the reboot request. |
| `junos_code_upgrade_settle_time` | `180` | Seconds to wait after the login works, before the verification starts. |
| `junos_code_upgrade_converge_minutes` / `_converge_delay` | `10` / `30` | How long the protocol sessions may take to return, and the poll interval. |
| `junos_code_upgrade_route_tolerance_pct` | `5` | Allowed change of the route count after the reboot. |
| `junos_code_upgrade_space_factor` / `_space_margin_mb` | `1.0` / `100` | Required free MB on a mount = image size x factor + margin. |
| `junos_code_upgrade_space_mounts` | `/` and `/var/tmp`: image; `/var` 100 MB; `/config`, `/var/log`: 20 MB | Which mount needs what. `/var/tmp` only needs the image when the play copies it. |
| `junos_code_upgrade_jump_policy` / `_jump_max_releases` | `warn` / `1` | A target more than one release ahead gives a warning (`strict` fails the run, `off` disables the check). |
| `junos_code_upgrade_alarm_severities` | `['Critical']` | Alarm severities that block the upgrade. |
| `junos_code_upgrade_snapshot` | `false` | Also run `junos_code_upgrade_snapshot_command` (`request system snapshot media internal`) before the install. |

Tune the space values from a real `show system storage` of the target platform before the first
fleet run: the defaults are sized for branch devices with a few GB of flash.

## 5. Decision tree

```mermaid
flowchart TD
    START([One device at a time, serial 1]) --> IN
    subgraph IN[Phase 0: inputs]
        IN1[Validate the operator inputs] --> IN2[Show the input summary]
    end
    IN --> PRE
    subgraph PRE[Phase 1: pre-verification, read only]
        PRE1[Read the facts over NETCONF] --> PRE2{Reachable?}
        PRE2 -- no --> X1[Stop when the device is unreachable]
        PRE2 -- yes --> PRE3[Read the health of the device]
        PRE3 --> PRE4[Health gates: Routing Engine, alarms, core dumps, FPC, uncommitted configuration]
    end
    PRE --> VER
    subgraph VER[Phase 2: version]
        VER1[Compare the running version with the target version] --> VER2{Relation}
        VER2 -- equal --> O1[DONE: already compliant]
        VER2 -- downgrade --> X2[FAIL unless allow_downgrade]
        VER2 -- upgrade --> IMG
    end
    IMG[Check that the image matches the platform] --> IMG2[Look for the image on the device]
    IMG2 --> IMG3{Image present?}
    IMG3 -- no and no_copy yes --> X3[FAIL: upload instructions]
    IMG3 -- no and no_copy no --> IMG4[Copy the image to the device]
    IMG3 -- yes --> IMG5[Check the MD5 checksum of the image on the device]
    IMG4 --> IMG5
    IMG5 --> IMG6{Checksum matches?}
    IMG6 -- no --> X4[FAIL: image rejected]
    IMG6 -- yes --> SPC
    subgraph SPC[Phase 6: free space]
        SPC1[Judge the free space against the requirement] --> SPC2{Enough space?}
        SPC2 -- no and auto_cleanup no --> X5[FAIL with the cleanup preview]
        SPC2 -- no and auto_cleanup yes --> SPC3[Clean the storage when that was requested]
        SPC3 --> SPC1
    end
    SPC --> APP
    subgraph APP[Approval and rollback safety]
        APP1[Stop when the pre-verification failed] --> APP2{Any FAIL?}
        APP2 -- yes --> X6[FAILED: nothing was changed]
        APP2 -- no --> APP3{Dry run?}
        APP3 -- no --> APP4[Show the upgrade plan] --> APP5{Approved?}
        APP5 -- no --> X7[Stop when the upgrade was not approved]
        APP5 -- yes --> APP6[Save a rescue configuration when the device has none]
        APP3 -- yes --> APP6
        APP6 --> APP7[Write the change number into the commit history]
        APP7 --> APP8[Capture the pre-upgrade baseline]
        APP8 --> APP9[Validate the package on the device]
        APP9 --> APP10{Validation passed?}
        APP10 -- no --> X8[Stop when the package validation failed]
        APP10 -- yes --> APP11{Dry run?}
        APP11 -- yes --> O2[DRY RUN PASSED]
    end
    APP --> SW
    subgraph SW[Phase 8: install]
        SW1[Install the image] --> SW2{Installed?}
        SW2 -- no --> X9[FAILED with the manual rollback commands]
        SW2 -- yes --> SW3{Reboot?}
        SW3 -- no --> O3[INSTALLED: reboot pending]
        SW3 -- scheduled --> O4[REBOOT SCHEDULED]
        SW3 -- now --> SW4[Reboot the device]
    end
    SW --> REC
    subgraph REC[Phase 9: wait for recovery]
        REC1[Wait for the device to go down] --> REC2[Poll the NETCONF port]
        REC2 --> REC3[Wait for the new version over NETCONF]
        REC3 --> REC4{Target version?}
        REC4 -- no --> X10[Stop when the device runs another version]
        REC4 -- yes --> REC5[Let the control plane settle]
    end
    REC --> POST
    subgraph POST[Phase 10: post-verification]
        POST1[Poll the protocol sessions until they match the baseline] --> POST2[Capture the post-upgrade state]
        POST2 --> POST3[Compare the post-upgrade state with the baseline]
        POST3 --> POST4{Post checks pass?}
        POST4 -- no --> X11[Stop when the post-verification failed]
        POST4 -- yes --> O5[SUCCESS]
    end
    O1 --> RPT[Report: report.json, report.txt, final line]
    O2 --> RPT
    O3 --> RPT
    O4 --> RPT
    O5 --> RPT
    X1 --> RPT
    X2 --> RPT
    X3 --> RPT
    X4 --> RPT
    X5 --> RPT
    X6 --> RPT
    X7 --> RPT
    X8 --> RPT
    X9 --> RPT
    X10 --> RPT
    X11 --> RPT
```

## 6. Step by step

`tasks/main.yml` runs the phases in this order. Every phase is skipped when an earlier one asked
to stop; a failed task goes to the rescue (section 6.10) and every run ends with the report
(section 6.11).

### 6.1 Phase 0: inputs (`tasks/inputs.yml`)

| Task | What it does |
| --- | --- |
| `Import the operator input validation` | Loads `inputs.yml` before anything else. |
| `0. Validate the operator inputs` | Asserts the change number, a safe image file name, the MD5 and SHA256 format, the target version format, the yes/no answers, `reboot_delay` (digits) and `reboot_at` (`HH:MM`). |
| `0b. Normalise the options` | Turns the answers into booleans. `--check` also selects the dry run. Finds the operator name and whether a terminal is attached. |
| `0c. Resolve the image paths and the artifact directory` | `/var/tmp/<image>`, the target version from the file name when it was left blank, `<artifacts_dir>/<host>/<change_number>`. |
| `0d. Create the artifact directories` | `pre/` and `post/`. |
| `0e. Open the run record` | Start time and the empty check list. |
| `0f. Show the input summary` | Prints every input; the password is shown as `******`. |

### 6.2 Phase 1: connectivity and health (`tasks/precheck.yml`, read only)

| Task | What it does | Result |
| --- | --- | --- |
| `Import the connectivity and health phase` | Loads `precheck.yml`. | |
| `1. Collect facts from the device` | Block around the facts call. | |
| `1a. Read the facts over NETCONF` | `juniper.device.facts`: model, hostname, version, serial number, Routing Engines. | |
| `1a2. Record why the device could not be reached` | Rescue of the block: keeps the error text. | |
| `1b. Record the connectivity result` | Check "Device reachable over NETCONF". | PASS |
| `1c. Stop when the device is unreachable` | Ends the run. | FAILED |
| `1d. Read the device identity and Routing Engine state` | Model, hostname, running version, number of Routing Engines. | |
| `1e. Read the health of the device` | One call for uptime, chassis and system alarms, core dumps, FPC, Routing Engine, commit history, task replication, storage. | |
| `1f. Index the health output by command` | | |
| `1g. Record the Routing Engine status` | Both Routing Engines must be OK on a dual-RE system. | PASS / FAIL |
| `1h. Record the active alarms` | No alarm of a blocking severity (`junos_code_upgrade_alarm_severities`). | PASS / FAIL |
| `1i. Record the core dumps` | Number of core files; compared again after the reboot. | WARN |
| `1j. Record the FPC status` | No FPC Offline, Failed or Down. | PASS / FAIL / SKIP |
| `1k. Read the uncommitted configuration changes` | Block around the comparison. | |
| `1k1. Compare the candidate configuration with the active one` | `get-configuration database=candidate compare=rollback rollback=0`. | |
| `1k2. Record that the candidate comparison was not possible` | Rescue of the block. | |
| `1l. Record the uncommitted configuration changes` | The candidate configuration must equal the active one. | PASS / FAIL / WARN |
| `1m. Record the pending commit confirmed` | The newest commit must not be an unconfirmed `commit confirmed`. | PASS / WARN |
| `1n. Record the uptime and the redundancy state` | Boot time (proves the reboot later) and the redundancy state. | INFO |

### 6.3 Phase 2: version (`tasks/version_validate.yml`)

| Task | What it does | Result |
| --- | --- | --- |
| `Import the version validation phase` | Loads `version_validate.yml`. | |
| `2. Order the running and the target version` | Block around the comparison. | |
| `2a. Compare the running version with the target version` | Equal, upgrade or downgrade, and the number of releases between them. | |
| `2a2. Stop when a version cannot be read` | Rescue of the block; asks for `target_version`. | FAILED |
| `2b. Record the version decision` | "Version decision" and "Release jump". Equal ends the run as already compliant. | PASS / FAIL / WARN |

### 6.4 Phase 3: image (`tasks/image_prep.yml`)

| Task | What it does | Result |
| --- | --- | --- |
| `Import the image check phase` | Loads `image_prep.yml`. | |
| `3a. Check that the image matches the platform` | Image family token against the model (SRX image on an SRX), exact model map, domestic or limited image. | PASS / FAIL / WARN |
| `3b. Look for the image on the device` | `file list /var/tmp/<image> detail`. | |
| `3c. Stop when the connection to the device was lost` | | FAILED |
| `3d. Read the size of the image on the device` | Size in bytes, or "missing". | |
| `3e. Copy the image to the device` | Block, only when the image is missing and `no_copy: no`. | |
| `3e1. Look for the image on the controller` | `stat` on `image_local_path`. | |
| `3e2. Stop when the controller image is missing` | | FAILED |
| `3e3. Stop when the controller image fails its checksum` | Only when `expected_sha256` is given. | FAILED |
| `3e4. Copy the image to the device` | `juniper.device.file_copy` over SCP. | |
| `3e5. Look for the image on the device again` | | |
| `3e6. Stop when the connection to the device was lost` | | FAILED |
| `3e7. Read the size of the copied image` | | |
| `3f. Check the MD5 checksum of the image on the device` | `file checksum md5`. | |
| `3g. Stop when the connection to the device was lost` | | FAILED |
| `3h. Check the SHA256 checksum of the image on the device` | Only when `expected_sha256` is given. | |
| `3i. Record the image checks` | "Image on the device", "Image MD5 checksum", "Image SHA256 checksum". A missing image with `no_copy: yes` explains how to upload it. | PASS / FAIL / SKIP |

### 6.5 Phase 6: free space (`tasks/space_check.yml`)

| Task | What it does | Result |
| --- | --- | --- |
| `Import the free space phase` | Loads `space_check.yml`. | |
| `6a. Read the mount table of the device` | Parses `show system storage`. Skipped when `skip_space_check` carries the skip word. | |
| `6b. Stop when the mount table could not be read` | | FAILED |
| `6c. Judge the free space against the requirement` | Per mount: image size x factor + margin, or a fixed number of MB. | |
| `6d. Make room when the device is short of space` | Block. In a dry run it only shows the preview. | |
| `6d1. Show what a storage cleanup would remove` | `request system storage cleanup dry-run`. | |
| `6d2. Keep the cleanup preview with the artifacts` | `pre/storage_cleanup_dry_run.txt`. | |
| `6d3. Clean the storage when that was requested` | Real cleanup, only with `auto_cleanup: yes`. | |
| `6d4. Stop when the connection to the device was lost` | | FAILED |
| `6d5. Look for the image again after the cleanup` | The cleanup removes temporary files from `/var/tmp`. | |
| `6d6. Stop when the cleanup removed the image` | | FAILED |
| `6d7. Read the mount table again after the cleanup` | | |
| `6d8. Judge the free space again after the cleanup` | | |
| `6e. Record the free space` | "Free space" per mount and "Storage cleanup". | PASS / FAIL / WARN / INFO |

### 6.6 Approval and rollback safety (`tasks/rollback_safety.yml`)

| Task | What it does | Result |
| --- | --- | --- |
| `Import the approval and rollback safety phase` | Loads `rollback_safety.yml`. | |
| `Stop when the pre-verification failed` | Ends the run when any check so far is FAIL. Nothing was changed. | FAILED |
| `Show the upgrade plan` | Device, versions, image, mode, count of checks. Not shown in a dry run. | |
| `Ask for the operator's approval` | `pause`: type `UPGRADE`. Only on a terminal, never in a dry run or with `confirm_upgrade: yes`. | |
| `Stop when the upgrade was not approved` | | FAILED |
| `Look for a rescue configuration` | `show system configuration rescue`. | |
| `Stop when the connection to the device was lost` | | FAILED |
| `Save a rescue configuration when the device has none` | `request system configuration rescue save`. | |
| `Back up the running system to the alternate partition` | Only with `junos_code_upgrade_snapshot: true`. | |
| `Write the change number into the commit history` | Block around the annotation. | |
| `Record the change with an empty commit` | `juniper.device.config` commits nothing with the comment `CHANGE#<change number> Junos upgrade <old> -> <new> by <operator>`. | |
| `Record why the change number could not be annotated` | Rescue of the block; the upgrade continues. | |
| `Record the rollback safety` | "Rescue configuration", "System snapshot", "Change number annotation". | PASS / SKIP / INFO / WARN |
| `Capture the pre-upgrade baseline` | `collect_state.yml` with the label `Pre-check` (section 6.9). | |
| `Validate the package on the device` | `request system software validate /var/tmp/<image>`. | |
| `Record the package validation` | PASS needs `Validation succeeded` in the output; `error` or `operation-failed` fails; a stale package lock is named. | PASS / FAIL / WARN / SKIP |
| `Stop when the package validation failed` | | FAILED |
| `Stop after the dry run` | Ends a dry run. | DRY_RUN_PASSED |

### 6.7 Phase 8: install and reboot (`tasks/software.yml`)

| Task | What it does | Result |
| --- | --- | --- |
| `Import the install phase` | Loads `software.yml`. | |
| `8. Mark the point of no return` | From here on the rescue prints the rollback commands. | |
| `8b. Install the image` | `juniper.device.software`: `remote_package`, `no_copy`, `cleanfs: false`, `reboot: false`, `validate` unless `no_validate`, `force_host`, `unlink`. The output is not logged. | |
| `8c. Record the install result` | "Software install". | PASS |
| `8d. Stop after the install when the reboot is left to the operator` | `reboot: no`. | INSTALLED_REBOOT_PENDING |
| `8e. Prepare the reboot request` | Reboot message with the change number; `at` and both Routing Engines when they apply. | |
| `8f. Schedule the reboot for the requested time` | `request system reboot at <HH:MM>`. | |
| `8g. Record the scheduled reboot` | | REBOOT_SCHEDULED |
| `8h. Wait for the requested reboot delay` | | |
| `8i. Reboot the device` | `request system reboot` as its own request, after `reboot_delay` minutes. | |
| `8j. Record the reboot request` | "Reboot". A reboot that is refused is caught by `9d`. | INFO |

### 6.8 Phase 9: wait for recovery (`tasks/wait_recover.yml`)

| Task | What it does | Result |
| --- | --- | --- |
| `Import the reboot recovery phase` | Loads `wait_recover.yml`. | |
| `9a. Note when the reboot wait started` | Start time and number of polls (`max_wait_minutes` / `poll_interval`). | |
| `9b. Wait for the device to go down` | Waits for port 830 to close, so the old state is not mistaken for the new one. | |
| `9c. Probe the device when it never went down` | Asks for the version when the port never closed. | |
| `9d. Stop when the device did not reboot` | The device still runs the old version: the reboot was refused. | FAILED |
| `9e1. Poll the NETCONF port until the device answers (up to {{ junos_code_upgrade_wait_minutes_text }})` | One line per poll. | |
| `9e2. Stop when the device did not come back in time` | Ceiling reached; names the console and the rollback commands. | FAILED |
| `9f. Wait for the new version over NETCONF` | `show version` until it reports the target. | |
| `9g. Stop when the device runs another version` | | FAILED |
| `9h. Record the reboot recovery` | "Reboot recovery" with the waiting time. | PASS |
| `9i. Read the uptime after the reboot` | `show system uptime`. | |
| `9j. Record the reboot confirmation` | The boot time must have changed. | PASS / WARN |
| `9k. Let the control plane settle` | `junos_code_upgrade_settle_time` seconds. | |
| `9l. Read the facts after the reboot` | For the report. | |

### 6.9 Capturing the state (`tasks/collect_state.yml`, used before and after)

The file is included twice: with the label `Pre-check` into `pre/` and with the label `Post-check`
into `post/`.

| Task | What it does |
| --- | --- |
| `Read the state of the device ({{ junos_code_upgrade_state_label }})` | 32 `show` commands: versions, alarms, routes, BGP, OSPF, ISIS, LDP, RSVP, MPLS, BFD, LLDP, LACP, NTP, Routing Engine, and `show configuration \| display set`. |
| `Stop when the connection to the device was lost ({{ junos_code_upgrade_state_label }})` | |
| `Normalise the collected state ({{ junos_code_upgrade_state_label }})` | Parses the output into counts and lists. |
| `Run the baseline commands ({{ junos_code_upgrade_state_label }})` | 10 raw commands kept verbatim: hardware, FPC, storage, uptime, commit history, task replication, snapshot media, Virtual Chassis, optics. |
| `Stop when the connection to the device was lost (baseline, {{ junos_code_upgrade_state_label }})` | |
| `Write the raw output to the artifacts ({{ junos_code_upgrade_state_label }})` | `commands.txt` |
| `Write the parsed state to the artifacts ({{ junos_code_upgrade_state_label }})` | `state.json` |
| `Write the configuration to the artifacts ({{ junos_code_upgrade_state_label }})` | `config.set`: full configuration backup on the controller. |

### 6.10 Phase 10: post-verification (`tasks/postcheck_diff.yml`)

| Task | What it does | Result |
| --- | --- | --- |
| `Import the post-verification phase` | Loads `postcheck_diff.yml`. | |
| `Wait for the protocol sessions to return` | Block around the convergence poll. | |
| `10. Poll the protocol sessions until they match the baseline` | BGP, OSPF, ISIS, LDP, RSVP and BFD session counts against the baseline, up to `converge_minutes`. | |
| `10b. Record the protocol sessions` | "Protocol sessions". | PASS / FAIL |
| `Capture the post-upgrade state` | `collect_state.yml` with the label `Post-check`. | |
| `10d. Compare the post-upgrade state with the baseline` | One row per check; timestamps, uptime and counters are ignored, routes may move by `route_tolerance_pct`. | |
| `10e. Write the state diff to the artifacts` | `post/state_diff.txt`. | |
| `10f. Record the post-verification checks` | "Running version" plus one row per difference (`old -> new`). | PASS / FAIL / WARN |
| `10g. Read the version of the backup Routing Engine` | Dual Routing Engine systems only. | |
| `10h. Record the backup Routing Engine version` | Warns when the backup runs another version. | WARN |
| `10i. Record the alternate partition state` | From the snapshot media output. | INFO |
| `Stop when the post-verification failed` | | FAILED |
| `10k. Close the upgrade as successful` | | SUCCESS |

A difference fails the run with `post_check_strict: yes` and is only a warning with
`post_check_strict: no`. New alarms always fail.

### 6.11 Rescue and report (`tasks/failure.yml`, `tasks/report.yml`)

| Task | What it does |
| --- | --- |
| `Import the failure handling` | The rescue of the phase block. |
| `Record the failed step` | Adds the failed task and its message to the checks. |
| `Show the manual recovery after a failed install` | Printed only when the install had started (section 8). |
| `Show that the device was left unchanged` | Printed for every failure before the install. |
| `Import the report` | The `always` section: runs after every outcome. |
| `List the files kept in the artifact directory` | |
| `Build the report` | `junos_code_upgrade_report`: change number, operator, versions, timing, checks, file list. |
| `Write the JSON report` | `report.json` |
| `Write the text report` | `report.txt` |
| `Print the result` | The final line (section 7). |
| `Fail the play when the outcome is FAILED` | Exit code 2. |

`Run the upgrade phases` is the block in `tasks/main.yml` that holds the eight phase imports.

## 7. Outcomes

| Final line | Exit code | Outcome | Meaning |
| --- | --- | --- | --- |
| `DONE: <host> already runs <version>` | 0 | ALREADY_COMPLIANT | Nothing to do; safe to run again. |
| `DRY RUN PASSED: ...` | 0 | DRY_RUN_PASSED | Every check passed up to the package validation. Nothing was changed. |
| `INSTALLED: <host> ... until it reboots` | 0 | INSTALLED_REBOOT_PENDING | `reboot: no`. Reboot the device in the maintenance window; a new run then waits for it. |
| `REBOOT SCHEDULED at <HH:MM> ...` | 0 | REBOOT_SCHEDULED | `reboot_at`. The verification of that run happens on the next run, which ends as already compliant. |
| `SUCCESS: <host> upgraded <old> -> <new> in <time>` | 0 | SUCCESS | |
| `FAILED: <host> during change <change number>: ...` | 2 | FAILED | Read the recovery steps above the line and `report.txt`. |

The run is idempotent: a second run after a successful upgrade ends as already compliant without
touching the device.

## 8. Artifacts

`<junos_code_upgrade_artifacts_dir>/<host>/<change_number>/` (default
`./artifacts/junos_code_upgrade`, ignored by git):

| File | Content |
| --- | --- |
| `report.json` | Everything: change number, operator name (never the password), start, end, duration, old and new version, every check with PASS/FAIL/WARN/SKIP/INFO, reboot waiting time, file list. |
| `report.txt` | The same, readable. |
| `pre/commands.txt` | Raw output of the 32 state commands and the 10 baseline commands before the upgrade. |
| `pre/state.json` | The parsed state before the upgrade. |
| `pre/config.set` | Full configuration backup before the upgrade. |
| `pre/storage_cleanup_dry_run.txt` | Only when the device was short of space. |
| `post/commands.txt`, `post/state.json`, `post/config.set` | The same after the reboot. |
| `post/state_diff.txt` | The pre/post comparison table. |

## 9. Manual recovery

The rescue prints these commands when the install had started and the run failed.

The device answers on SSH or the console but runs the wrong or a broken software:

```
request system software rollback
request system reboot
```

`rollback` discards the pending package set, so the device boots the previous software again.

The device does not answer at all: use the console or the out-of-band manager. From the console,
the same two commands bring the previous software back.

The configuration has to be restored:

```
configure
rollback rescue
commit and-quit
```

Then check `show version`, `show system alarms` and the protocol sessions, and compare with
`pre/commands.txt` of the run.

## 10. Failure modes

| Where it stops | Cause | What to do |
| --- | --- | --- |
| `0. Validate the operator inputs` | Change number, checksum or answer in the wrong format. | Correct the value; nothing was contacted. |
| `1c. Stop when the device is unreachable` | NETCONF closed, login refused, wrong host. | Check port 830 and the credential. |
| `1g.` to `1m.` health gates | Routing Engine not OK, critical alarm, FPC down, uncommitted configuration. | Fix the device state first. The run never changes a device that fails a gate. |
| `2b. Record the version decision` | Downgrade, or a version that cannot be read. | Pass `target_version` in the form `26.2R1-S2.3`; a downgrade needs `allow_downgrade: yes`. |
| `3a. Check that the image matches the platform` | Image for another platform. | Use the image for the model (`junos_code_upgrade_platform_models`). |
| `3i. Record the image checks` | Image missing, or another checksum than expected. | Upload the right image to `/var/tmp`, or `no_copy: no` to copy it. |
| `6e. Record the free space` | Not enough free space. | Look at `pre/storage_cleanup_dry_run.txt`; free space by hand, or `auto_cleanup: yes`, or the skip word with a change note. |
| `Stop when the pre-verification failed` | Any FAIL above. | Nothing was changed. |
| `Stop when the upgrade was not approved` | Nobody typed `UPGRADE`; no `confirm_upgrade: yes`. | Nothing was changed. |
| `Record the package validation` and `Stop when the package validation failed` | The device rejects the package, or another package installation is running. | Read the device message; wait for the other installation; re-run. |
| `8b. Install the image` | Install error or timeout. | Device still on the old software: `request system software rollback`. Otherwise see section 9. |
| `9d. Stop when the device did not reboot` | The device never went down and still runs the old version: the reboot was refused. | Check the console for a pending `commit confirmed` or another admin; reboot by hand. |
| `9e2. Stop when the device did not come back in time` | `max_wait_minutes` passed without port 830. | Console or out-of-band; section 9. |
| `9g. Stop when the device runs another version` | The device came back with another version than the target. | `show system storage`, `show version`; section 9. |
| `Stop when the post-verification failed` | Sessions, routes, interfaces or alarms differ from the baseline. | Read `post/state_diff.txt`. Roll back when the device is broken. |
| `Lost connection to <host> while ...` | The session dropped between two tasks. | Re-run; the run is idempotent. |

Keep the device powered during the install: the SRX branch also updates its boot loader.

## 11. Not verified on real hardware yet

- The playbook was exercised against a stubbed device, not against an SRX. Run the dry run on
  one device first and read `pre/` before the first real upgrade.
- The `no_copy: no` path (`juniper.device.file_copy`), `auto_cleanup`, `unlink`, `force_host` and
  dual Routing Engine systems were never run against a real device.
- The free-space defaults (factor 1.0, margin 100 MB) are estimates for branch devices.
- The AWX job was not launched from here; section 2.4 describes the intended setup.
- The change number annotation is an empty commit. Check on one device that `show system commit`
  shows the comment; the reboot message carries the change number in any case.
