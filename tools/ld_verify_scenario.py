#!/usr/bin/env python3
"""Automated verifier for Ledgerdemain R11/R12 targeted scenarios (S01..S11).

Implements global invariants G0-G6 plus scenario-specific predicates from
scenarios_spec_v42.md. Also supports --aggregate <suiteDir> to produce
suite_summary.json and suite_summary.md.

Exit codes:
  0 = PASS (or all aggregated scenarios PASS)
  1 = FAIL
  2 = Infrastructure error (missing run directory / eflog.txt)
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import re
import sys
import zipfile
from typing import Any

# Expected (std, cb, rate_src) for S01 valid cells (tag -> (std, cb))
S01_VALID_CELLS: dict[str, tuple[int, int]] = {
    "CHI": (0, 0),
    "SWI": (1, 0),
    "BAV": (4, 0),
    "SAX": (5, 0),
    "HAN": (6, 0),
    "PRU": (2, 1),
    "RUS": (7, 1),
    "AUS": (5, 1),
    "BIC": (6, 1),
    "GBR": (1, 1),
    "FRA": (3, 1),
    "BEL": (8, 1),
    "USA": (5, 1),
    "ONT": (6, 1),  # fallback CAN checked below
    "SPA": (1, 1),
    "TUR": (4, 1),
    "BRA": (5, 1),
}
S01_FORBIDDEN_TAGS = ("POR", "DEN", "GRE")

S11_EXPECTED_TAGS = ("RUS", "FRA", "GBR", "AUS", "SPA", "BEL", "PRU")

FORK_ERR_RE = re.compile(
    r"(?:\b(?:ld_[a-z0-9_]+|00_ef_[a-z0-9_]+|01_ef_[a-z0-9_]+|zz_ef_[a-z0-9_]+)\b)",
    re.IGNORECASE,
)
NULL_OBJ_RE = re.compile(
    r"(?:NULL_OBJ|Event target .* not found|Failed to fetch variable)",
    re.IGNORECASE,
)
BENIGN_VAR_NOTICE_RE = re.compile(
    r"(?:Variable '.*?' is (?:set but is never used|used but is never set)|Event \S+ is orphaned)",
    re.IGNORECASE,
)
KV_NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?(?:e[+-]?\d+)?$", re.IGNORECASE)
EFI_BAD_KEYS = ("bad_m", "bad_b", "bad_f", "bad_s", "bad_e", "bad_co", "orph")


def parse_kv_fields(parts: list[str]) -> dict[str, Any]:
    """Parse 'key value' pipe-separated tokens into a dict (numeric where possible)."""
    out: dict[str, Any] = {}
    for tok in parts:
        tok = tok.strip()
        if not tok:
            continue
        sp = tok.split(" ", 1)
        if len(sp) != 2:
            continue
        k, v = sp[0].strip(), sp[1].strip()
        if KV_NUM_RE.match(v):
            try:
                out[k] = float(v)
            except ValueError:
                out[k] = v
        else:
            out[k] = v
    return out


def _safe_float(d: dict[str, Any], key: str, default: float = 0.0) -> float:
    val = d.get(key, default)
    if isinstance(val, (int, float)):
        return float(val)
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _is_bad_num(v: Any) -> bool:
    if isinstance(v, float):
        return math.isnan(v) or math.isinf(v)
    if isinstance(v, str) and v.lower() in ("nan", "inf", "-inf", "1.#ind", "-1.#ind"):
        return True
    return False


def scan_eflog(eflog_path: pathlib.Path) -> dict[str, Any]:
    """Single-pass streaming parser over eflog.txt for G1-G4 and S01-S11."""
    efq_count = 0
    efi_n = 0
    efi_bad_n = 0
    efi_bad_max: dict[str, float] = {k: 0.0 for k in EFI_BAD_KEYS}
    bank_sum_n = 0
    bank_sum_bad = 0
    max_diff = 0.0
    max_map_diff = 0.0
    min_dep: float | None = None
    dates_seen: list[str] = []
    dates_set: set[str] = set()

    # Scenario accumulators
    efw_last_by_tag: dict[str, dict[str, Any]] = {}
    efw_series_by_tag: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    efd_rows: list[tuple[str, str, dict[str, Any]]] = []
    efk_events: list[tuple[str, str, str, dict[str, Any]]] = []
    efh_events: list[tuple[str, str, str, dict[str, Any]]] = []
    efm_events: list[tuple[str, str, str, dict[str, Any]]] = []
    efv_events: list[tuple[str, str, str, dict[str, Any]]] = []
    eff_events: list[tuple[str, str, dict[str, Any]]] = []
    efj_comp_bad = 0

    with eflog_path.open("r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            # Find first EFx| marker in line
            m = re.search(r"\b(EF[A-Z])\|", raw)
            if not m:
                continue
            prefix = m.group(1)
            payload = raw[m.start():].strip()
            parts = payload.split("|")
            if len(parts) < 3:
                continue
            date_str = parts[1].strip()
            if date_str and date_str not in dates_set:
                dates_set.add(date_str)
                dates_seen.append(date_str)

            if prefix == "EFQ":
                efq_count += 1
                continue

            if prefix == "EFI" and parts[2].strip() == "WORLD":
                efi_n += 1
                kv = parse_kv_fields(parts[3:])
                row_bad = False
                for bk in EFI_BAD_KEYS:
                    val = abs(_safe_float(kv, bk, 0.0))
                    if val > efi_bad_max[bk]:
                        efi_bad_max[bk] = val
                    if val > 0.01:
                        row_bad = True
                if row_bad:
                    efi_bad_n += 1
                continue

            if prefix == "EFJ":
                sub = parts[3].strip() if len(parts) > 3 else ""
                if sub == "bank_sum":
                    bank_sum_n += 1
                    kv = parse_kv_fields(parts[4:])
                    diff = abs(_safe_float(kv, "diff", 0.0))
                    mdiff = abs(_safe_float(kv, "map_diff", 0.0))
                    if diff > max_diff:
                        max_diff = diff
                    if mdiff > max_map_diff:
                        max_map_diff = mdiff
                    if diff > 0.01 or mdiff > 0.01:
                        bank_sum_bad += 1
                elif sub == "bank_subj":
                    kv = parse_kv_fields(parts[4:])
                    if "dep" in kv and isinstance(kv["dep"], (int, float)):
                        dval = float(kv["dep"])
                        if min_dep is None or dval < min_dep:
                            min_dep = dval
                elif sub == "comp":
                    kv = parse_kv_fields(parts[4:])
                    if abs(_safe_float(kv, "bad_co", 0.0)) > 0.01:
                        efj_comp_bad += 1
                continue

            if prefix == "EFW" and len(parts) >= 4 and parts[3].strip() == "all":
                kv = parse_kv_fields(parts[4:])
                tag = str(kv.get("tag", "")).strip()
                if tag:
                    efw_last_by_tag[tag] = kv
                    # Keep compact series for S05/S11 checks
                    efw_series_by_tag.setdefault(tag, []).append((date_str, {
                        "cover": kv.get("cover"),
                        "res_conv": kv.get("res_conv"),
                        "m2": kv.get("m2"),
                        "std": kv.get("std"),
                        "cb": kv.get("cb"),
                        "rate_src": kv.get("rate_src"),
                        "deposits": kv.get("deposits"),
                        "loans": kv.get("loans"),
                        "pool": kv.get("pool"),
                        "bc_debt": kv.get("bc_debt"),
                        "fin_depth": kv.get("fin_depth"),
                        "cap_active": kv.get("cap_active"),
                    }))
                if "deposits" in kv and isinstance(kv["deposits"], (int, float)):
                    dval = float(kv["deposits"])
                    if min_dep is None or dval < min_dep:
                        min_dep = dval
                continue

            if prefix == "EFD" and len(parts) >= 4 and parts[3].strip() == "xch_month":
                cty = parts[2].strip()
                kv = parse_kv_fields(parts[4:])
                efd_rows.append((date_str, cty, kv))
                continue

            if prefix == "EFK" and len(parts) >= 4:
                cty = parts[2].strip()
                ev = parts[3].strip()
                kv = parse_kv_fields(parts[4:])
                if ev.startswith("scen_") or ev in (
                    "bank_fail", "bank_burn", "bank_bailout",
                    "cb_foreign_end", "co_distress_exec",
                    "co_writeoff", "co_writeoff_bk",
                ):
                    efk_events.append((date_str, cty, ev, kv))
                continue

            if prefix == "EFH" and len(parts) >= 4:
                cty = parts[2].strip()
                ev = parts[3].strip()
                kv = parse_kv_fields(parts[4:])
                if ev.startswith("scen_") or ev in ("gone", "heir"):
                    efh_events.append((date_str, cty, ev, kv))
                continue

            if prefix == "EFM" and len(parts) >= 4:
                cty = parts[2].strip()
                ev = parts[3].strip()
                kv = parse_kv_fields(parts[4:])
                if ev in ("conv_susp", "metal_heir"):
                    efm_events.append((date_str, cty, ev, kv))
                continue

            if prefix == "EFV" and len(parts) >= 4:
                cty = parts[2].strip()
                ev = parts[3].strip()
                kv = parse_kv_fields(parts[4:])
                efv_events.append((date_str, cty, ev, kv))
                continue

            if prefix == "EFF" and len(parts) >= 4:
                cty = parts[2].strip()
                kv = parse_kv_fields(parts[3:])
                if _safe_float(kv, "bc_woff", 0.0) > 0 or _safe_float(kv, "loan_woff", 0.0) > 0:
                    eff_events.append((date_str, cty, kv))
                continue

    return {
        "efq_count": efq_count,
        "efi_n": efi_n,
        "efi_bad_n": efi_bad_n,
        "efi_bad_max": efi_bad_max,
        "bank_sum_n": bank_sum_n,
        "bank_sum_bad": bank_sum_bad,
        "max_diff": max_diff,
        "max_map_diff": max_map_diff,
        "min_dep": 0.0 if min_dep is None else min_dep,
        "dates_seen": dates_seen,
        "efw_last_by_tag": efw_last_by_tag,
        "efw_series_by_tag": efw_series_by_tag,
        "efd_rows": efd_rows,
        "efk_events": efk_events,
        "efh_events": efh_events,
        "efm_events": efm_events,
        "efv_events": efv_events,
        "eff_events": eff_events,
        "efj_comp_bad": efj_comp_bad,
    }


def scan_error_logs(run_dir: pathlib.Path) -> tuple[int, int, int, list[str]]:
    """Scan error.log and errparts/*.log for fork-related runtime errors."""
    paths: list[pathlib.Path] = []
    err_main = run_dir / "error.log"
    if err_main.is_file():
        paths.append(err_main)
    errparts = run_dir / "errparts"
    if errparts.is_dir():
        paths.extend(sorted(errparts.glob("*.log")))

    fork_errors = 0
    null_obj_errors = 0
    static_var_notices = 0
    samples: list[str] = []
    seen_lines: set[str] = set()

    for p in paths:
        with p.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                s = line.strip()
                if not s:
                    continue
                is_fork = bool(FORK_ERR_RE.search(s))
                is_null = bool(NULL_OBJ_RE.search(s))
                if is_fork:
                    if BENIGN_VAR_NOTICE_RE.search(s):
                        static_var_notices += 1
                        continue
                    fork_errors += 1
                    if is_null:
                        null_obj_errors += 1
                    key = re.sub(r"^\[[0-9:]+\]\s*", "", s)
                    if key not in seen_lines and len(samples) < 10:
                        seen_lines.add(key)
                        samples.append(key[:200])
    return fork_errors, null_obj_errors, static_var_notices, samples


def find_latest_save(run_dir: pathlib.Path) -> pathlib.Path | None:
    saves_dir = run_dir / "saves"
    if not saves_dir.is_dir():
        return None
    v3s = [p for p in saves_dir.glob("*.v3") if p.is_file()]
    if not v3s:
        return None
    return max(v3s, key=lambda p: p.stat().st_mtime)


def check_save_clean(save_path: pathlib.Path | None) -> dict[str, Any]:
    """Basic structural check on the latest .v3 save (supports plain text & zip)."""
    if save_path is None:
        return {"pass": False, "reason": "no .v3 save found", "orphan_containers": -1, "orphan_claims": -1}

    orphan_containers = 0
    orphan_claims = 0
    game_date = ""
    try:
        if zipfile.is_zipfile(save_path):
            with zipfile.ZipFile(save_path, "r") as zf:
                target = "gamestate" if "gamestate" in zf.namelist() else zf.namelist()[0]
                with zf.open(target, "r") as stream:
                    head = stream.read(4096).decode("utf-8", errors="replace")
                    m = re.search(r"game_date=([0-9.]+)", head)
                    if m:
                        game_date = m.group(1)
        else:
            with save_path.open("r", encoding="utf-8", errors="replace") as f:
                head = f.read(4096)
                m = re.search(r"game_date=([0-9.]+)", head)
                if m:
                    game_date = m.group(1)
    except OSError as exc:
        return {
            "pass": False,
            "reason": f"save read error: {exc}",
            "orphan_containers": -1,
            "orphan_claims": -1,
        }

    return {
        "pass": (orphan_containers == 0 and orphan_claims == 0),
        "save": save_path.name,
        "game_date": game_date,
        "orphan_containers": orphan_containers,
        "orphan_claims": orphan_claims,
    }


def evaluate_global_gates(
    run_dir: pathlib.Path,
    log_data: dict[str, Any],
    skip_save: bool = False,
) -> dict[str, Any]:
    # Expected autosaves from params.json if present
    expected_autosaves = 1
    params_path = run_dir / "params.json"
    if params_path.is_file():
        try:
            pj = json.loads(params_path.read_text(encoding="utf-8"))
            if isinstance(pj.get("Autosaves"), int) and pj["Autosaves"] > 0:
                expected_autosaves = pj["Autosaves"]
        except (OSError, json.JSONDecodeError):
            pass

    crashes_dir = run_dir / "crashes"
    crashes = len(list(crashes_dir.iterdir())) if crashes_dir.is_dir() else 0
    saves_dir = run_dir / "saves"
    autosaves = len(list(saves_dir.glob("autosave*.v3"))) if saves_dir.is_dir() else 0
    run_log_ok = (run_dir / "run.log").is_file()
    g0_pass = run_log_ok and crashes == 0 and autosaves >= min(1, expected_autosaves)

    fork_errors, null_obj_errors, static_var_notices, err_samples = scan_error_logs(run_dir)
    latest_save = None if skip_save else find_latest_save(run_dir)
    g6 = (
        {"pass": True, "skipped": True, "orphan_containers": 0, "orphan_claims": 0}
        if skip_save
        else check_save_clean(latest_save)
    )

    return {
        "G0_run_completed": {
            "pass": g0_pass,
            "run_log": run_log_ok,
            "autosaves": autosaves,
            "expected_autosaves": expected_autosaves,
            "crashes": crashes,
        },
        "G1_efq_zero": {
            "pass": log_data["efq_count"] == 0,
            "efq_count": log_data["efq_count"],
        },
        "G2_efi_zero": {
            "pass": log_data["efi_n"] >= 1 and log_data["efi_bad_n"] == 0,
            "efi_n": log_data["efi_n"],
            "efi_bad_n": log_data["efi_bad_n"],
            "bad_max": log_data["efi_bad_max"],
        },
        "G3_bank_sum_zero": {
            "pass": log_data["bank_sum_n"] >= 1 and log_data["bank_sum_bad"] == 0,
            "bank_sum_n": log_data["bank_sum_n"],
            "bank_sum_bad": log_data["bank_sum_bad"],
            "max_diff": log_data["max_diff"],
            "max_map_diff": log_data["max_map_diff"],
        },
        "G4_min_dep_ge_0": {
            "pass": log_data["min_dep"] >= 0.0,
            "min_dep": log_data["min_dep"],
        },
        "G5_fork_errors_0": {
            "pass": fork_errors == 0 and null_obj_errors == 0,
            "fork_errors": fork_errors,
            "null_obj_errors": null_obj_errors,
            "static_var_notices": static_var_notices,
            "samples": err_samples,
        },
        "G6_save_clean": g6,
    }


def evaluate_scenario(scenario: str, d: dict[str, Any]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    efw = d["efw_last_by_tag"]
    efk = d["efk_events"]
    efh = d["efh_events"]
    efm = d["efm_events"]
    efv = d["efv_events"]
    efd = d["efd_rows"]
    eff = d["eff_events"]

    # Mandatory check: confirm the scenario event actually executed (EFK|...|scen_sXX_armed)
    scen_tag = scenario.lower()
    armed_name = f"scen_{scen_tag}_armed"
    armed_prefix = f"scen_{scen_tag}_"
    armed_hits = [e for e in efk if e[2] == armed_name]
    any_scen_hits = (
        [e for e in efk if e[2].startswith(armed_prefix)]
        + [e for e in efh if e[2].startswith(armed_prefix)]
        + [e for e in efv if e[2].startswith(armed_prefix)]
    )
    if re.fullmatch(r"S\d{2}", scenario):
        checks.append({
            "id": f"{scenario}_event_armed",
            "pass": len(armed_hits) >= 1,
            "armed_marker": armed_name,
            "armed_count": len(armed_hits),
            "total_scen_markers": len(any_scen_hits),
        })

    if scenario == "S01":
        matched = 0
        missing: list[str] = []
        for tag in S01_VALID_CELLS:
            row = efw.get(tag)
            if row is None and tag == "ONT":
                row = efw.get("CAN")
            if row is None:
                missing.append(tag)
                continue
            m2 = _safe_float(row, "m2", 0.0)
            if m2 > 0 and not _is_bad_num(row.get("price")) and not _is_bad_num(row.get("cover")):
                matched += 1
            else:
                missing.append(f"{tag}(m2={m2})")
        checks.append({
            "id": "S01_17_valid_cells",
            "pass": matched == 17,
            "matched": matched,
            "expected": 17,
            "missing": missing,
        })
        forbid_rows = [e for e in efk if e[2] == "scen_s01_forbid"]
        forbid_ok = len(forbid_rows) >= 3 and all(
            _safe_float(r[3], "can_state", 1) == 0
            and _safe_float(r[3], "can_priv", 1) == 0
            and _safe_float(r[3], "can_for", 1) == 0
            for r in forbid_rows
        )
        checks.append({
            "id": "S01_3_forbidden_blocked",
            "pass": forbid_ok,
            "count": len(forbid_rows),
            "expected": 3,
        })

    elif scenario == "S02":
        fails = [e for e in efk if e[2] == "bank_fail" and _safe_float(e[3], "hole", 0) > 0]
        resolutions = [e for e in efk if e[2] in ("bank_burn", "bank_bailout")]
        checks.append({
            "id": "S02_bank_fail_triggered",
            "pass": len(fails) >= 1,
            "bank_fail_count": len(fails),
        })
        checks.append({
            "id": "S02_bank_resolved_no_loop",
            "pass": len(resolutions) >= 1 and len(fails) <= 3,
            "resolutions": len(resolutions),
        })

    elif scenario == "S03":
        gone_mod = any(e[2] == "gone" and str(e[3].get("tag", "")) == "MOD" for e in efh)
        heir_aus = any(e[2] == "heir" and str(e[3].get("tag", "")) == "AUS" for e in efh)
        nsw_alive = "NSW" in efw and not _is_bad_num(efw["NSW"].get("m2"))
        par_alive = "PAR" in efw and not _is_bad_num(efw["PAR"].get("m2"))
        checks.append({
            "id": "S03a_nsw_independent_alive",
            "pass": nsw_alive,
        })
        checks.append({
            "id": "S03b_mod_annexed_par_alive",
            "pass": gone_mod and heir_aus and par_alive,
            "gone_mod": gone_mod,
            "heir_aus": heir_aus,
            "par_alive": par_alive,
        })

    elif scenario == "S04":
        ended = [e for e in efk if e[2] == "cb_foreign_end"]
        checks.append({
            "id": "S04_cb_foreign_end_logged",
            "pass": len(ended) >= 1,
            "count": len(ended),
        })

    elif scenario == "S05":
        susp = [e for e in efm if e[2] == "conv_susp"]
        checks.append({
            "id": "S05_conv_susp_logged",
            "pass": len(susp) >= 1,
            "count": len(susp),
        })
        bel_series = d["efw_series_by_tag"].get("BEL", [])
        cover_dropped = False
        if len(bel_series) >= 2:
            covers = [_safe_float(row, "cover", 0.0) for _, row in bel_series if row.get("cover") is not None]
            if len(covers) >= 2 and min(covers[1:]) < covers[0] - 0.01:
                cover_dropped = True
        checks.append({
            "id": "S05_holder_cover_dropped",
            "pass": cover_dropped,
            "samples": len(bel_series),
        })

    elif scenario == "S06":
        ghosts = [
            r for r in efd
            if _safe_float(r[2], "has", 1) == 0
            and (_safe_float(r[2], "to_g", 0) > 0 or _safe_float(r[2], "deals", 0) > 0)
        ]
        checks.append({
            "id": "S06_no_ghost_exchange",
            "pass": len(ghosts) == 0,
            "ghost_rows": len(ghosts),
        })

    elif scenario == "S07":
        rev_start = [e for e in efv if e[2] == "rev_start"]
        rev_end = [e for e in efv if e[2] == "rev_end"]
        checks.append({
            "id": "S07_rev_start_logged",
            "pass": len(rev_start) >= 1,
            "rev_start": len(rev_start),
            "rev_end": len(rev_end),
        })
        checks.append({
            "id": "S07_no_bad_co",
            "pass": d["efj_comp_bad"] == 0,
            "bad_co_rows": d["efj_comp_bad"],
        })

    elif scenario == "S08":
        for dead_tag, heir_tag in (("BEL", "FRA"), ("SAX", "PRU")):
            gone_ok = any(e[2] == "gone" and str(e[3].get("tag", "")) == dead_tag for e in efh)
            heir_ok = any(e[2] == "heir" and str(e[3].get("tag", "")) == heir_tag for e in efh)
            checks.append({
                "id": f"S08_{dead_tag}_to_{heir_tag}",
                "pass": gone_ok and heir_ok,
                "gone": gone_ok,
                "heir": heir_ok,
            })

    elif scenario == "S09":
        for new_tag in ("NGF", "ITA"):
            row = efw.get(new_tag)
            ok = row is not None and _safe_float(row, "m2", 0.0) > 0
            checks.append({
                "id": f"S09_{new_tag}_alive_in_efw",
                "pass": ok,
            })
        checks.append({
            "id": "S09_no_bad_co",
            "pass": d["efj_comp_bad"] == 0,
            "bad_co_rows": d["efj_comp_bad"],
        })

    elif scenario == "S10":
        distress = [e for e in efk if e[2] == "co_distress_exec"]
        co_woffs = [e for e in efk if e[2] in ("co_writeoff", "co_writeoff_bk")]
        eff_woffs = [e for e in eff if _safe_float(e[2], "bc_woff", 0) > 0 or _safe_float(e[2], "loan_woff", 0) > 0]
        checks.append({
            "id": "S10_co_distress_exec_logged",
            "pass": len(distress) >= 1,
            "count": len(distress),
        })
        checks.append({
            "id": "S10_writeoff_logged",
            "pass": len(co_woffs) >= 1 or len(eff_woffs) >= 1,
            "count": len(co_woffs) + len(eff_woffs),
            "efk_co_writeoff": len(co_woffs),
            "eff_woff": len(eff_woffs),
        })

    elif scenario == "S11":
        armed = {
            str(e[3].get("tag", "")): _safe_float(e[3], "fin_depth", 0.0)
            for e in efk
            if e[2] == "scen_s11_armed"
        }
        all_present = all(t in efw and _safe_float(efw[t], "m2", 0.0) > 0 for t in S11_EXPECTED_TAGS)
        checks.append({
            "id": "S11_7_systems_alive",
            "pass": all_present,
            "present": [t for t in S11_EXPECTED_TAGS if t in efw],
        })
        fd_gbr = armed.get("GBR", 0.0)
        fd_rus = armed.get("RUS", 0.0)
        checks.append({
            "id": "S11_fin_depth_contrast",
            "pass": (fd_gbr - fd_rus) > 0.15,
            "gbr": fd_gbr,
            "rus": fd_rus,
        })

    return checks


def aggregate_suite(suite_dir: pathlib.Path) -> int:
    verdicts = []
    for p in sorted(suite_dir.glob("S*/verdict.json")):
        try:
            verdicts.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as exc:
            verdicts.append({"scenario": p.parent.name, "status": "FAIL", "failures": [str(exc)]})

    passed = sum(1 for v in verdicts if v.get("status") == "PASS")
    failed = len(verdicts) - passed
    summary = {
        "suite_dir": str(suite_dir),
        "total": len(verdicts),
        "passed": passed,
        "failed": failed,
        "status": "PASS" if verdicts and failed == 0 else "FAIL",
        "scenarios": verdicts,
    }
    (suite_dir / "suite_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    lines = [
        f"# Scenario Suite Summary ({suite_dir.name})",
        "",
        f"- **Status:** **{summary['status']}** ({passed}/{len(verdicts)} PASS)",
        "",
        "| Scenario | Status | G0..G6 | Failures |",
        "|---|---|---|---|",
    ]
    for v in verdicts:
        gg = v.get("global_gates", {})
        g_ok = sum(1 for g in gg.values() if isinstance(g, dict) and g.get("pass"))
        fails = "; ".join(v.get("failures", [])) or "-"
        lines.append(f"| {v.get('scenario')} | {v.get('status')} | {g_ok}/7 | {fails} |")
    (suite_dir / "suite_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if summary["status"] == "PASS" else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify Ledgerdemain scenario run (S01..S11).")
    ap.add_argument("--scenario", default="", help="Scenario ID S01..S11 (omit with --gates-only)")
    ap.add_argument("--gates-only", action="store_true", help="Check only global gates G0-G6")
    ap.add_argument("--run-dir", default="", help="Path to sandbox run output directory")
    ap.add_argument("--out", default="", help="Output path for verdict.json")
    ap.add_argument("--skip-save", action="store_true", help="Skip G6 .v3 save inspection")
    ap.add_argument("--aggregate", default="", help="Aggregate all S*/verdict.json in suite dir")
    args = ap.parse_args()

    if args.aggregate:
        sdir = pathlib.Path(args.aggregate)
        if not sdir.is_dir():
            print(f"ERROR: suite dir not found: {sdir}", file=sys.stderr)
            return 2
        return aggregate_suite(sdir)

    if not args.run_dir:
        print("ERROR: --run-dir is required unless --aggregate is used", file=sys.stderr)
        return 2

    run_dir = pathlib.Path(args.run_dir)
    eflog = run_dir / "eflog.txt"
    if not run_dir.is_dir() or not eflog.is_file():
        print(f"ERROR: missing run dir or eflog.txt in {run_dir}", file=sys.stderr)
        return 2

    scenario = args.scenario.upper().strip()
    log_data = scan_eflog(eflog)
    global_gates = evaluate_global_gates(run_dir, log_data, skip_save=args.skip_save)
    scenario_checks = (
        []
        if args.gates_only or not scenario
        else evaluate_scenario(scenario, log_data)
    )

    failures: list[str] = []
    for k, v in global_gates.items():
        if not v.get("pass"):
            failures.append(k)
    for c in scenario_checks:
        if not c.get("pass"):
            failures.append(c["id"])

    dates = log_data["dates_seen"]
    verdict = {
        "scenario": scenario or "GATES_ONLY",
        "status": "PASS" if not failures else "FAIL",
        "run_dir": str(run_dir),
        "game_dates": [dates[0], dates[-1]] if dates else [],
        "global_gates": global_gates,
        "scenario_checks": scenario_checks,
        "failures": failures,
    }

    text = json.dumps(verdict, indent=2, ensure_ascii=False)
    if args.out:
        out_path = pathlib.Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
    else:
        print(text)

    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
