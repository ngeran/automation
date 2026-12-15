# Upgrade-specific filter plugins for roles/junos_code_upgrade. They hold the
# decision logic that does not need the device itself, so every rule below can
# be exercised with plain values:
#
#   junos_version_key(version)                        -> sortable version list
#   junos_version_compare(current, target)            -> equal | upgrade | downgrade
#   junos_release_distance(current, target)           -> quarterly releases jumped
#   junos_platform_check(image, model, tokens, map)   -> image/model compatibility verdict
#   junos_file_size(result, filename)                 -> image size in bytes on the device, or none
#   junos_checksum(text, algorithm)                   -> checksum found in command output
#   junos_storage(text)                               -> mount table of `show system storage`
#   junos_space_check(storage, ...)                   -> free space verdict per path
#   junos_space_lines(verdict)                        -> one line per checked path
#   junos_connection_lost(result)                     -> True when juniper.device could not connect
#   junos_error_text(result)                          -> first error message of a module result
#   junos_fpc_states(text)                            -> slot -> state from `show chassis fpc`
#   junos_boot_time(text)                             -> boot timestamp from `show system uptime`
#   junos_session_counts(results, names)              -> protocol session counts
#   junos_sessions_converged(before, after)           -> True when every session is back
#   junos_session_rows(before, after)                 -> comparison rows for ISIS and BFD
#   junos_raw_text(results, names)                    -> raw command output for artifacts
#   junos_record(checks, new)                         -> append timestamped check results
#   junos_failures(checks)                            -> "name: detail" of every failed check
#   junos_post_checks(rows, strict)                   -> checks for every changed diff row
#   junos_duration(seconds)                           -> H:MM:SS
#   junos_checks_table(checks)                        -> aligned plain-text check table
#
# Pure parsing only: nothing here talks to a device.

# ============================================================
# SECTION: Imports
# ============================================================
from __future__ import annotations

import os
import re
from datetime import datetime, timezone

from ansible.errors import AnsibleFilterError


# ============================================================
# SECTION: Parsing Patterns
# ============================================================
# Groups: major, minor, maintenance type, maintenance number, service type,
# service release, service update. Example: 23.4R2-S3.9 -> 23, 4, R, 2, S, 3, 9.
_VERSION = re.compile(
    r"^\s*v?(\d+)\.(\d+)([FRSX])(\d+)?(?:-([FRSX])(\d+)(?:\.(\d+))?)?", re.IGNORECASE
)
# Maintenance types ordered the way Junos numbers them within one release.
_TYPE_RANK = {"F": 0, "R": 1, "S": 2, "X": 3}

# `file list <file> detail`: mode, links, owner, group, size, month, day, time, name.
_FILE_DETAIL = re.compile(r"^\S+\s+\d+\s+\S+\s+\S+\s+(\d+)\s+\S+\s+\d+\s+\S+\s+(\S+)\s*$", re.M)

# `show system storage`: filesystem, blocks, used, avail, capacity, mount.
_STORAGE_LINE = re.compile(r"^(\S+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)%\s+(\S.*?)\s*$")

# `show chassis fpc`: one row per slot with the state in the second column.
_FPC_LINE = re.compile(
    r"^\s*(\d+)\s+(Online|Offline|Empty|Absent|Present|Failed|Down|Not Present|Diag-\S+)\b",
    re.IGNORECASE,
)

# Protocol session rows. The key is matched against the end of the command name.
_SESSION_PATTERNS = {
    "bgp": (re.compile(r"bgp summary$"), re.compile(r"\bestab\w*", re.IGNORECASE)),
    "ospf": (re.compile(r"ospf neighbor$"), re.compile(r"^\s*\S+\s+\S+\s+Full\b", re.IGNORECASE)),
    "isis": (re.compile(r"isis adjacency$"), re.compile(r"^\S+\s+\S+\s+\d+\s+Up\b")),
    "ldp": (re.compile(r"ldp neighbor$"), re.compile(r"^\s*\S+\s+\S+\s+Oper\b")),
    "rsvp": (re.compile(r"rsvp session$"), re.compile(r"^\s*\S+\s+\S+\s+Up\b")),
    "bfd": (re.compile(r"bfd session$"), re.compile(r"^\s*\S+\s+Up\b")),
}

_CHECK_RESULTS = ("PASS", "FAIL", "WARN", "SKIP", "INFO")

# juniper.device reports a failed connection attempt with this text, both in
# the connection plugin and in the module_utils shared by every module.
_CONNECTION_ERROR = "unable to make a pyez connection"


def _truthy(value) -> bool:
    """Boolean from real booleans and from their templated text ('True', 'false', 'yes')."""
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1")
    return bool(value)


def _result_messages(result) -> list:
    """The message of a juniper.device result and of each per-command result in it."""
    if not isinstance(result, dict):
        return []
    messages = [str(result.get("msg") or "")]
    for item in result.get("results") or []:
        if isinstance(item, dict):
            messages.append(str(item.get("msg") or ""))
    return [message for message in messages if message]


def junos_connection_lost(result) -> bool:
    """True when a juniper.device result says that the device could not be reached."""
    return any(_CONNECTION_ERROR in message.lower() for message in _result_messages(result))


def junos_error_text(result) -> str:
    """The first error message of a juniper.device result, or '' when there is none."""
    messages = _result_messages(result)
    return " ".join(messages[0].split())[:300] if messages else ""


# ============================================================
# SECTION: Version Logic
# ============================================================
def junos_version_key(version) -> list:
    """Sortable [major, minor, maintenance, type rank, service release, service update]."""
    match = _VERSION.match(str(version or ""))
    if not match:
        raise AnsibleFilterError(
            "junos_version_key: '%s' is not a Junos version such as 25.2R2-S2.2" % version
        )
    major, minor, kind, maint, _s_kind, service, update = match.groups()
    return [int(major), int(minor), int(maint or 0), _TYPE_RANK[kind.upper()],
            int(service or 0), int(update or 0)]


def junos_version_compare(current, target) -> str:
    """equal, upgrade or downgrade, judged on the full version string."""
    current_key, target_key = junos_version_key(current), junos_version_key(target)
    if current_key == target_key:
        return "equal"
    return "upgrade" if target_key > current_key else "downgrade"


def junos_release_distance(current, target) -> int:
    """Number of quarterly releases between current and target (23.4 -> 25.2 is 6)."""
    current_key, target_key = junos_version_key(current), junos_version_key(target)
    return (target_key[0] * 4 + target_key[1]) - (current_key[0] * 4 + current_key[1])


# ============================================================
# SECTION: Image and Platform Checks
# ============================================================
def junos_model_prefix(model) -> str:
    """'EX2300-48P' -> 'EX2300', 'SRX550M' -> 'SRX550M', 'mx240' -> 'MX240'."""
    token = re.split(r"[\s\-]", str(model or "").strip())[0].upper()
    match = re.match(r"^[A-Z]+\d+[A-Z]?", token)
    return match.group(0) if match else token


def junos_platform_check(image_filename, model, tokens, model_map=None) -> dict:
    """Decide whether an image name fits a device model.

    tokens:    image name fragment -> model families (leading letters of the model) that accept it.
    model_map: exact model prefix -> image name fragment that model requires.
    A wrong family or model is FAIL, an image name without a known fragment is WARN.
    """
    if not isinstance(tokens, dict):
        raise AnsibleFilterError("junos_platform_check: tokens must be a dict")
    name = str(image_filename or "").lower()
    prefix = junos_model_prefix(model)
    letters = re.match(r"^[A-Z]+", prefix)
    family = letters.group(0) if letters else ""
    # Longest fragment first, so "junos-install-evo-acx" wins over "junos-install-evo".
    token = next((item for item in sorted(tokens, key=len, reverse=True) if item in name), "")
    verdict = {
        "token": token,
        "model": prefix,
        "family": family,
        "family_ok": None,
        "model_ok": None,
        "verdict": "WARN",
        "detail": "",
    }
    if "domestic" in name:
        verdict["crypto"] = "domestic"
    elif "limited" in name:
        verdict["crypto"] = "limited"
    else:
        verdict["crypto"] = "worldwide"

    if not token:
        verdict["detail"] = "no known platform fragment in the image name; check the release notes"
        return verdict

    verdict["family_ok"] = family in [str(item).upper() for item in (tokens[token] or [])]
    verdict["verdict"] = "PASS"
    verdict["detail"] = "image family '%s' accepted for model %s" % (token, prefix)
    if not verdict["family_ok"]:
        verdict["verdict"] = "FAIL"
        verdict["detail"] = "image %s is built for %s, not for this device (%s)" % (
            name,
            "/".join(str(item) for item in (tokens[token] or [])),
            prefix,
        )

    for required_model, fragment in (model_map or {}).items():
        if prefix == str(required_model).upper():
            verdict["model_ok"] = str(fragment).lower() in name
            if not verdict["model_ok"]:
                verdict["verdict"] = "FAIL"
                verdict["detail"] += "; model %s needs an image named '%s'" % (prefix, fragment)
            break
    return verdict


def junos_file_size(result, filename) -> int | None:
    """Size in bytes reported by `file list <file> detail`, or None when the file is absent."""
    if isinstance(result, dict) and result.get("failed"):
        return None
    text = result if isinstance(result, str) else "\n".join(
        str((result or {}).get(key) or "") for key in ("stdout", "msg")
    )
    if "no such file" in text.lower():
        return None
    wanted = str(filename)
    for match in _FILE_DETAIL.finditer(text):
        if os.path.basename(match.group(2)) == wanted:
            return int(match.group(1))
    return None


def junos_checksum(text, algorithm: str = "md5") -> str:
    """Lower-case checksum from `file checksum` output, or '' when none was printed."""
    length = 64 if "256" in str(algorithm) else 32
    match = re.search(r"\b[0-9a-fA-F]{%d}\b" % length, str(text or ""))
    return match.group(0).lower() if match else ""


# ============================================================
# SECTION: Storage and Hardware State
# ============================================================
def junos_storage(text) -> list:
    """Mounts of `show system storage` with sizes converted to MB."""
    block_bytes = 1024
    mounts = []
    for line in str(text or "").splitlines():
        if re.search(r"\b512-blocks\b", line):
            block_bytes = 512
        match = _STORAGE_LINE.match(line)
        if match:
            scale = block_bytes / 1048576.0
            mounts.append(
                {
                    "filesystem": match.group(1),
                    "mount": match.group(6),
                    "total_mb": int(int(match.group(2)) * scale),
                    "used_mb": int(int(match.group(3)) * scale),
                    "free_mb": int(int(match.group(4)) * scale),
                    "used_pct": int(match.group(5)),
                }
            )
    return mounts


def _serving_mount(storage: list, path: str) -> dict | None:
    """The mount with the longest path that contains `path` ('/' serves everything)."""
    candidates = [m for m in storage if path == m["mount"] or path.startswith(m["mount"].rstrip("/") + "/")]
    return max(candidates, key=lambda m: len(m["mount"])) if candidates else None


def _required_mb(spec, image_mb, factor, margin, need_copy) -> int:
    if isinstance(spec, (int, float)):
        return int(spec)
    rule = str(spec).lower()
    if rule == "image":
        return int(float(image_mb) * float(factor) + float(margin))
    if rule == "image_if_copied":
        return int(float(image_mb) * float(factor) + float(margin)) if need_copy else int(margin)
    raise AnsibleFilterError("junos_space_check: unknown requirement '%s'" % spec)


def junos_space_check(storage, image_dir, image_mb, need_copy, mounts, factor=1.5, margin=500) -> dict:
    """Free space verdict for every path in `mounts`.

    Requirement per path: a number is a fixed MB minimum, "image" is
    image size x factor + margin, "image_if_copied" is the same but only when
    the image still has to be copied to the device (the margin otherwise).
    """
    if not isinstance(mounts, dict):
        raise AnsibleFilterError("junos_space_check: mounts must be a dict")
    need_copy = _truthy(need_copy)
    checks = []
    for path, spec in mounts.items():
        serving = _serving_mount(storage, path)
        required = _required_mb(spec, image_mb, factor, margin, need_copy)
        if serving is None:
            checks.append({"path": path, "mount": "", "filesystem": "", "free_mb": 0,
                           "required_mb": required, "result": "FAIL"})
            continue
        free = serving["free_mb"]
        checks.append({"path": path, "mount": serving["mount"], "filesystem": serving["filesystem"],
                       "free_mb": free, "required_mb": required,
                       "result": "PASS" if free >= required else "FAIL"})
    short = [check["path"] for check in checks if check["result"] == "FAIL"]
    return {"checks": checks, "ok": not short, "short": short}


def junos_space_lines(verdict) -> list:
    """"path (on mount): N MB free, M MB required (RESULT)" for every checked path.

    Accepts a junos_space_check verdict or only its list of checks.
    """
    checks = verdict.get("checks", []) if isinstance(verdict, dict) else (verdict or [])
    lines = []
    for check in checks:
        where = check["path"]
        if check["mount"] != check["path"]:
            where += " (on %s)" % (check["mount"] or "an unknown mount")
        lines.append("%s: %d MB free, %d MB required (%s)" % (
            where, check["free_mb"], check["required_mb"], check["result"]))
    return lines


def junos_fpc_states(text) -> dict:
    """Slot -> state from `show chassis fpc`; empty when the device prints no FPC table."""
    states = {}
    for line in str(text or "").splitlines():
        match = _FPC_LINE.match(line)
        if match:
            states[match.group(1)] = match.group(2).capitalize()
    return states


def junos_boot_time(text) -> str:
    """Boot timestamp from `show system uptime'; the '(… ago)' tail is dropped so the
    value only changes when the device really reboots."""
    match = re.search(r"System booted:\s*(.+)", str(text or ""))
    if not match:
        return ""
    return re.sub(r"\s*\(.*\)\s*$", "", match.group(1)).strip()


# ============================================================
# SECTION: Protocol Session Convergence
# ============================================================
def _by_command(results, names) -> dict:
    if not isinstance(results, list) or not isinstance(names, list) or len(results) != len(names):
        raise AnsibleFilterError("results and names must be equally sized lists")
    return {str(name).lower(): result or {} for name, result in zip(names, results)}


def junos_session_counts(results, names) -> dict:
    """Sessions that are up per protocol (bgp, ospf, isis, ldp, rsvp, bfd).

    A protocol whose command is missing from `names` or failed on the device
    gets None, which means 'nothing to compare' rather than zero.
    """
    by_name = _by_command(results, names)
    counts = {}
    for protocol, (suffix, pattern) in _SESSION_PATTERNS.items():
        result = next((item for name, item in by_name.items() if suffix.search(name)), None)
        if result is None or result.get("failed"):
            counts[protocol] = None
            continue
        stdout = str(result.get("stdout") or "")
        counts[protocol] = sum(1 for line in stdout.splitlines() if pattern.search(line))
    return counts


def junos_sessions_converged(before, after) -> bool:
    """True when every session count of the baseline is reached again."""
    return all(after.get(key) == value for key, value in (before or {}).items())


def junos_session_rows(before, after) -> list:
    """Comparison rows for the session types that junos_diff does not cover."""
    rows = []
    for protocol, label in (("isis", "ISIS adjacencies"), ("bfd", "BFD sessions")):
        base, now = (before or {}).get(protocol), (after or {}).get(protocol)
        if base is None and now is None:
            rows.append({"check": label, "before": "not available", "after": "not available",
                         "result": "skipped", "note": ""})
        elif base is None or now is None:
            rows.append({"check": label, "before": str(base), "after": str(now),
                         "result": "CHANGED", "note": "session state unavailable on one side"})
        else:
            rows.append({"check": label, "before": "%d up" % base, "after": "%d up" % now,
                         "result": "same" if base == now else "CHANGED", "note": ""})
    return rows


def junos_session_lines(before, after) -> str:
    """"bgp 1/1, ospf 2/2, bfd ?/3": session counts after the upgrade against the baseline."""
    parts = []
    for protocol, baseline in (before or {}).items():
        current = (after or {}).get(protocol)
        parts.append("%s %s/%s" % (protocol, "?" if current is None else current, baseline))
    return ", ".join(parts) or "no protocol session counter"


# ============================================================
# SECTION: Artifacts and Check Bookkeeping
# ============================================================
def junos_raw_text(results, names) -> str:
    """Raw output of every command, one '### command' block per command."""
    by_name = _by_command(results, names)
    blocks = []
    for name in names:
        result = by_name[str(name).lower()]
        if result.get("failed"):
            body = "[command failed] " + str(result.get("msg") or "no output")
        else:
            body = str(result.get("stdout") or "[no output]")
        blocks.append("### %s\n%s" % (name, body.rstrip()))
    return "\n\n".join(blocks) + "\n"


def junos_record(checks, new) -> list:
    """Append one check (dict) or several (list of dicts), stamped with the UTC time."""
    items = new if isinstance(new, list) else [new]
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    rows = list(checks or [])
    for item in items:
        row = dict(item)
        row["result"] = str(row.get("result", "INFO")).upper()
        if row["result"] not in _CHECK_RESULTS:
            raise AnsibleFilterError("junos_record: unknown result '%s'" % row["result"])
        row["detail"] = "" if row.get("detail") is None else str(row["detail"])
        row["time"] = stamp
        rows.append(row)
    return rows


def junos_failures(checks) -> list:
    """'name: detail' for every failed check, in the order they were recorded."""
    return ["%s: %s" % (row.get("name"), row.get("detail")) for row in (checks or [])
            if str(row.get("result")).upper() == "FAIL"]


def junos_post_checks(rows, strict=True, prefix="Post-check: ") -> list:
    """One check per comparison row that changed: FAIL, or WARN when not strict.

    Rows marked 'same' or 'skipped' stay silent: the report lists only what
    the operator has to look at. New alarms always fail: they are never a
    tolerated side effect of a reboot.
    """
    strict = _truthy(strict)
    checks = []
    for row in rows or []:
        if str(row.get("result", "same")) not in ("CHANGED", "NEW ALARMS"):
            continue
        note = str(row.get("note") or "")
        detail = "%s -> %s%s" % (row.get("before", ""), row.get("after", ""),
                                 " (%s)" % note if note else "")
        checks.append({"name": prefix + str(row.get("check", "")),
                       "result": "FAIL" if (strict or row.get("result") == "NEW ALARMS") else "WARN",
                       "detail": " ".join(detail.split())[:240]})
    return checks


def junos_duration(seconds) -> str:
    total = max(0, int(seconds or 0))
    return "%d:%02d:%02d" % (total // 3600, (total % 3600) // 60, total % 60)


def junos_checks_table(checks) -> str:
    """Aligned plain-text table of the recorded checks."""
    rows = list(checks or [])
    name_width = max([len("CHECK")] + [len(str(r.get("name", ""))) for r in rows])
    lines = ["%s  %s  %s  %s" % ("CHECK".ljust(name_width), "RESULT", "TIME (UTC)", "DETAIL"),
             "-" * (name_width + 36)]
    for row in rows:
        detail = " | ".join(str(row.get("detail", "")).splitlines()) or "-"
        lines.append("%s  %s  %s  %s" % (str(row.get("name", "")).ljust(name_width),
                                         str(row.get("result", "")).ljust(6),
                                         str(row.get("time", "")).ljust(19), detail))
    return "\n".join(lines)


# ============================================================
# SECTION: Filter Plugin Export
# ============================================================
class FilterModule:
    def filters(self):
        return {
            "junos_version_key": junos_version_key,
            "junos_version_compare": junos_version_compare,
            "junos_release_distance": junos_release_distance,
            "junos_platform_check": junos_platform_check,
            "junos_file_size": junos_file_size,
            "junos_checksum": junos_checksum,
            "junos_storage": junos_storage,
            "junos_space_check": junos_space_check,
            "junos_space_lines": junos_space_lines,
            "junos_connection_lost": junos_connection_lost,
            "junos_error_text": junos_error_text,
            "junos_fpc_states": junos_fpc_states,
            "junos_boot_time": junos_boot_time,
            "junos_session_counts": junos_session_counts,
            "junos_sessions_converged": junos_sessions_converged,
            "junos_session_rows": junos_session_rows,
            "junos_session_lines": junos_session_lines,
            "junos_raw_text": junos_raw_text,
            "junos_record": junos_record,
            "junos_failures": junos_failures,
            "junos_post_checks": junos_post_checks,
            "junos_duration": junos_duration,
            "junos_checks_table": junos_checks_table,
        }
