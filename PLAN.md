# PLAN — Junos WAN interface playbook + junos-mcp

Draft for review. Nothing in `~/github/ngeran/automation` or `~/.omni-nix` has been changed yet.
Approve it (or edit this file, then approve) to start the build. The builder ticks a box only when its check passes.

Amended and re-approved after the read-only probes of 10.0.0.203 (EX2300-C-12P, Junos 25.2R2-S1.5) and
10.0.0.59:31041 (cRPD, Junos 26.2R1-S2.3): step A4 is replaced by an overridable post-check list, step A6
(EX2300-fitting inventory entry) is new, the old A6 is now A7, and C2 targets the EX2300 entry.

Amendment 2 (Part D, awaiting your approval — nothing of it is built yet): you asked for rollback "in case we come
across the problem" and for a detailed decision tree. You chose automatic rollback plus a manual rollback
playbook, confirmed commits with a 10-minute Junos revert timer, a configuration backup before the first commit,
and a Markdown + Mermaid decision tree for this playbook only. Parts A and B are built and ticked, the review (C1)
ran once on them; C1 is re-run on the Part D diff and C2 is done after Part D.

## Goal
Make `playbooks/juniper/wan_interfaces.yml` run to completion on 10.0.0.203 with a new "which interface(s)" prompt,
and make `junos-mcp` start again under the MCP SDK 2.x that nixpkgs now ships.

## Acceptance criteria
- [ ] AC1 The pre-check survives an interface or protocol hierarchy that has no configuration (the reported
      `Display format 'set' is not supported by remote device`) and fetches the configuration once per run.
- [ ] AC2 `keep` ends the play before anything changes on the device; `delete` then `YES` deletes and re-applies;
      anything else stops the play. No more `global flags not at the start of the expression`.
- [ ] AC3 The rendered `wan_interface.j2` starts with `set interfaces <name> description …`, so `junos_config`
      loads it in set format.
- [ ] AC4 The post-check fails only when the target interface appears in the output of the configured check
      commands (role default: OSPF/LDP/MPLS/RSVP state; an inventory can override the list, and the dev EX2300
      drops `show mpls interface`); state on other interfaces passes, and no check command errors on the target.
- [ ] AC5 No interface prompt (rewritten in E7): the play asks for the Junos user, the password and the change
      number only, and a run configures every interface defined for each device; an entry without `wan.ipv4_cidr`
      stops the play before any device task.
- [ ] AC6 `junos-mcp` starts under mcp 2.3.0 and lists its 6 tools (`list_routers`, `get_facts`,
      `get_bgp_summary`, `get_interfaces_terse`, `get_config`, `run_op`).
- [ ] AC7 `ansible-playbook --syntax-check` passes for both playbooks and `ansible-lint --offline` reports no new
      finding in `roles/`, `playbooks/`, `inventories/` (baseline: 14).
- [ ] AC8 The `reviewer` subagent has reviewed both diffs and its findings are handled.
- [ ] AC9 The dev inventory fits 10.0.0.203: a post-check list valid on the EX2300 and one interface entry that
      Junos accepts on that switch (values from you).
- [ ] AC10 When a task fails after this run has committed something (apply load, post-check, assert, confirm), the
      play restores the configuration from before the run (`rollback N`, N = commits made by this run) and ends
      `failed=1` with a message naming the failed task and the rollback outcome. A failure before any commit
      changes nothing.
- [ ] AC11 The delete and apply commits are `commit confirmed` (10 minutes, role default, overridable); they are
      confirmed by a plain commit only after the post-check passes. A run that dies or loses the device after a
      commit is reverted by Junos itself.
- [ ] AC12 Before the first commit the play saves the active configuration to
      `backup/<host>_config.<timestamp>` and prints the path in the summary.
- [ ] AC13 `playbooks/juniper/wan_interfaces_rollback.yml` shows the commit history, asks for a rollback ID
      (Enter or 0 aborts), restores it with a `CHANGE#` comment and shows the result. Nothing is changed unless a
      valid ID is typed.
- [ ] AC14 `docs/wan_interfaces_decision_tree.md` covers every task and branch of both roles (Mermaid flowchart,
      outcome table, manual rollback procedure, failure modes); a script checks that every task name appears.

## Files to touch
- `roles/junos_wan_interface/tasks/main.yml` — steps A1, A3, A4, A5 (bugs 1–3, interface selection and validation),
  C1 guard, D0 (optional), D2 (backup task), D3 (block/rescue/always around delete, apply, post-check, confirm)
- `roles/junos_wan_interface/templates/wan_interface.j2` — steps A2, A5 (leading blank line; loop limited to the selection)
- `roles/junos_wan_interface/defaults/main.yml` — the post-check command list, moved here from `vars/main.yml`
  by the C3 review (a role variable outranks inventory variables, so the inventory override never reached the role);
- `roles/junos_wan_interface/vars/main.yml` — steps A4 (list lived here until C3), D1 (confirm
  minutes, commits-made variable)
- `inventories/development/group_vars/juniper_wan.yml` — steps A4 and A6 (EX2300 override of the list; EX2300 entry)
- `playbooks/juniper/wan_interfaces.yml` — step A5 (fourth `vars_prompt`)
- `playbooks/juniper/wan_interfaces_rollback.yml` — step D4 (new manual rollback playbook)
- `roles/junos_wan_rollback/tasks/main.yml` — step D4 (new role)
- `docs/wan_interfaces_decision_tree.md` — step D5 (new)
- `~/.omni-nix/modules/apps/junos-mcp/server.py` — step B1 (import, class, two comments)
- `~/.omni-nix/modules/apps/junos-mcp/default.nix` — step B1 (two comments)
- Preview of the automation changes for A1–A5: `/tmp/opencode/plan_diff.patch` (65 changed lines). It was produced on a
  scratch copy of the repo that already passed every check listed below. It does not include the amended A4,
  A6, the C1 guard or Part D.

## Conventions
- Juniper modules stay `junipernetworks.junos.*` (pattern of both roles; the collection redirects to
  `juniper.device`), everything else `ansible.builtin.*`. Device tasks keep their per-task
  `ansible_user`/`ansible_password` and `comment: "CHANGE#{{ change_number }} …"`.
- Task names stay imperative one-liners. A comment explains the module quirk that forces an approach, nothing else.
- No renames: role facts keep their current names (`target_interfaces`, `existing_iface_configs`, …). The
  `var-naming[no-role-prefix]` lint findings pre-exist and stay. The one new role variable,
  `junos_wan_interface_post_check_commands` (role default, overridable by an inventory), is role-prefixed on
  purpose so it adds no finding.
- Part D follows the same rule: new variables and registered names are role-prefixed
  (`junos_wan_interface_confirm_minutes`, `junos_wan_interface_commits_made`, `junos_wan_interface_*_result`,
  `junos_wan_rollback_*`). New role `junos_wan_rollback` gets its own `roles/junos_wan_rollback/` directory with
  only `tasks/main.yml` (no README, no defaults) and a README is not added to the existing role either.
- Multi-line Jinja lives in folded scalars (`>-`) with `{%- … -%}` blocks. A regex word boundary is written `\\b`
  and a newline `'\n'` inside Jinja string literals. Lines stay under 160 chars (ansible-lint default; the repo has
  no lint config).
- Edits are exact-match replacements, one step at a time. `~/github/ngeran/automation` is not a git repo, so the
  originals are copied to `/tmp/opencode/orig/` first and the reviewer gets `diff -ru` output.
- `~/.omni-nix` is a git repo with staged `flake.lock`/`flake.nix` changes of yours: they stay as they are. Only
  the two module files are staged (flakes evaluate from the index). No commit; `omni-apply` is yours to run.

## Steps
Project check, run after every step in part A (commands from `~/github/ngeran/automation`):

```
ansible-playbook --syntax-check -i inventories/development/hosts.yml playbooks/juniper/wan_interfaces.yml
ansible-playbook --syntax-check -i inventories/development/hosts.yml playbooks/juniper/interface_descriptions.yml
```

### Part A — `~/github/ngeran/automation`

- [x] A0. Back up the originals once (a rerun must not overwrite the backup):
  ```
  [ ! -e /tmp/opencode/orig ] && mkdir -p /tmp/opencode/orig && cp -a --parents playbooks roles inventories /tmp/opencode/orig/
  diff -r /tmp/opencode/orig/roles roles && diff -r /tmp/opencode/orig/playbooks playbooks && diff -r /tmp/opencode/orig/inventories inventories && echo BACKUP-OK
  ```

- [x] A1. Bug 2 — invalid regex. `^(?i)keep$` puts a global flag mid-pattern, which Python 3.14 rejects as soon as the
      interface already has config. In the `meta: end_play` condition of `tasks/main.yml`:
      `selectattr('user_input', 'match', '^(?i)keep$')` becomes `selectattr('user_input', 'match', '(?i)^keep$')`.
  Check: project check, then
  ```
  grep -c "'(?i)^keep\$'" roles/junos_wan_interface/tasks/main.yml    # prints 1
  ```

- [x] A2. Bug 4 — leading blank line in `templates/wan_interface.j2`. `junos_config` guesses the format from the first
      characters of the rendered text; a leading newline means "text" and Junos rejects `set` lines as curly-brace
      config. Delete the empty line between `] | join('|') %}` and `set interfaces {{ iface.name }} description …`.
  Check (verified: the current file prints a leading blank line, the fixed file starts with `set`):
  ```
  ansible localhost -c local -m ansible.builtin.template -a "src=roles/junos_wan_interface/templates/wan_interface.j2 dest=/tmp/opencode/render_check.txt" -e @inventories/development/group_vars/juniper_wan.yml -e @roles/junos_wan_interface/vars/main.yml -e '{"target_interfaces":["xe-0/0/8"]}' && head -c 32 /tmp/opencode/render_check.txt; echo
  ```
  Expected first line: `set interfaces xe-0/0/8 description`.

- [x] A3. Bug 1 — the reported failure. `junos_command` drops everything after `|`, so the pre-check asked for one
      empty subtree after another in `set` format, which the module reports as "not supported". Replace the loop of
      five `show configuration … | display set` commands by one call and filter locally:
  ```yaml
  - name: Pre-check existing interface and protocol configurations
    # junos_command drops everything after "|" and fails with a misleading
    # "Display format 'set' is not supported" on an empty subtree, so fetch the
    # full configuration once and filter it per interface in the next task.
    junipernetworks.junos.junos_command:
      rpcs:
        - get-configuration
      display: set
    register: pre_check_results
  ```
  The parse task then loops over `target_interfaces` instead of `pre_check_results.results`, reads
  `pre_check_results.stdout_lines[0]`, and selects lines with
  `'^(set|deactivate) interfaces ' ~ (iface | regex_escape) ~ '\\b'` and
  `'^(set|deactivate) protocols (ospf|ldp|mpls|rsvp) .*\\b' ~ (iface | regex_escape) ~ '\\b'`.
      It writes the same keys as before (`has_iface_cfg`, `iface_cfg`, `has_proto_cfg`, `proto_cfg`), so the prompt,
      delete and apply tasks do not change. `deactivate` lines count as existing config, as the old `| match` did.
      Exact text: hunk 2 and 3 of `/tmp/opencode/plan_diff.patch`.
  Check: project check, then the controller harness (real tasks file, only the device tasks stubbed):
  ```
  python3 /tmp/opencode/stub_role_tasks.py "$PWD" /tmp/opencode/stubbed_tasks.yml
  python3 /tmp/opencode/pty_flow2.py keep /tmp/opencode/role_flow_test.yml -i localhost, -e HAS_CFG=true; echo "exit=$?"
  python3 /tmp/opencode/pty_flow2.py delno /tmp/opencode/role_flow_test.yml -i localhost, -e HAS_CFG=true; echo "exit=$?"
  ```
  Expected: `keep` exits 0 and its prompt lists `set interfaces xe-0/0/8 …` and
  `deactivate protocols ospf area 0.0.0.0 interface xe-0/0/8` but never `xe-0/0/80`; `delno` exits non-zero with
  `not confirmed with 'YES'`; neither prints `STUB` nor `fatal`.

- [x] A4. Bug 3 — post-check never filtered, and its commands are platform-dependent (amended after the probes).
      `| match {{ item }}` was stripped as well, so the assert looked at the complete `show ospf neighbor` output
      and would fail on any neighbour anywhere. The probes also showed that the EX2300 rejects
      `show mpls interface` and the cRPD rejects `show rsvp session` (each an RPC error that fails the task), and
      that `| display set` fails on the first post-check command as well: Junos 25.2/26.2 never answer
      `<command format="set">` with `<configuration-set>`. So the list of operational commands becomes a role
      default that an inventory can override, the first command becomes a plain text show, and one generic assert
      covers every interface/command pair.
      `roles/junos_wan_interface/vars/main.yml` gains:
  ```yaml
  junos_wan_interface_post_check_commands:
    - show ospf neighbor
    - show ldp neighbor
    - show mpls interface
    - show rsvp session
  ```
      `inventories/development/group_vars/juniper_wan.yml` overrides it for the EX2300 (same list without
      `show mpls interface`). In `tasks/main.yml` the post-check `commands:` become
  ```yaml
      commands: "{{ ['show configuration interfaces ' ~ item] + junos_wan_interface_post_check_commands }}"
  ```
      and the four fixed asserts are replaced by:
  ```yaml
      - name: Fail if active protocol state remains on a target interface
        ansible.builtin.assert:
          that:
            - result.stdout[check_index] is not search("\\b" ~ (result.item | regex_escape) ~ "\\b")
          fail_msg: "Post-check failed for {{ result.item }}: output of '{{ junos_wan_interface_post_check_commands[check_index - 1] }}' mentions the interface."
          success_msg: "Post-check passed for {{ result.item }}: {{ junos_wan_interface_post_check_commands[check_index - 1] }}"
        loop: "{{ post_check_results.results | product(range(1, junos_wan_interface_post_check_commands | length + 1) | list) | list }}"
        loop_control:
          label: "{{ item.0.item }} check {{ item.1 }}"
        vars:
          result: "{{ item.0 }}"
          check_index: "{{ item.1 }}"
  ```
      The first command only shows the resulting interface configuration; nothing asserts on it.
      Check: project check, then the dev override is visible to the dev inventory without touching the device
      (`/tmp/opencode/vars_probe.yml`: `hosts: juniper_wan`, `connection: local`, one `debug` task):
  ```
  ansible-playbook -i inventories/development/hosts.yml /tmp/opencode/vars_probe.yml
  ansible-playbook -i localhost, /tmp/opencode/commands_probe.yml
  python3 /tmp/opencode/stub_role_tasks.py "$PWD" /tmp/opencode/stubbed_tasks.yml
  ansible-playbook -i localhost, /tmp/opencode/role_flow_test.yml -e HAS_CFG=false < /dev/null > /tmp/opencode/step_a4_fresh.log 2>&1; echo "exit=$?"
  grep -c "Post-check passed for xe-0/0/8" /tmp/opencode/step_a4_fresh.log
  ansible-playbook -i localhost, /tmp/opencode/role_flow_test.yml -e HAS_CFG=false -e POST_ACTIVE=true < /dev/null > /tmp/opencode/step_a4_active.log 2>&1; echo "exit=$?"
  grep -c "output of 'show ospf neighbor' mentions the interface" /tmp/opencode/step_a4_active.log
  ```
  Expected: the first probe prints the three commands without `show mpls interface`; the second prints
  `COMMANDS-TEMPLATE-OK` (the templated `commands:` argument resolves to the expected list with the role default
  and with the override); the first harness run exits 0 and prints
  four pass messages (one per command; the fixture holds `xe-0/0/80` lines only); the second exits non-zero and
  names `show ospf neighbor` (the fixture holds one `xe-0/0/8.0` OSPF neighbour line).

- [x] A5. Feature — interface prompt, option A (inventory filter).
  `playbooks/juniper/wan_interfaces.yml`, after the `change_number` prompt:
  ```yaml
      - name: wan_interface_selection
        prompt: "Enter interface(s) to configure (e.g. xe-0/0/1, comma-separated; press Enter for all defined in the inventory)"
        private: false
        default: ""
  ```
  `roles/junos_wan_interface/tasks/main.yml`, first task plus one new task:
  ```yaml
  - name: Collect target interface names
    ansible.builtin.set_fact:
      target_interfaces: >-
        {{ juniper_interfaces | map(attribute='name') | list
           if (wan_interface_selection | default('') | trim | length == 0)
           else wan_interface_selection | split(',') | map('trim') | select() | list }}

  - name: Fail if a requested interface is not defined in the inventory
    ansible.builtin.fail:
      msg: >-
        Not defined in juniper_interfaces for this inventory:
        {{ target_interfaces | difference(juniper_interfaces | map(attribute='name') | list) | join(', ') }}
    when: (target_interfaces | difference(juniper_interfaces | map(attribute='name') | list)) | length > 0
  ```
  `templates/wan_interface.j2` line 1 becomes
  `{% for iface in juniper_interfaces if (iface.mode | default('wan')) == 'wan' and iface.name in target_interfaces %}`.
  `vars_prompt` accepts `default` in ansible-core 2.21.5 and a value given with `-e` skips the prompt (both read in
  the installed source). An interface you type must have its entry in
  `inventories/<env>/group_vars/juniper_wan.yml`; the dev entry for the EX2300 is added in A6.
  Check: project check; two scratch files are written in this step (`/tmp/opencode/prompt_test.yml`, a copy of the
  play's `vars_prompt` against localhost, and a pty driver for it); then the full harness:
  ```
  bash /tmp/opencode/run_flow_tests.sh "$PWD"
  python3 /tmp/opencode/pty_prompts.py prompt_enter /tmp/opencode/prompt_test.yml dummy dummy CHG1 ""
  python3 /tmp/opencode/pty_prompts.py prompt_one /tmp/opencode/prompt_test.yml dummy dummy CHG1 "xe-0/0/8"
  ansible-playbook /tmp/opencode/prompt_test.yml -e junos_username=dummy -e junos_password=dummy -e change_number=CHG1 -e wan_interface_selection=ge-0/0/1 < /dev/null
  ```
  Expected: seven scenarios (`fresh`, `post_active`, `unknown`, `subset`, `keep`, `delyes`, `delno`) print `PASS`
  and the last line is `ALL FLOW CHECKS PASSED`. Every prompt-test run prints `PROMPT-BLOCK-MATCHES-PLAYBOOK`
  (Ansible loads `vars_prompt` as a literal list, so `prompt_test.yml` carries a copy and its first task asserts
  the copy equals the playbook's block). Pressing Enter gives `RESOLVED=['xe-0/0/8']` (every inventory interface);
  typing `xe-0/0/8` gives the same list for that one name; the `-e` run shows no prompt line and
  `RESOLVED=['ge-0/0/1']`.

- [x] A6. Dev inventory entry for the EX2300 (approved by you; your values: `ge-0/0/8`, `10.247.0.8/31`, description
      `TEST|EX2300|ge-0/0/8|1G|1G|LAB/0|C2-ACCEPTANCE`, old `xe-0/0/8` entry removed). The `xe-0/0/8` entry describes a 10G WAN port on a
      core router; the switch has no `xe-*` ports and rejects LDP/MPLS/RSVP and most CoS statements.
      `inventories/development/group_vars/juniper_wan.yml` gets one entry whose lines Junos accepts on an
      EX2300-C-12P: a `ge-0/0/x` port, `enable_mpls_family: false`, no `cos`, `deactivate_protocols` limited to
      `[ospf]` (OSPF is already configured on the switch). Port, IPv4 address and description come from you, and you
      decide whether the old `xe-0/0/8` entry stays in the dev inventory (with Enter meaning "all", it would be
      applied too and rejected by Junos).
  Check: project check, then A7. The controller harness is re-run when its markers still match the dev entry;
      otherwise it runs on a scratch copy that still carries the pre-A6 inventory.
      Result: project check OK; harness `ALL FLOW CHECKS PASSED` (30 checks) on a scratch copy with the pre-A6
      inventory; on the real inventory the fresh flow renders `ge-0/0/8`, `xe-0/0/8` is now rejected as not defined,
      and Enter at the prompt resolves to `['ge-0/0/8']`.

- [x] A7. Lint: no new finding in project files. Line numbers are stripped because they shift.
  ```
  ansible-lint --offline -f pep8 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | grep -E '^(roles|playbooks|inventories)/' | sed -E 's/:[0-9]+:[0-9]+:/:/' | sort > /tmp/opencode/lint_after.txt
  sed 's/\x1b\[[0-9;]*m//g' /tmp/opencode/lint_before.txt | grep -E '^(roles|playbooks|inventories)/' | sed -E 's/:[0-9]+:[0-9]+:/:/' | sort > /tmp/opencode/lint_before_proj.txt
  diff /tmp/opencode/lint_before_proj.txt /tmp/opencode/lint_after.txt && echo "NO NEW LINT VIOLATIONS"
  ```
  Expected: identical lists (14 findings: 2 `fqcn[keyword]`, 5 `fqcn[canonical]`, 7 `var-naming[no-role-prefix]`).
      Result: 14 findings before and after, identical lists (`NO NEW LINT VIOLATIONS`).

### Part B — `~/.omni-nix/modules/apps/junos-mcp`

- [x] B1. Port to the MCP SDK 2.x API. The nixpkgs update moved the server's Python environment from mcp 1.x to
      2.3.0, which removed `mcp.server.fastmcp`. Four exact replacements in `server.py`:
  ```
  line 2:    … over MCP (FastMCP + PyEZ).            →  … over MCP (MCP SDK MCPServer + PyEZ).
  lines 25-28: comment "Official MCP SDK's FastMCP (not the `fastmcp` package): …" keeps its pydantic/fastmcp
             rationale; "FastMCP" becomes "MCPServer", and one sentence is added: "MCP SDK 2.x renamed FastMCP to
             MCPServer (mcp.server.mcpserver); the decorators and run() are unchanged."
  line 29:   from mcp.server.fastmcp import FastMCP  →  from mcp.server.mcpserver import MCPServer
  line 110:  mcp = FastMCP("junos")                   →  mcp = MCPServer("junos")
  ```
  Two comment fixes in `default.nix`: line 1 `(FastMCP + PyEZ)` becomes `(MCP SDK MCPServer + PyEZ)`, line 49
  `(includes FastMCP)` becomes `(includes MCPServer)`.
  Check: `/tmp/opencode/mcp_smoke_file.py` (written in this step; same client as the smoke test that already passed
  on a scratch copy, taking the server file as argument):
  ```
  /nix/store/vfanim259wyfsph7p50i6ghv19d3nwpx-python3-3.14.10-env/bin/python /tmp/opencode/mcp_smoke_file.py /home/nikos/.omni-nix/modules/apps/junos-mcp/server.py
  git -C /home/nikos/.omni-nix diff --stat -- modules/apps/junos-mcp
  ```
  Expected: `serverInfo: name='junos'`, the 6 tool names, `isError: False` and the router list; diff stat shows only
  the two module files.
      Result: `SMOKE-OK` (name `junos`, 6 tools, 10 routers from `list_routers`); diff stat 2 files, 8 insertions,
      7 deletions; your staged `flake.lock`/`flake.nix` untouched.

- [x] B2. Stage and evaluate. Tier: evaluation only, no switch.
  ```
  git -C /home/nikos/.omni-nix add modules/apps/junos-mcp/server.py modules/apps/junos-mcp/default.nix
  git -C /home/nikos/.omni-nix status --short
  cd /home/nikos/.omni-nix && nix build --override-input velocity "git+file:///home/nikos/.config/quickshell?dirty=1" .#nixosConfigurations.nixos-btw.config.system.build.toplevel
  ```
  Expected: status shows the two files staged next to your staged `flake.lock`/`flake.nix`; the build exits 0.
      Result: status shows both module files staged next to `flake.lock`/`flake.nix`; the build exited 0 (store path
      `/nix/store/cjv7hlv0z0mw03jvh3k33pihvjy6fqa0-nixos-system-nixos-btw-26.11.20261203.dd3cfca`). The command
      was run with `--no-link --print-out-paths` so your existing `result` symlink stayed untouched.

- [x] B3. You apply; the builder verifies the installed binary.
      Result: `mcp_smoke_file.py --installed` → `SMOKE-OK` (server `junos`, 6 tools, router list). `nixos-rebuild dry-activate` is the optional
      no-switch test; `omni-apply` is run by you. Afterwards:
  ```
  /nix/store/vfanim259wyfsph7p50i6ghv19d3nwpx-python3-3.14.10-env/bin/python /tmp/opencode/mcp_smoke_file.py --installed
  ```
  Expected: same output as B1, from the `junos-mcp` on `PATH`. OpenCode and Claude Code need a restart to pick up
  the repaired server.

### Part D — rollback and decision tree (amendment 2)

What you chose: automatic rollback on failure plus a manual rollback playbook; confirmed commits with a 10-minute
Junos revert timer; a configuration backup file before the first commit; a Markdown + Mermaid decision tree for
this playbook only.

Facts the design relies on (verified in the module source and on the controller):
- `junos_config` cannot load without committing: every load is committed at once. Rollback therefore is a new
  commit that restores an earlier configuration: `rollback: N`, N = the commits this run made (0, 1 or 2).
- `confirm: <minutes>` makes the delete and apply commits `commit confirmed <minutes>`: active at once, reverted by
  Junos when the timer expires unless a plain `commit` follows (`confirm_commit: true`). This covers what the role
  cannot do itself: controller killed, SSH lost, host unreachable (an unreachable host does not enter `rescue`;
  proven on this controller with ansible-core 2.21.5).
- `backup: true` must be its own read-only task: the action plugin overwrites the task's `changed` with "file
  written", and the commit count is derived from `changed`.
- `ansible_failed_task` and `ansible_failed_result` are set while a block is rescuing and stay readable in
  `always`; on the success path they are undefined.

- [x] D0. Two follow-ups from the review (you chose “Approve with D0”):
  1. Close Risk 2: drop the second `when` condition
     (`first_choice_prompts.results | selectattr('item', 'equalto', item) | selectattr('user_input', 'defined') | list | length > 0`)
     from the C1 guard task. With a non-terminal stdin the first prompt is skipped; the guard then stops the play
     with `Answer '' for <interface> … is neither 'keep' nor 'delete'` before anything changes.
  2. Deduplicate typed names: append `| unique` after `select()` in the `target_interfaces` expression.
  Check: project check; `bash /tmp/opencode/make_a6_scratch.sh "$PWD"` then `bash /tmp/opencode/run_flow_tests.sh <scratch>`
  → `ALL FLOW CHECKS PASSED`; `ansible-playbook -i localhost, /tmp/opencode/role_flow_test.yml -e HAS_CFG=true < /dev/null`
  ends with `is neither 'keep' nor 'delete'` and no `STUB` line.
  Result: both edits applied; project check OK; harness 38/38, `ALL FLOW CHECKS PASSED`; the non-interactive run
  from the harness scratch copy stops with `Answer '' for xe-0/0/8 … is neither 'keep' nor 'delete'` (exit 2) and
  no `STUB` line (`/tmp/opencode/step_d0_nontty.log`). Risk 2 is closed.

- [x] D1. `roles/junos_wan_interface/vars/main.yml`, append:
  ```yaml
  junos_wan_interface_confirm_minutes: 10

  # Commits this run has made so far: every changed delete item plus the apply when it changed.
  # Evaluated where it is used, so it is 0 before the block and on every path that skips the two tasks.
  junos_wan_interface_commits_made: >-
    {{ (junos_wan_interface_delete_result.results | default([]) | selectattr('changed') | list | length)
       + (1 if ((junos_wan_interface_apply_result | default({}))['changed'] | default(false)) else 0) }}
  ```
  Bracket access (`['changed']`) on purpose: a missing key then becomes Undefined, where `.changed` on a plain
  dict raises.
  Check: project check; `/tmp/opencode/partd_probe.yml` evaluates the variable and the D4 messages from the plan
  text with five inputs (nothing committed → `0`; apply only → `1`; two deletes and an apply → `3`; one of two
  deletes failed → `1`; apply failed after one delete → `1`).
  Result: applied; project check OK; `/tmp/opencode/d1_probe.yml` evaluates the variable from the real file for six
  inputs (additionally: both results undefined → `0`), all OK. The D4 messages are checked again in D4.

- [x] D2. Harness only (scratch, no repo change): `/tmp/opencode/stub_role_tasks.py` learns `block`/`rescue`/
  `always`, prints the stub marker as `STUB: would load configuration on the device: {{ {task, args, item} | to_json }}`,
  gives every registered device stub `changed_when: true` (loop items included) and
  `failed_when: STUB_FAIL_TASK == '<task name>'`, and adds `backup_path` to the backup stub's result. Pre- and
  post-check keep their fixture stubs. Check: on the unchanged role the harness still reports
  `ALL FLOW CHECKS PASSED` (38 checks).
  Result: rewritten (recursion into the three sections; marker carries task, item and every argument
  as `key=value;` pairs on one line instead of JSON, because the callback escapes inner quotes —
  same information, grep-friendly; optional role name and fixture file arguments for the D5 role).
  On the unchanged role: 38 PASS, `ALL FLOW CHECKS PASSED` (/tmp/opencode/step_d2_harness.log).

- [x] D3. `roles/junos_wan_interface/tasks/main.yml`: new task after `Fail if the second deletion confirmation was
  not YES`, right before the block (so `keep`, an invalid answer, a missing `YES` and an unknown name write no
  file):
  ```yaml
  - name: Save the current configuration before changing anything
    junipernetworks.junos.junos_config:
      backup: true
    register: junos_wan_interface_backup_result
    vars:
      ansible_user: "{{ junos_username }}"
      ansible_password: "{{ junos_password }}"
  ```
  File written by the module: `backup/<inventory_hostname>_config.<YYYY-MM-DD@HH:MM:SS>` (set format); the task
  shows as `changed` in the recap.
  Result: task added as specified. Project check OK; harness 38 PASS
  (/tmp/opencode/step_d3_harness.log); `fresh`: the `backup=True` marker is printed before the apply marker; `keep`:
  no backup marker and no device stub.
  Check: project check; harness `fresh`: the `'backup': true` marker comes before every `'confirm'` marker; `keep`:
  no `'backup'` marker.

- [x] D4. Same file: the delete task, the apply task, the post-check and the assert move into a block, unchanged
  except for the additions marked `new`:
  ```yaml
  - name: Apply the change with automatic rollback
    block:
      - name: <existing delete task>
        # …
        confirm: "{{ junos_wan_interface_confirm_minutes }}"        # new
        register: junos_wan_interface_delete_result                 # new
      - name: <existing apply task>
        # …
        confirm: "{{ junos_wan_interface_confirm_minutes }}"        # new
        register: junos_wan_interface_apply_result                  # new
      # <existing post-check and assert tasks, unchanged>
      - name: Confirm the committed change before the revert timer expires   # new
        junipernetworks.junos.junos_config:
          confirm_commit: true
        when: junos_wan_interface_commits_made | int > 0
        vars:
          ansible_user: "{{ junos_username }}"
          ansible_password: "{{ junos_password }}"
    rescue:
      - name: Roll back the commits of this run
        junipernetworks.junos.junos_config:
          rollback: "{{ junos_wan_interface_commits_made }}"
          comment: "CHANGE#{{ change_number }} Rollback after failed run"
        when: junos_wan_interface_commits_made | int > 0
        register: junos_wan_interface_rollback_result
        failed_when: false
        vars:
          ansible_user: "{{ junos_username }}"
          ansible_password: "{{ junos_password }}"
      - name: Stop with the failure and the rollback outcome
        ansible.builtin.fail:
          msg: >-
            {{ ansible_failed_task['name'] }} failed on {{ inventory_hostname }}:
            {{ ansible_failed_result['msg'] | default('see the task output above') }}.
            Commits made by this run: {{ junos_wan_interface_commits_made }}.
            {{ 'The device is back at its configuration from before this run.'
               if ((junos_wan_interface_rollback_result | default({}))['changed'] | default(false))
               else ('Junos reverts the commit(s) itself in ' ~ junos_wan_interface_confirm_minutes
                     ~ ' minutes; otherwise run playbooks/juniper/wan_interfaces_rollback.yml.'
                     if (junos_wan_interface_commits_made | int > 0)
                     else 'Nothing was committed, nothing to roll back.') }}
    always:
      - name: Summarise the run
        ansible.builtin.debug:
          msg: >-
            Interfaces: {{ target_interfaces | join(', ') }}.
            Backup: {{ (junos_wan_interface_backup_result | default({}))['backup_path'] | default('none') }}.
            Commits made: {{ junos_wan_interface_commits_made }}.
            {{ 'Change applied and confirmed.' if (ansible_failed_task is not defined)
               else 'Run failed; see the messages above.' }}
  ```
  Behaviour: `rescue` runs for every failed task after the block started (delete load, apply load, post-check RPC
  error, assert, confirm commit). With no commit made it only stops the play. With commits it restores
  `rollback N`; if that fails the message says that Junos reverts the confirmed commits at the 10-minute mark and
  names the manual playbook. `failed_when: false` keeps a failed rollback inside the flow instead of using
  `ignore_errors`. An unreachable host never reaches `rescue`; the timer covers it.
  Check: project check; harness scenarios (new in `/tmp/opencode/run_flow_tests.sh`): `rollback2` (delete+YES,
  active protocol state after the apply) → `'rollback': '2'`, no `'confirm_commit'`, `Commits made by this run: 2`,
  "back at its configuration from before this run", recap `failed=1`; `rollback1` (delete+YES, apply stub fails)
  → `'rollback': '1'`, `Commits made by this run: 1`; `rollbackfail` (rollback stub fails) → "Junos reverts the
  commit(s) itself in 10 minutes" and the playbook name; `fresh` and `delyes` → `'confirm': '10'` on the apply
  stub, `'confirm_commit': true` after the post-check passed, summary `Change applied and confirmed.`; `keep`,
  `delno`, `abort` → no `'backup'`, no `'confirm'`.
  Result (built): tasks/main.yml is 219 lines, longest line 159; project check OK. Harness on the scratch copy:
  72 checks, `ALL FLOW CHECKS PASSED` (`/tmp/opencode/step_d4_harness3.log`). `rollback2`: `rollback=2;`, no
  confirm commit, "Commits made by this run: 2. The device is back at its configuration from before this run.",
  recap `failed=1 rescued=1`. `rollback1`: `rollback=1;`, "Commits made by this run: 1", same rollback line.
  `rollbackfail`: the failing rollback stub is `...ignoring` (harness note below), message "Junos reverts the
  commit(s) itself in 10 minutes; otherwise run playbooks/juniper/wan_interfaces_rollback.yml.", recap
  `failed=1 rescued=1 ignored=1`. `fresh` and `delyes`: backup marker before the apply marker, `confirm=10;` on
  the apply, `confirm_commit=True;` after the post-check passed, "Change applied and confirmed." `keep`,
  `delno`, `abort`: no backup marker, no commit. Harness notes: `STUB_FAIL_TASK` must be passed as JSON
  (`-e '{"STUB_FAIL_TASK":"<task name>"}'`; the `key=value` form splits on spaces); a stub whose real task has
  `failed_when: false` gets `ignore_errors: true`, so the failing rollback is swallowed inside `rescue` like the
  real task swallows it (the result keeps `changed: false`, which is what the message tests).

- [x] D5. Manual rollback, new files:
  `playbooks/juniper/wan_interfaces_rollback.yml`: play `Roll back a WAN interface change on Junos`, `hosts:
  juniper_wan`, `gather_facts: false`, `collections: [junipernetworks.junos]`, the same three prompts
  (`junos_username`, `junos_password`, `change_number`), `roles: [junos_wan_rollback]`.
  `roles/junos_wan_rollback/tasks/main.yml`:
  ```yaml
  - name: Show the commit history                      # junos_command: show system commit
  - name: Print the commit history                     # debug: stdout_lines[0]
  - name: Ask for the rollback ID                      # pause: "Enter rollback ID (1-49; 0 or Enter aborts)"
  - name: Exit when no rollback ID was given           # meta: end_play (undefined, empty or "0" answer)
  - name: Fail if the answer is not a rollback ID      # not ^[1-9][0-9]*$ or greater than 49
  - name: Roll back the device                         # junos_config: rollback: <ID>,
      # comment: "CHANGE#{{ change_number }} Rollback <ID> requested by operator"
  - name: Show the commit history again                # junos_command: show system commit
  - name: Print the commit history after the rollback  # debug
  - name: Show the interface configuration after the rollback
      # junos_command: "show configuration interfaces {{ item }}", loop over juniper_interfaces names
  - name: Print the interface configuration after the rollback   # debug
  ```
  Every device task carries the per-task `ansible_user`/`ansible_password`; names above are the final task names.
  Check: syntax-check of the new playbook; rollback-role harness (same stubber): Enter → ends without `'rollback'`;
  `2` → `'rollback': 2` and the `requested by operator` comment; `abc` and `50` → `is not a rollback ID`, no
  `'rollback'`.
  Result (built): both files written exactly as listed (playbook 20 lines; role tasks 77 lines, 10 tasks, longest
  line 118; register names `junos_wan_rollback_history`, `junos_wan_rollback_answer`, `junos_wan_rollback_result`,
  `junos_wan_rollback_history_after`, `junos_wan_rollback_interfaces`). Checks: syntax-check of the new playbook
  OK; `/tmp/opencode/run_rollback_tests.sh "$PWD"` (real role tasks, device tasks stubbed by the same stubber)
  → 26 checks, `ALL ROLLBACK CHECKS PASSED`: a non-terminal stdin and Enter both end the play at `Exit when no
  rollback ID was given` with no `rollback=` marker; `2` → `task=Roll back the device item=none
  comment=CHANGE#CHGTEST Rollback 2 requested by operator; rollback=2;`, history printed before and after,
  interface print, end marker, `failed=0`; `abc` and `50` → `'…' is not a rollback ID between 1 and 49 on
  localhost. Nothing was changed.`, no rollback marker. Main harness still 72 PASS after the generator change
  (stubs now keep the task's own `vars` minus the two connection variables, so module arguments resolve as on
  the device).

- [x] D6. `docs/wan_interfaces_decision_tree.md`: how the play decides, step by step: the four prompts; selection
  and validation; pre-check and parse; no existing configuration; `keep`; `delete` and the `YES` confirmation;
  invalid answers; backup; the two confirmed commits; post-check and assert; confirm commit; summary; every
  rescue path (nothing committed, rolled back, rollback failed); run killed or device unreachable (timer); plus an
  outcome table (path, commits, final device state, how to undo), the manual rollback procedure (read
  `show system commit`, count entries, the `CHANGE#` comments), the failure modes and the post-check override.
  One Mermaid flowchart with one node per task and branch. The rollback-ID mapping is written as "count the
  entries" and fixed with the real `show system commit` output after C2.
  Check: `/tmp/opencode/doc_check.py` passes: every task `name:` of both roles appears in the document and every
  Mermaid node used in an edge is declared (no Mermaid renderer is available here; syntax is checked by eye).
  Result: written (253 lines: inputs, one Mermaid flowchart with 50 nodes, step by step, outcomes, manual rollback,
  failure modes, post-check override). `doc_check.py`: 19 of 19 and 10 of 10 task names found, 50 nodes declared and
  50 used in edges, `DOC-CHECK OK`. Mermaid syntax checked by eye only.

- [x] D7. Project checks: syntax-check of the three playbooks; lint delta against the A7 baseline. Expected: the
  same 14 findings plus 4 of the pre-existing kinds (three `fqcn[canonical]` and one `fqcn[keyword]` for the new
  role and playbook); anything else is fixed.
  Result: the three playbooks pass `--syntax-check`. Lint: 22 findings = the 14 baseline plus 8 of the two
  pre-existing kinds — 7 `fqcn[canonical]` (3 for the backup, confirm and rollback `junos_config` tasks added to
  `roles/junos_wan_interface`, 4 for the new role's three `junos_command` and one `junos_config` task) and 1
  `fqcn[keyword]` for the new playbook. The plan's count of 4 missed those four device tasks; the findings follow the
  repo convention (`junipernetworks.junos.*`, migration out of scope), so they stay. Nothing of another kind
  (/tmp/opencode/lint_after_proj.txt).

### Part E — per-device metadata and multi-device runs (amendment 3, approved Dec 9)

Your request (verbatim intent): "the ip address, the interface i.e ge-0/0/6, the interface description must be in the
metadata.yml and the host.yml must have all the devices … we can configure one or more interfaces on one or more
devices". Your decisions (Dec 9): one `metadata.yml` per device; physical devices only for now, the cRPD is added
once this works; the interface IP always comes from the device's `metadata.yml`; there is no DNS, so every device is
reached through the IP in `ansible_host`.

What this changes for your last run: `ge-0/0/6` still stops the play, because no device defines it. The difference is
that the message then lists what is defined (`ge-0/0/4, ge-0/0/8`) and that you add `ge-0/0/6` yourself — with its
IPv4 address and description — to the switch's `metadata.yml`, without touching the playbook.

New acceptance criteria
- AC15 (E7). A run configures all entries of each device's metadata; there is no typed list and no interface prompt.
- AC16 (E7). A device that defines no interface is skipped with a message; the run continues with the next device
  and ends with `failed=0`.
- AC17 (E7). An entry without `wan.ipv4_cidr` stops the play before any device is contacted; the message names the
  entry and its device.
- AC18. `hosts.yml` lists every device with its IP in `ansible_host` (no name resolution anywhere) and the NETCONF
  port; `host_vars/<device>/metadata.yml` holds that device's interfaces with IPv4 address and description.

Design
- Data: `inventories/development/host_vars/<device>/metadata.yml` holds `juniper_interfaces` (same name and schema
  as today, so the role and the template stay) and the device's `junos_wan_interface_post_check_commands` override.
  Inventory host_vars rank above group_vars and above role defaults, so each device sees only its own list.
  `group_vars/juniper_wan.yml` keeps no interface data. Role expressions read `juniper_interfaces | default([])`.
- IPv4: `wan.ipv4_cidr` is a required field of every metadata entry. The template is unchanged (it always renders the
  address line) and nothing is prompted for it.
- Inventory: `hosts.yml` keeps the existing host `10.0.0.203` (name = IP; it also prefixes the backup files) with
  `ansible_host: 10.0.0.203`, `ansible_network_os: junipernetworks.junos.junos`, `ansible_connection: netconf`,
  `ansible_port: 830`, plus a commented block showing how to add the next physical device. A device without a
  `metadata.yml` is skipped with a message.
- Play: `serial: 1`, so each device is asked and changed on its own. New `pre_tasks` task
  `Stop when a requested interface cannot be configured`: runs before any role task; collects the names defined on
  the devices of `groups['juniper_wan']` through `hostvars`; fails when a typed name is in none of them or when an
  entry to be configured has no `wan.ipv4_cidr`. The message ends with "Nothing was changed." and lists the defined
  names. The rollback playbook gets `serial: 1` as well, because the commit history is per device.
- Role: `target_interfaces` = typed names that this device's metadata defines (Enter = all of them). The task
  `Fail if a requested interface is not defined in the inventory` is replaced by
  `Skip this device when it defines none of the requested interfaces` (debug message) and
  `Leave this device untouched` (`meta: end_host`). Everything else stays per device as built: pre-check, keep or
  delete, backup, confirmed commits, rollback, post-check, summary.
- Document: the decision tree gets the per-device branch and the new task names; the manual rollback section says to
  run it per device (`--limit <device-ip>`).
- The Jinja for the preflight and the selection is proven on the controller with localhost scratch plays before it
  is applied, as in D1 and D4.

Steps (check commands run from the repo root; without the devShell use
`/nix/store/q8lzg8xcxckh19zrb32c75za0bydgpcs-python3.14-ansible-core-2.21.5/bin/ansible-playbook` and set
`ANSIBLE_COLLECTIONS_PATH=./collections:~/.ansible/collections`)
- [x] E1. Inventory: create `inventories/development/host_vars/10.0.0.203/metadata.yml` (the two existing entries
  moved unchanged, plus the 3-command override); `hosts.yml` spelled out per device with the commented next-device
  block; `group_vars/juniper_wan.yml` reduced to a comment that says where the data lives.
  Check: `ansible-inventory -i inventories/development/hosts.yml --host 10.0.0.203` shows `juniper_interfaces` with
  `ge-0/0/4` and `ge-0/0/8` (both with `wan.ipv4_cidr`), the override, `ansible_host` and `ansible_port: 830`.
Result: `host_vars/10.0.0.203/metadata.yml` created (ge-0/0/4 and ge-0/0/8 moved unchanged with their IPv4
  addresses and descriptions, plus the 3-command post-check override); `group_vars/juniper_wan.yml` is a comment
  only; `hosts.yml` explains the per-device block and carries a commented next-device example.
  `ansible-inventory -i inventories/development/hosts.yml --host 10.0.0.203` lists both names with
  `wan.ipv4_cidr`, the 3 commands, `ansible_host` 10.0.0.203 and port 830.
- [x] E2. Play: `serial: 1` and the preflight task in `wan_interfaces.yml`; `serial: 1` in
  `wan_interfaces_rollback.yml`.
  Check: syntax-checks; scratch runs against localhost hosts: `-e wan_interface_selection=ge-0/0/6` fails in the
  preflight with the "defined on no device" message and no role task ran; a metadata entry without `ipv4_cidr` fails
  with the IPv4 message and no role task ran; a valid list passes the preflight.
Result: `serial: 1` in both playbooks; the play's `pre_tasks` stop with "Nothing was changed." Scratch runs
  (extracted `pre_tasks`, three fake local devices): `ge-0/0/9` → "Not defined on any device of juniper_wan:
  ge-0/0/9. Defined: ge-0/0/4, ge-0/0/6.", rc 2; `ge-0/0/6` → "ge-0/0/6 on dev-a has no wan.ipv4_cidr in
  metadata.yml.", rc 2; empty selection with an address-less entry → the IPv4 message, rc 2; `ge-0/0/4` → rc 0.
  No role task ran in the stopping cases.
- [x] E3. Role: selection expression and the two skip tasks; scratch harness repointed to `host_vars` (no repo
  change).
  Check: harness with two fake hosts (one defines `ge-0/0/4`, the other `ge-0/0/6`): typing both names applies each
  on its device; Enter applies each device's full list; a host with no match prints the skip message and the run
  ends with `failed=0`; the 72 + 26 existing checks still pass; the precedence test still passes.
Result: selection is the typed names this device defines; a device defining none prints the skip message and
  ends with `meta: end_host`. Controller harnesses: main 72 checks, rollback 26, multi-device 23 (three fake
  devices, one without metadata: typed pair applied on the right devices, Enter applied each device's own list,
  skipped device untouched, `failed=0`); precedence test still passes with the override from host_vars.
- [x] E4. Document: metadata location in the inputs table, per-device branch, new task names, `--limit` note.
  Check: `python3 /tmp/opencode/doc_check.py "$PWD"` (extended to the play's `pre_tasks` names) → `DOC-CHECK OK`.
  Result: document updated for Part E (metadata.yml per device, serial: 1, the preflight task, the per-device
  selection and skip tasks, outcome and failure rows, `--limit` note, Mermaid branch). `doc_check.py`, extended to
  the play's `pre_tasks`: 20 of 20, 10 of 10 and 1 of 1 task names found, 54 Mermaid nodes declared and used,
  `DOC-CHECK OK`. Mermaid syntax checked by eye only.
- [x] E5. Project checks and review: syntax-checks of the three playbooks; lint delta only of the pre-existing kinds;
  `reviewer` subagent on the Part E diff (C4). Acceptance on the real switch is run by you (C2), after the review.
  Result: syntax-checks pass for the three playbooks; lint 22 findings, identical to the list before Part E (14
  baseline + 8 of the pre-existing kinds); harnesses 72 (main) + 26 (rollback) + 23 (multi-device) checks pass;
  `DOC-CHECK OK`; precedence test passes with the override from host_vars. Reviewer C4: "ship". Fixed: the rollback
  role's interface loop now reads `juniper_interfaces | default([])` (a device without metadata no longer breaks the
  manual rollback playbook); the skip message names the reason when nothing was typed. Proven: with a fake
  `netconf` host on 127.0.0.1:1 the preflight stops with "Not defined on any device of juniper_wan" and no
  connection attempt. Left as is (nit): the typed names are applied in metadata order.
- [x] E6 (requested after E5). You asked for `ge-0/0/11` and `ge-0/0/12` with any IPv4 address and shorter
  metadata; both are now entries in `inventories/development/host_vars/10.0.0.203/metadata.yml` (`10.247.0.11/31`
  and `10.247.0.12/31`, same lab shape as `ge-0/0/8`). Nothing else in the repo changed.
  Short form: `mode`, `description.circuit_id`, `wan.unit` and `wan.ospf_area` are left to the role and template
  defaults. The seven description fields stay, because the template reads them without a default: an entry without
  `speed` fails the render ("object of type 'dict' has no attribute 'speed'"), proven on this controller.
  Check: `ansible-inventory -i inventories/development/hosts.yml --host 10.0.0.203`; syntax-checks of the three
  playbooks; scratch run of the extracted `pre_tasks` and `Collect target interface names` tasks with the real
  metadata file (`/tmp/opencode/gen_short_check.py`, local host, no device contact); lint delta; `doc_check.py`;
  the three harnesses (ansible-core store path on `PATH`, pyyaml store path on `PYTHONPATH`, main harness started
  on a scratch copy).
  Result: the inventory lists four names with their `wan.ipv4_cidr`; three syntax-checks pass; scratch run with
  Enter: rc 0, resolves `['ge-0/0/4', 'ge-0/0/8', 'ge-0/0/11', 'ge-0/0/12']`; with `ge-0/0/11, ge-0/0/12` typed:
  rc 0, resolves `['ge-0/0/11', 'ge-0/0/12']` and renders only their lines (description
  `TEST|EX2300|ge-0/0/11|1G|1G|LAB|LAB`, unit 0, area 0.0.0.0, OSPF deactivated); `ge-0/0/13` typed: rc 2, "Not
  defined on any device of juniper_wan: ge-0/0/13. Defined: ge-0/0/4, ge-0/0/8, ge-0/0/11, ge-0/0/12."; lint 22
  findings, identical to the list before; `DOC-CHECK OK`; harnesses 72 (main) + 26 (rollback) + 23 (multi-device)
  checks pass. Real run (you, Dec 9 20:36, change CHG34567, Enter, `delete` and `YES` for `ge-0/0/4`, `ge-0/0/8`,
  `ge-0/0/11`): recap `ok=12 changed=4 unreachable=0 failed=0 skipped=4 rescued=0`; all four interfaces are
  configured, the post-check passes 12 of 12 and the change is confirmed; `Commits made: 4` (three deletes and the
  apply). Junos accepted the `ge-0/0/12` lines: the expectation written here before the run (a load that contains
  it is rejected, because the backup lists only ports ge-0/0/0 to ge-0/0/11 plus the two uplinks) was wrong, and a
  configuration backup does not show which ports exist. Open after this run: whether a physical `ge-0/0/12` exists
  (`show interfaces ge-0/0/12`, not readable in the builder session); the deprecation notices of
  `junipernetworks.junos` in the run output (each module call is redirected to the vendored `juniper.device`
  2.0.8; the migration is out of scope below); a third backup file under `roles/junos_wan_interface/backup/`,
  untracked and not ignored; `ge-0/0/4` and `ge-0/0/11` lost `family ethernet-switching` with the confirmed
  delete and are now layer-3 ports. `interface_descriptions.yml` has no preflight and renders all four entries.
  Reviewer on this diff: "ship"; its nit (the comment named only the role defaults) is fixed; checks re-run with
  the same results.
- [x] E7 (requested after E6). You wrote that the prompt `Enter interface(s) to configure (e.g. xe-0/0/1,
  comma-separated; press Enter for all defined in the inventory)` is not needed; your choice: "remove it, rest
  unchanged". The prompt is gone from `playbooks/juniper/wan_interfaces.yml`: the play asks for the Junos user, the
  password and the change number only, and a run configures every interface defined for each device.
  `Collect target interface names` takes every name of `juniper_interfaces`; the skip task is renamed `Skip this
  device when it defines no interfaces` (message: "<device> defines no interface in metadata.yml, so this device is
  left untouched."). The preflight task keeps its name and stays for its second check, the IPv4 address: every entry
  about to be configured needs `wan.ipv4_cidr`, and without that check a bad entry would fail at the apply, after
  confirmed deletes were committed and rolled back. The unknown-name check and the typed-name messages are gone.
  `docs/wan_interfaces_decision_tree.md` follows (three prompts, input row removed, flow and failure modes updated);
  AC5, AC15 to AC17 and the "type names to limit the run" risk below are rewritten; the typed-name results of the
  earlier steps stay as written (history). A run can now only be narrowed with `--limit`, by device. `keep` still
  ends the run for that device, so one new entry next to configured ones needs `delete` and `YES` for all configured
  ones (your decision).
  Check: syntax-checks of the three playbooks; `/tmp/opencode/e7_run.sh` (real playbook on a scratch copy, role tasks
  stubbed: exactly three prompts, stale `-e wan_interface_selection=…` ignored, an entry without or with a null
  address stops before any device task); the three harnesses (main one started on a scratch copy; scenarios 3 and 4
  and the multi-device harness rewritten for the new behaviour); scratch run with the real dev metadata
  (`gen_short_check.py`); lint delta; `doc_check.py`.
  Result: three syntax-checks pass; E7 script 27 checks pass (pty run: 3 answers sent, 0 interface prompt lines,
  "dev-c defines no interface in metadata.yml, so this device is left untouched.", `failed=0`; entry without
  address: rc 2, "ge-0/0/9 on dev-d has no wan.ipv4_cidr in metadata.yml. Nothing was changed."; entry with a null
  address: the same stop for its entry, rc 2); harnesses 72 (main) + 26 (rollback) + 10 (multi-device; was 23 with
  the typed variants) checks pass; real dev metadata: an empty and a stale `ge-0/0/11` selection both resolve
  `['ge-0/0/4', 'ge-0/0/8', 'ge-0/0/11', 'ge-0/0/12']` and render 16 configuration lines; lint 22 findings,
  identical to the list before; `DOC-CHECK OK` (51 Mermaid nodes declared, 51 used). Nothing was run on the switch.
  Reviewer on this diff: "ship"; two nits, both fixed after your commit 60f5640, so they are not in it. AC4 says
  "target interface" instead of "selected interface". The address check let a null `wan.ipv4_cidr` (`ipv4_cidr:`
  left empty) through: reproduced with the real playbook (rc 0, apply reached), because `default('')` replaces
  only an undefined value. The filter is now `default('', true)` and the same run stops at the preflight (rc 2,
  "ge-0/0/7 on dev-e has no wan.ipv4_cidr in metadata.yml. Nothing was changed."). Every check above was re-run
  after the fix with the same result. Note: that commit also put three more device backups under
  `roles/junos_wan_interface/backup/` into git.

Out of scope for this part
- The cRPD (10.0.0.59:31041, `eth1…ethX`, NETCONF on the SSH port): it is added later with its own `metadata.yml`,
  its port in `hosts.yml` and its post-check override, once the physical devices work.
- The production inventory (`edge-mx01.example.net` is a placeholder name): it gets real IPs and metadata files
  when a production device is onboarded.

Risks
- `serial: 1` makes the run slower by one connection per device; with one device nothing changes.
- With several devices, a run configures every entry of every device; only `--limit` narrows it, by device (E7).
- The scratch harness reads the interface data from the dev group_vars file today and must follow the move to
  `host_vars` before its checks mean anything again (E3).

### Part F — verify and report by the switch state (amendment 4, approved Dec 10)

Your request (verbatim intent): "can we improve it even better ? what about a rollback in case of an error , what
about pre and post verification and diff after a succesfull or failed run". Your decision (Dec 10): "OK" to the
proposal. Its three questions were not answered, so the defaults apply: a down link is reported and does not fail the
run (the lab switch has nothing plugged in), the backup files and a `.gitignore` stay out of this part (a separate
decision), and the step order is kept.

Why: the role already rolls back, checks and summarizes, but it trusts its own task results. On Dec 10 at 16:35 every
delete item ended with `changed: false` while the `finally` unlock reported "Configuration database is not open", so
the rescue printed "Commits made: 0. Nothing was committed, nothing to roll back." without knowing it. The post-check
prints the applied configuration but never compares it with the template.

New acceptance criteria
- AC19 (F2). The rescue counts this run's commits in the switch's commit history, never in task results. "Nothing was
  committed" is printed only when the history shows no commit since the run started.
- AC20 (F2). The automatic rollback runs only when every commit since the run started carries this run's `CHANGE#`
  tag (the run's own confirming commit excepted). Otherwise nothing is rolled back, and the message lists those
  commits and names `show system commit` and `playbooks/juniper/wan_interfaces_rollback.yml`.
- AC21 (F5). Before the first prompt, a dry run (the template loaded in check mode and discarded, nothing committed)
  shows what the template would change on the switch. A line the switch rejects stops the run before any commit.
- AC22 (F5). A target interface the switch does not have stops the run before any change.
- AC23 (F4). After the apply, the template loaded again in check mode must report no difference; otherwise the run
  fails and the rescue rolls it back.
- AC24 (F3). Every exit from the change block (success, failure, rollback) prints, against the configuration read
  right before the change: the lines added and removed for each target interface, the number of other changed lines
  (count only; the full configuration holds hashed secrets), this run's commits and the link state of each target.
- AC25 (F3). After a rollback the report says whether the configuration equals the state before the run.
- AC26 (F6). Syntax-checks, lint delta, harness and document check pass; one real run on 10.0.0.203 by you.

Design
- One source of truth. The template is the desired state, and the switch is asked three times: before the change
  (desired against current: the dry run), after the change (desired against actual: the check-mode re-apply) and at
  the end (configuration before the run against now: the report).
- Commit history. `junos_command` reads `show system commit`. An entry is identified by its date-time: the sequence
  number is renumbered on every commit, and the history is capped at 50 entries. F1 reads the real text, XML and
  JSON forms and fixes which one the role parses.
- Marker. Right before the change block the role stores the date-time of the newest entry
  (`junos_wan_interface_commit_marker`). The same read stops the run when that entry says `commit confirmed,
  rollback in`: a confirmed commit of another session is pending, and the first commit of this run would make it
  permanent.
- `junos_wan_interface_commits_made` (`vars/main.yml`) no longer counts `changed` task results. It counts the
  history entries newer than the marker whose comment carries `CHANGE#<change number>`; the history reads before
  the confirming commit, in the rescue and in the `always` section each refresh that list.
- Rescue. The depth of the rollback is the number of entries newer than the marker. The rollback runs only when
  every one of them carries this run's tag, or when the only untagged one is the newest and the failed task is the
  confirming commit (it is committed without a comment). A commit of somebody else: no rollback; the history is
  printed with the timer sentence and the manual playbook. History unreadable: no rollback attempt, and the message
  says so. Zero entries: "The switch's commit history shows no commit from this run."
- Report. The configuration is read right before the block (the pre-check read predates the prompts) and again in
  the `always` section. The report is the difference of the two line sets: per target interface the added and
  removed lines (the same two patterns as the parse task), every other changed line counted only. After a rollback
  it states "identical to the configuration before the run" or the number of lines that differ. `show interfaces
  terse` gives the admin and link state of each target.
- Dry run and re-apply. `junos_config` with `src`, `check_mode: true` and `diff: true`: lock, load, validate,
  compare, discard, unlock. `diff: true` makes the default callback print the switch's own comparison, so no
  debug task repeats it.
- Exits before the change block (dry run rejected, port missing, pending commit of another session, prompt guards)
  print no report; their messages state that nothing was changed.

Steps (check commands run from the repo root; without the devShell use
`/nix/store/q8lzg8xcxckh19zrb32c75za0bydgpcs-python3.14-ansible-core-2.21.5/bin/ansible-playbook` and set
`ANSIBLE_COLLECTIONS_PATH=./collections:~/.ansible/collections`)
- [x] F1. Read-only probe on 10.0.0.203, run by you: `/tmp/nix-shell.wkKS6o/opencode/wan_probe.yml`. It reads the
  commit history as text, XML and JSON, `show interfaces terse`, the configuration sessions and the configuration
  twice (around two check-mode loads), and ends with a check-mode load of one rejected line. Nothing is committed.
  Check: `wan_probe.log` shows the entry format with the `CHANGE#` comments, the ports of the switch, an empty
  difference between the two configuration reads and no new entry in the history.
  Result: ran on 10.0.0.203 (`/tmp/nix-shell.wkKS6o/opencode/wan_probe.log`, `ok=23 changed=1 failed=0 ignored=1`;
  `show configuration sessions` was removed after the first run returned `<bad-element>sessions</bad-element>`).
  Commit history choice: `rpcs: [get-commit-information]` with `display: json` (clean parsed dict in `stdout[0]`,
  zero warnings; XML emits an `XMLCDATANode` warning). Each `commit-history` entry carries `sequence-number`, `user`,
  `client`, `date-time`, optional `comment` (`commit confirmed, rollback in 10mins`, kept on historical confirmed
  entries even after confirmation — only entry `0` indicates a pending confirmed commit) and optional `log`
  (`CHANGE#<number> …`); confirming commits have neither `comment` nor `log`, and create entry `0` on top of the
  delete+apply entries. `show interfaces terse` shows `ge-0/0/0`–`ge-0/0/11` (and confirms `ge-0/0/12` does not
  physically exist on the EX2300). Dry run A (role template): `changed=False`; dry run B (changed description):
  `changed=True` with diff printed; config before vs after: 350 lines before, 350 after, 0 lines differ; dry run C
  (rejected `10.0.0.4/331`): `failed=True`, `changed=False`; newest history entry unchanged (`0 2026-08-13 18:14:59 EDT`).
  Bonus finding: in ansible-core 2.21.5 + `ansible.netcommon`, unhandled `ConnectionError` in `junos_command` bypasses
  `failed_when: false`, so rescue/always reads use nested `block`/`rescue` instead of `failed_when: false` or
  `ignore_errors`.
- [x] F2. Truthful rollback: `vars/main.yml` (`junos_wan_interface_commits_made` from the history), marker read and
  pending-commit stop before the backup, history read before the confirming commit, history read and rollback
  condition in the rescue, reworked failure message.
  Check: syntax-check; harness: a delete item that ends `changed: false` while the history shows its commit rolls
  back 1; `rollback2`, `rollback1` and `rollbackfail` keep passing; a foreign commit gets no rollback; an
  unreadable history gets no rollback attempt.
  Result: implemented in `roles/junos_wan_interface/vars/main.yml` and `roles/junos_wan_interface/tasks/main.yml`.
  Added JSON commit-history normalization (`junos_wan_interface_commit_entries`, numeric sequences only), pre-run
  marker + pending-confirmed-commit guard before backup, pre-confirm history refresh, nested `block`/`rescue` history
  read and rollback attempt in `rescue` (catching both `fail_json` and unhandled `ConnectionError`), foreign-commit
  check (strict `^CHANGE#<change_number>(\s|$)` regex plus exception for own untagged confirming commit when that task
  failed), and `always` history refresh + summary. Verified: syntax-checks pass for all three playbooks; lint shows 0
  new finding kinds (total 26 = 22 prior + 4 `fqcn[canonical]` for the 4 new `junos_command` tasks); controller
  harness `/tmp/opencode/run_f2_tests.py` passed 12/12 scenarios (pending-commit abort, historical confirmed proceeds,
  no-op skips confirm, 2 deletes + apply -> rollback 3, apply/delete dropped after switch commit with `changed: false`
  -> rollback 1, apply failed before commit -> no rollback, foreign commit -> no rollback + list, confirm dropped
  after commit -> rollback 2, unreadable rescue history -> no rollback, missing marker -> no rollback, rollback task
  fails -> timer + manual playbook message, `CHG99` vs `CHG99001` prefix collision guard).
- [x] F3. End-of-run report: configuration read before the block, configuration and state reads in the `always`
  section, report tasks, summary.
  Check: syntax-check; harness: a successful run prints the per-interface lines and the count; a rolled-back run
  prints "identical to the configuration before the run".
  Result: implemented in `roles/junos_wan_interface/vars/main.yml` and `roles/junos_wan_interface/tasks/main.yml`.
  Added `Read the configuration right before making changes` (`get-configuration`, `display: set`) right before the
  change block; added nested `block`/`rescue` post-run reads in `always` (`Read the configuration after the run` and
  `Read interface states after the run` via `show interfaces terse`) and `Report configuration changes and interface
  states`. The report prints added/removed lines per target interface, counts non-target changed lines without leaking
  secrets, prints rollback verification ("identical to the configuration before the run" or differing line count),
  lists commits since run start, and reports admin/link state for each target. Verified: syntax-checks pass for all
  three playbooks; 0 new lint finding kinds (total 29 = 26 + 3 `fqcn[canonical]` for the 3 new `junos_command` tasks);
  controller harness `/tmp/opencode/run_f2_tests.py` passed 16/16 (including F3 success report with secret redaction,
  boundary guard for `ge-0/0/4` vs `ge-0/0/40`, rollback identical, rollback drift, and unreadable post-run config).
- [x] F4. Post-verification: check-mode re-apply of the template and the task that fails on a difference.
  Check: syntax-check; harness: a reported difference fails the run and rolls it back; no difference passes.
  Result: added `Verify the applied configuration matches the template` (`junos_config` with `src: wan_interface.j2`,
  `check_mode: true`, `diff: true`) and `Fail if the switch configuration still differs from the template`
  (`ansible.builtin.assert` on `not changed`, which avoids `no-handler` lint warnings) right after the apply inside
  the change block. Verified: syntax-check OK; 0 new lint finding kinds (total 30 = 29 + 1 `fqcn[canonical]`);
  controller harness `/tmp/opencode/run_f2_tests.py` passed 18/18 (F4 diff triggers automatic rollback without
  confirming and verifies identical post-rollback config; clean verify proceeds to post-check and confirm).
- [x] F5. Pre-flight: port check and dry run, both before the first prompt.
  Check: syntax-check; harness: a target missing from `show interfaces terse` and a failed dry run each stop before
  the first prompt; neither reaches the backup task.
  Result: implemented in `roles/junos_wan_interface/vars/main.yml`, `roles/junos_wan_interface/tasks/main.yml`, and
  new template `roles/junos_wan_interface/templates/wan_interface_dry_run.j2`. Added `Read interface list to verify
  target ports exist` (`show interfaces terse`) + `Fail if a target interface does not exist on the switch` (matching
  `^<iface>\s+\S+\s+\S+` so `ge-0/0/4.0`/`ge-0/0/40` cannot satisfy `ge-0/0/4`, empty output fails safe) before
  pre-check/prompts. Added `Dry-run the WAN interface configuration before prompting` (`block`/`rescue` wrapping
  `Dry-run WAN interface template configuration` with `src: wan_interface_dry_run.j2`, `src_format: set`,
  `check_mode: true`, `diff: true`) right after `Parse existing configuration per interface` and before the first
  prompt. `wan_interface_dry_run.j2` emits `delete interfaces <iface>` for targets with existing config followed by
  `{% include 'wan_interface.j2' %}` (verified with ansible-core 2.21.5 `Templar` + `trust_as_template` and
  `ansible.netcommon`'s `_handle_src_option` searchpath): this avoids a false Junos `validate()` failure on EX2300
  factory ports that currently carry `family ethernet-switching`, shows the true net diff, and still validates and
  rejects any invalid template line before prompting or committing. Verified: syntax-checks pass for all three
  playbooks; max line lengths 159/140/129 (< 160); lint delta 0 new finding kinds (32 total = 3 `fqcn[keyword]`, 7
  `var-naming[no-role-prefix]`, 22 `fqcn[canonical]`); controller harness `/tmp/opencode/run_f2_tests.py` passed 23/23
  (including missing port `ge-0/0/12`, prefix boundary, empty terse, dry-run rejected before prompt/backup with
  "Nothing was changed.", and clean dry-run proceeding to prompt/`keep`).
- [ ] F6. Document, lint delta, full harness, `reviewer` subagent on the diff; then your runs on 10.0.0.203: the
  normal run, and one run with a wrong metadata value that must stop at the dry run with nothing committed.
  Check: `python3 /tmp/opencode/doc_check.py "$PWD"`, `/tmp/opencode/run_flow_tests.sh "$PWD"`,
  `/tmp/opencode/run_rollback_tests.sh "$PWD"`, lint delta, recap of the two real runs.
  Controller checks & review complete (awaiting your two real runs on 10.0.0.203): `docs/wan_interfaces_decision_tree.md`
  updated for all Part F tasks and verified `10.0.0.203` rollback-ID mapping; `doc_check.py` → `DOC-CHECK OK` (52/52,
  10/10, 1/1 task names; 87/87 Mermaid nodes); all 3 playbooks pass `--syntax-check`; `ansible-lint --offline`: 32
  findings, 0 new rule kinds (`fqcn[canonical]`, `fqcn[keyword]`, `var-naming[no-role-prefix]` only); `run_flow_tests.sh`
  (A6 scratch) → `ALL FLOW CHECKS PASSED`; `run_rollback_tests.sh` → 26/26 `ALL ROLLBACK CHECKS PASSED`;
  `run_multidev_tests.sh` → 10/10 `ALL MULTIDEV CHECKS PASSED` (also caught and fixed a stray newline in `Summarise the run`);
  `precedence_test.sh` → `PRECEDENCE CHECK PASSED`; `run_f2_tests.py` → 23/23 passed. `reviewer` subagent verdict: "ship"
  (0 blockers); its 1 should-verify (`\b` in `junos_wan_interface_any_target_re`) was proven correct on ansible-core 2.21.5
  (`/tmp/opencode/test_regex_proof.yml`, all assertions passed; changing it to `\\b` would break it).

### Part G — Junos code upgrade playbook (amendment 5, requested Dec 14)

Your request (verbatim intent): "we need to create a decision tree for the juniper code upgrade playbook: we
already have a fully working playbook but is in AWX can we extract it and convert it to a regular playbook?"
and, after the audit, "Proceed I have manually uploaded the image - use your creativity to build the best and
safest juniper code upgrade playbook ever". The requirement list of the audit request (inputs, the four
phases, the cross-cutting rules) is the specification of this part. You stage the image in `/var/tmp`
yourself (`no_copy: yes`).

Why: the upgrade playbook only existed as an AWX job (project 18 on omarchy). It installed the image with the
reboot buried in the install task, waited at most 30 minutes, asked for no approval and kept no record of the
device state. A code upgrade is the riskiest change on a fleet device: everything must be checked before the
first write, the rollback material must be on the controller, and the recovery wait must not mistake the old
state for the new one.

New acceptance criteria
- AC27 (G0). The AWX project is exported read-only into `AWX-import/`; no plaintext password is copied.
- AC28 (G2). Operator inputs are prompted once (CLI) or read from a survey with the same names (AWX); a value
  passed with `-e` skips its prompt. The password is never logged (the module argument spec plus `no_log: true`
  on every task that passes it). SSH key, `ANSIBLE_NET_*` and `--ask-pass` work.
- AC29 (G2). The pre-verification is read-only and stops before any change: NETCONF login and facts, Routing
  Engine, alarms, core dumps, FPC, uncommitted configuration, pending commit confirmed, version order (a
  downgrade is blocked), platform check, image present, MD5 and optional SHA256, free space per mount.
- AC30 (G2). Nothing is installed without an explicit approval: the typed word `UPGRADE` on a terminal, or
  `confirm_upgrade=yes` where no terminal exists (AWX). A dry run (the default) writes nothing to the device.
- AC31 (G2). The install never reboots. The reboot is its own request carrying the change number, after an
  optional delay or at a scheduled time. The recovery wait first sees the device go down, then polls TCP 830,
  then waits for the target version over NETCONF, then lets the control plane settle. The ceiling
  (`junos_code_upgrade_max_wait_minutes`, 120 by default, `0` for none) fails loudly with the console hint.
- AC32 (G2). The post-verification proves the running version (printed `old -> new`), waits for the protocol
  sessions to return to the baseline counts, compares alarms, core dumps, FPC, Routing Engine, interfaces and
  configuration with the baseline, and allows the route count to move by
  `junos_code_upgrade_route_tolerance_pct`. A difference fails the run unless `post_check_strict: no`; new
  alarms always fail.
- AC33 (G2). Every exit writes `report.json` and `report.txt` under `<artifacts_dir>/<host>/<change_number>/`
  together with the pre and post captures, prints one final line (`SUCCESS:`, `FAILED:`, `DONE:`,
  `DRY RUN PASSED:`, `INSTALLED:` or `REBOOT SCHEDULED at`) and exits with code 2 on `FAILED`.
- AC34 (G2). A failed install prints the manual rollback commands (`request system software rollback`, the
  rescue configuration) and never reboots. A failure before the install says that nothing was changed.
- AC35 (G2). A second run after a successful upgrade ends `DONE: ... already runs ...` with exit 0 and no
  change. `serial: 1` and `max_fail_percentage: 0` stop the rollout at the first failing device.
- AC36 (G2). The stubbed-device harness passes every scenario listed under Tests.
- AC37 (G3). ansible-lint (production profile), yamllint (line length 160), `--syntax-check` on both
  inventories and the document check pass.
- AC38 (G4). One dry run and one real upgrade on a fleet SRX320, run by you.

Design
- One role, one file per phase. `tasks/main.yml` imports `inputs.yml`, `precheck.yml`, `version_validate.yml`,
  `image_prep.yml`, `space_check.yml`, `rollback_safety.yml`, `software.yml`, `wait_recover.yml` and
  `postcheck_diff.yml`; `collect_state.yml` is included twice (pre and post); `failure.yml` is the rescue and
  `report.yml` the `always` section. The requested eight roles would need the same facts passed between
  eight defaults files; the phases are the same.
- Two kinds of variables. Operator inputs have plain names (`change_number`, `image_filename`, `dry_run` ...)
  so the CLI prompts and the AWX survey agree; knobs are prefixed (`junos_code_upgrade_max_wait_minutes` ...).
  All of them live in `roles/junos_code_upgrade/defaults/main.yml` because the inventory group `juniper_wan`
  is shared with the WAN playbook.
- Exits. No `meta: end_host`: a clean exit sets `junos_code_upgrade_stop` and `junos_code_upgrade_outcome`,
  every later phase import carries `when: not junos_code_upgrade_stop`, and the report always runs. The
  conditions sit on the imports, not on the block, because a block condition is inherited by its rescue.
- Credentials. `vars/main.yml` resolves `user`, `passwd` and `ssh_private_key_file` to `omit` when they are
  empty, so `juniper.device` falls back to the SSH key, `ANSIBLE_NET_USERNAME` / `ANSIBLE_NET_PASSWORD` or
  `--ask-pass`.
- Refused commands. Read-only device commands run with `failed_when: false` and a guard task on
  `junos_connection_lost`. A refusal is detected in the message text (`unable to execute the command`, an
  anchored `error`), never by searching for `warning`: a successful SRX install prints
  `WARNING: The new boot firmware will take effect ...`.
- Recovery wait. `wait_for state=stopped` (the device goes down) -> `wait_for` with `until` on port 830 (one
  `FAILED - RETRYING` line per poll) -> `juniper.device.command show version` with `until` the target version
  -> boot time read -> settle time -> poll of the protocol sessions.
- Verified against the vendored collection before use: `attrs` of `juniper.device.rpc` must be a one-item list
  (a plain string raises `SyntaxError` in `parse_arg_to_list_of_dicts`); `kwargs` given as a dict is valid;
  `juniper.device.software` compares `version` before the install and forces `cleanfs=false` with `no_copy`;
  PyEZ 2.7.6 turns every kwarg into an RPC child element (`unlink`, `force_host`, `message`, `at`,
  `both_routing_engines`).
- Space. The requested formula (image x 1.5 + 500 MB, 1366 MB for the 577 MB SRX image) does not fit a branch
  device with a few GB of flash, where the manual install succeeded. Defaults: factor 1.0, margin 100 MB, on
  `/` and on `/var/tmp` when the play copies the image. Tune them from a real `show system storage`.

Steps (check commands run from the repo root through `nix develop`)
- [x] G0. Export the AWX project from the awx-task pod into `AWX-import/` (read-only).
  Check: `ls AWX-import && grep -rn "passwd" AWX-import | grep -v "{{"`.
  Result: 15 files; every `passwd` value is a template. The neighbour repository `junos-playbooks` holds a
  literal switch password in its history (reported to you, not touched).
- [x] G1. First conversion: one role, mocked scenarios, decision tree. Result: 15 scenarios passed, lint clean.
- [x] G2. Rebuild the role as phase files with approval, artifacts, separate reboot, recovery wait,
  post-verification and report. Check: `nix develop -c python /tmp/opencode/cu_test/harness.py`.
  Result: PENDING_FINAL_RUN
- [x] G3. Survey (`playbooks/juniper/code_upgrade_survey.json`), `requirements.yml`, `.gitignore`, the
  decision tree (`docs/code_upgrade_decision_tree.md`).
  Check: `nix develop -c ansible-lint playbooks/juniper/code_upgrade.yml roles/junos_code_upgrade/`;
  `nix develop -c yamllint -d '{extends: default, rules: {line-length: {max: 160}}}' playbooks/juniper/code_upgrade.yml roles/junos_code_upgrade`;
  `nix develop -c python /tmp/opencode/cu_test/doc_check.py`;
  `nix develop -c ansible-playbook --syntax-check -i inventories/production/hosts.yml playbooks/juniper/code_upgrade.yml`.
  Result: ansible-lint "Passed: 0 failure(s), 0 warning(s) on 20 files" (production profile); yamllint
  (default rules, line-length 160) rc 0; doc check "task names checked: 138, doc check passed";
  `--syntax-check` OK with the development and the production inventory; `no_log_check.py`: 28 device
  tasks, 0 passing passwd without `no_log`. All re-run after the last review fix
- [x] G5. Review: reviewer subagent, then the two audits it asked for (`no_log_check.py`: 28 device tasks, 0
  pass the password without `no_log`; real-module argument check with the vendored code).
  Result: the review stopped at its step limit with no confirmed finding; the argument check found that
  `attrs` as a plain string crashes the uncommitted-configuration RPC. Fixed (one-item list).
- [ ] G4. Real runs by you on a fleet SRX320: the dry run first, then the upgrade. Send the output of
  `show system storage` to tune the space defaults.
  Check: the dry run ends `DRY RUN PASSED:`, the upgrade ends `SUCCESS: <host> upgraded <old> -> <new>`.

Tests
- `/tmp/opencode/cu_test/harness.py` generates a stub `juniper.device` collection and an inventory with one
  fake SRX320, runs the real playbook against it (a local socket emulates the reboot on the NETCONF port) and
  asserts exit code, final line, outcome in `report.json`, check results, artifacts, the parameters of every
  module call and that the password appears nowhere. 28 scenarios: inputs rejected, unreachable, already
  compliant, downgrade blocked, platform mismatch, missing image, MD5 mismatch, SHA256 mismatch, low space,
  low space with the skip word, critical alarm, uncommitted configuration, not approved, dry run, validation
  rejected, stale package lock, install failed, install only, scheduled reboot, credential fallback without
  user and password (AWX), full upgrade, refused reboot, port never returns, wrong final version, strict and
  non-strict post diff, connection lost mid-run, image copied from the controller.

Out of scope
- Eight roles and `group_vars/junos.yml` (see Design); isolate and de-isolate (not in the AWX package);
  ISSU and NSSU; syncing the backup Routing Engine; launching the AWX job.

Risks
- The space defaults are estimates until a real `show system storage` of the SRX320 is seen.
- The AWX setup (credential injection, survey, artifacts kept) is documented but was not run.
- Dual Routing Engine systems, `no_copy: no`, `auto_cleanup`, `unlink`, `force_host` and the snapshot were
  only exercised against the stub.
- `request system storage cleanup` deletes temporary files in `/var/tmp`; the play looks for the image again
  afterwards and stops when it is gone.
- The change number annotation is an empty commit; check on one device that `show system commit` shows it.

### Part C — review and acceptance

- [x] C1. `reviewer` subagent on both diffs (`diff -ru /tmp/opencode/orig/roles roles`,
      `diff -ru /tmp/opencode/orig/playbooks playbooks`, `git -C /home/nikos/.omni-nix diff -- modules/apps/junos-mcp`).
      Result: "ship", no blocker. Its one should-fix (a first answer such as `abort` fell through to the apply) is
      closed by the new task `Fail if the answer for an existing configuration was neither 'keep' nor 'delete'`;
      harness 38 checks pass on the scratch copy, lint delta still 14. Its nit (typed duplicates) is D0.2.

- [x] C3. `reviewer` subagent again on the Part D diff (role, new playbook, new role, document). Findings are
      fixed and re-verified with the harness and D7.
      Result: "fix first". Blocker: the inventory override of `junos_wan_interface_post_check_commands` was dead
      code — the default list sat in role `vars/main.yml`, which outranks inventory group_vars, so the EX2300 would
      have run `show mpls interface` and every run would have failed the post-check and rolled back. Fixed by moving
      the list to the new `roles/junos_wan_interface/defaults/main.yml` (deviation from A4, which placed it in
      `vars/main.yml`). Proof: `/tmp/opencode/precedence_test.sh` with the real inventory shows the 4-command list
      before the fix and the 3-command dev override after it. Should-fix: the timer wording after a delete run (only
      the apply commit is still unconfirmed, so expiry restores the post-delete state) corrected in the rescue
      message and in the document; document nits (input rule, ID beyond the history, two failure-mode rows) applied;
      the duplicated `rollback_id` task var left as is. Re-verified: main harness 72 checks, rollback harness 26
      checks, `DOC-CHECK OK`, three syntax-checks, precedence test, lint delta still 22 findings of the two
      pre-existing kinds.

- [x] E1 (requested after C3). You typed `ge-0/0/4` at the prompt; it is now a second entry in
      `inventories/development/group_vars/juniper_wan.yml` (`10.247.0.4/31`, same lab shape as `ge-0/0/8`).
      Result: three syntax-checks OK; with `ge-0/0/4` typed the template renders only its lines; lint delta still 22.
      Checks ran through the store binary `/nix/store/q8lzg8xcxckh19zrb32c75za0bydgpcs-python3.14-ansible-core-2.21.5/bin/ansible-playbook`
      because this session's shell has no devShell on `PATH`.

- [x] C2. Final acceptance on the real device, run by you, after Part D:
  ```
  ansible-playbook -i inventories/development/hosts.yml playbooks/juniper/wan_interfaces.yml
  ```
  Expected: the fourth prompt appears; pre-check is `ok`; with Enter (or by typing its name) the play saves the
  backup, configures the EX2300 entry from A6, the post-check passes and the recap shows `failed=0`, `rescued=0`
  (`changed=3`: backup, apply, confirm — `4` after a confirmed delete; after `keep` it stops with `changed=0`).
  Afterwards the builder reads `show system commit` with the read-only probe to fix the rollback-ID mapping in the
  document.
  Result (Dec 9): passed on 10.0.0.203 with `ge-0/0/8`, answers `delete` and `YES`, change CHG345678: recap
  `ok=12 changed=4 unreachable=0 failed=0 rescued=0`. Backup file, confirmed delete and apply, post-check (three
  checks) and the confirming commit all ran for real. Two follow-ups: the backup is written under
  `roles/junos_wan_interface/backup/` (untracked, holds hashed secrets — must be git-ignored), and the rollback-ID
  mapping in the decision tree is still to be read from `show system commit`.

## Tests / verification
- Controller harness (`/tmp/opencode/run_flow_tests.sh`): runs the real `tasks/main.yml` with only the device
  tasks replaced by fixtures, through every flow: fresh, fresh with active protocol state, unknown name, typed
  subset, keep, delete+YES, delete+NO, `abort`, empty answer (answers typed into the real prompts through a pty).
  It also renders the real template and asserts its first line and its interface scope. It runs on a scratch copy
  of the repo (`/tmp/opencode/make_a6_scratch.sh`) that carries the pre-A6 `xe-0/0/8` inventory its markers are
  written for; the real dev inventory is covered by the A5/A6 checks. Latest result: 38 checks pass after the C1 fix.
- Part D extends the same harness (D2): block-aware stubs, failure injection through `STUB_FAIL_TASK`, and the
  scenarios `rollback2`, `rollback1`, `rollbackfail` plus the rollback role (D5). Rollback and confirmed commits
  themselves are not exercised against a device; C2 is their first real run.
- Project checks: syntax-check of the three playbooks, lint delta (A7, D7).
- Read-only device probes (`/tmp/opencode/probe_203.py`, show/get requests only, run on 10.0.0.203 and
  10.0.0.59:31041): reply shapes for empty and non-empty subtrees, the full `get-configuration` output through the
  planned parsing, and which of the four operational commands each platform accepts. They prove A3 and the A4
  command list; the apply step is only proven by C2.
- junos-mcp: stdio client against the edited `server.py` (B1), NixOS evaluation-only build (B2), installed binary
  after `omni-apply` (B3). Test without switching: `nixos-rebuild dry-activate` (yours).
- Part F extends the same harness: history, configuration and `show interfaces terse` fixtures for the new reads
  (AC19, AC20, AC24, AC25: the commit the task results do not show, the foreign commit, the unreadable history,
  the rolled-back run). The check-mode loads are first exercised on the EX2300 by F1 and F6.
- Not covered by the builder: any command that changes a device. C2 is the proof on 10.0.0.203.

## Out of scope
- Pinning `mcp<2` in `default.nix` instead of porting; wiring `junos-mcp` into Claude Code.
- `playbooks/juniper/interface_descriptions.yml` and its role (its template already renders correctly).
- Adding `xe-0/0/1` (or any interface other than the A6 entry) to the inventory.
- Renaming role variables for `var-naming`, replacing the `collections:` keyword, migrating to `juniper.device.*`
  FQCNs, touching the vendored `collections/` directory.
- Committing in `~/.omni-nix`.
- Rollback for `playbooks/juniper/interface_descriptions.yml`, `commit check`/`check_commit` (a `commit check`
  during a confirmed-commit timer confirms the pending change on recent Junos), handling unreachable hosts inside
  the role (the timer covers it; proven that `rescue` is not entered).
- Failing the run on a link that stays down (reported only), saving the report to a file, and the backup files
  and `.gitignore` (a separate decision).

## Risks / open questions
1. Closed by the probes: on both Junos versions an operational command without output returns a childless reply
   whose text is a newline, and `junos_command` turns that into an empty string. The module's text path still has no
   guard for an element without text, but no probe produced one. If a device ever does, the fix is to switch that
   command to its native RPC, whose output path is always safe.
2. With a non-terminal stdin the `pause` tasks are skipped. The role then never deletes, but it applies the template
   over existing configuration without asking (pre-existing, seen on the scratch copy). D0.1 closes this; without
   D0 it stays.
3. The pre-check now reads the whole configuration in `set` format once per run. That is one call instead of five per
   interface, but it moves the full config to the controller, as `junos_config` already does when it filters deletes.
4. Nothing that changes a device is verified by the builder. The read-only probes confirmed the pre-check fix and
   the post-check commands on 10.0.0.203 and 10.0.0.59:31041. Whether Junos accepts every line of the A6 entry on
   the EX2300 is only shown by C2: a rejected line stops the load and nothing is committed. The lab
   (10.0.0.31:32001-32010) was down and was not used.
5. The evaluation-only build in B2 builds the system toplevel and can take a while.
6. The harness lives in `/tmp/opencode`. If it is gone when the build starts, I recreate it before touching the repo.
7. The post-check commands are data now. On a platform that rejects a command still in the list, the post-check
   task fails with the device's RPC error (as the EX2300 does for `show mpls interface`); the inventory override
   is the fix.
8. `rollback N` restores the whole configuration, not only this interface. If somebody else commits between this
   run's commits and the rescue (or before you run the manual playbook), that commit is undone too. The decision
   tree tells the operator to read `show system commit` first.
9. The automatic rescue needs a working connection. If the controller dies, the SSH session drops or the host goes
   unreachable after a commit, the only safety net is the Junos timer (10 minutes by default). A run that was
   killed must be checked with `show system commit` and re-run to apply.
10. Backup files contain the full configuration, including hashed secrets and community names. They are written
    under `backup/` in the directory the playbook is started from (`~/github/ngeran/automation`, not a git repo,
    nothing is ignored). Treat them like the device configuration.
11. Which rollback ID undoes which run depends on how many commits the run and its confirming commit created. It
    is not documented consistently for Junos (and not the same question after two pending confirmed commits), so
    the document says "count the entries in `show system commit`"; the real mapping is read after C2.
12. The delete and apply commits are confirmed together by one plain commit. What Junos restores when two pending
    confirmed commits expire is assumed to be the configuration before the first one; it is not verified here.
13. The harness proves the control flow of the rescue (which rollback number, which message, when no rollback is
    attempted). The rollback RPC, the confirmed commits and the backup file are first exercised on the EX2300 at
    C2; a rejected line there is rolled back by the rescue, and that path is the acceptance for AC10.
14. The pending-commit marker (`commit confirmed, rollback in` in the first line of `show system commit`) comes from
    the Junos documentation. F1 cannot produce a pending commit, so the first real run that meets one (or a manual
    `commit confirmed 1`, yours) is the proof.
15. ansible.netcommon deprecates templates handed to a module through `src` (removal 2028-01-01). The apply task
    already does this; the dry run and the re-apply do the same.
16. The rescue and the report read the switch. When those reads fail, the message says that the history could not
    be read, nothing is rolled back, and the Junos timer remains the safety net (risk 9).
17. A rejected dry-run load can leave the lines before the rejected one in the session's private candidate. They
    are never committed, and the next run opens a new session.
