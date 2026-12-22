#!/usr/bin/env python3
"""Fast streaming Victoria 3 (.v3) save extractor for Ledgerdemain audit reports.

Zero in-game CPU overhead: extracts ownership matrices, construction queues,
4 SME sectors (e1..e4), 4 population classes (U/M/L/P), active laws, acquired
technologies, companies, and fund containers directly from plain-text or
ZIP-compressed .v3 saves.

Natively mod-compatible (ADR-0346): resolves building_group hierarchies and
social_classes strata from the active game/mod directories without hardcoded
building lists (beyond the base ownership pillars: financial_district,
manor_house, company_headquarter / company_regional_headquarter).

CLI usage:
    py tools/ld_save_extract.py <save.v3 | saves_dir> [-o out.json]
        [--game-dir PATH] [--mod-dir PATH ...]

Library usage (from tools/ld_run_report.py):
    from ld_save_extract import extract_save, extract_saves, load_playset_defs
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import statistics
import sys
import time
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Iterator

SCHEMA_VERSION = "ld_save_slice.v1"

# Base ownership pillars (ADR-0346: only these + companies/building_group lookup)
PILLAR_FD = "building_financial_district"
PILLAR_MH = "building_manor_house"
PILLAR_COMPANY_HQS = frozenset({
    "building_company_headquarter",
    "building_company_regional_headquarter",
})
COMPANY_HQ_GROUPS = frozenset({
    "bg_company_headquarters",
    "bg_company_regional_headquarters",
})

# 4 universal SME sector parent groups (matches ld_money_model.txt / ADR-0346)
SECTOR_E1_GROUPS = frozenset({"bg_extraction", "bg_mining"})
SECTOR_E2_GROUPS = frozenset({"bg_agriculture", "bg_ranching", "bg_plantations"})
SECTOR_E3_GROUPS = frozenset({"bg_manufacturing"})
SECTOR_E4_GROUPS = frozenset({
    "bg_private_infrastructure",
    "bg_trade",
    "bg_power",
    "bg_infrastructure",
})

# Key modernization technologies tracked in summary (ADR-0346 ladder + finance)
KEY_TECHNOLOGIES = (
    "stock_exchange",
    "corporate_charters",
    "joint_stock_companies",
    "mutual_funds",
    "investment_banks",
    "modern_financial_instruments",
    "postal_savings",
    "banking",
    "central_banking",
    "currency_standards",
    "international_exchange_standards",
    "railways",
    "metalique_standard",
    "monetary_policy_tools",
    "financial_center",
    "private_liquidity_provision",
    "debt_currency_exchange_regime",
    "gold_exchange_standard",
    "corporate_management",
    "central_planning",
    "macroeconomics",
    "bessemer_process",
    "electric_telegraph",
)
KEY_TECH_SET = frozenset(KEY_TECHNOLOGIES)

# Key law groups/prefixes for focused institutional summary
KEY_ECONOMIC_LAWS = frozenset({
    "law_traditionalism",
    "law_agrarianism",
    "law_interventionism",
    "law_laissez_faire",
    "law_command_economy",
    "law_cooperative_ownership",
    "law_industry_banned",
    "law_extraction_economy",
})
KEY_LAND_LAWS = frozenset({
    "law_serfdom",
    "law_tenant_farmers",
    "law_homesteading",
    "law_commercialized_agriculture",
    "law_collectivized_agriculture",
    "law_peasant_proprietorship",
})
KEY_MONETARY_LAWS = frozenset({
    "law_gold_standard",
    "law_silver_standard",
    "law_bimetallism_standard",
    "law_gold_exchange_standard",
    "law_silver_exchange_standard",
    "law_bimetallism_exchange_standard",
    "law_external_exchange_standard",
    "law_fiat_standard",
    "law_free_banking",
    "law_no_central_bank",
    "law_ld_cb_none",
    "law_ld_cb_private",
    "law_ld_cb_state",
    "law_ld_cb_foreign",
    "ld_cb_none",
    "ld_cb_private",
    "ld_cb_state",
    "ld_cb_foreign",
})

# Fallback vanilla default_social_hierarchy strata (used only if game_dir unavailable)
FALLBACK_POP_STRATA: dict[str, str] = {
    "aristocrats": "upper",
    "capitalists": "upper",
    "academics": "middle",
    "bureaucrats": "middle",
    "clergymen": "middle",
    "engineers": "middle",
    "farmers": "middle",
    "officers": "middle",
    "shopkeepers": "middle",
    "clerks": "lower",
    "laborers": "lower",
    "machinists": "lower",
    "peasants": "lower",
    "slaves": "lower",
    "soldiers": "lower",
}

# Country variables of interest from Ledgerdemain (scaled by 1/100000 when type=value)
COUNTRY_VAR_NAMES = frozenset({
    "zz_ef_sec_lv_1",
    "zz_ef_sec_lv_2",
    "zz_ef_sec_lv_3",
    "zz_ef_sec_lv_4",
    "zz_ef_sec_px_e1",
    "zz_ef_sec_px_e2",
    "zz_ef_sec_px_e3",
    "zz_ef_sec_px_e4",
    "zz_ef_sec_np_y",
    "zz_ef_sec_cap_rate",
    "zz_ef_sec_listed",
    "zz_ef_sec_inc",
    "zz_ef_fd_lv",
    "zz_ef_fd_pub",
    "zz_ef_cl_u",
    "zz_ef_cl_m",
    "zz_ef_cl_l",
    "zz_ef_cl_p",
})

# Fund container scalar variables of interest
FUND_VAR_NAMES = frozenset({
    "zz_ef_style",
    "zz_ef_kind",
    "zz_ef_risk",
    "zz_ef_home",
    "zz_ef_owner_country",
    "zz_ef_controller",
    "zz_ef_lender",
    "zz_ef_nav",
    "zz_ef_cash",
    "zz_ef_bank_units",
    "zz_ef_pop_units",
    "zz_ef_equity",
    "zz_ef_debt",
    "zz_ef_target_debt",
    "zz_ef_bought",
    "zz_ef_sold",
    "zz_ef_rate",
    "zz_ef_qty",
    "zz_ef_writeoff",
    "zz_ef_unit_loss",
    "zz_ef_rq_tot_fd_b",
    "zz_ef_rq_tot_fd_m",
    "zz_ef_rq_tot_fd_e1",
    "zz_ef_rq_tot_fd_e2",
    "zz_ef_rq_tot_fd_e3",
    "zz_ef_rq_tot_fd_e4",
})

# Company scalar variables of interest
COMPANY_VAR_NAMES = frozenset({
    "zz_ef_co_lv",
    "zz_ef_co_np_y",
    "zz_ef_co_acc",
    "zz_ef_co_debt",
})

TARGET_SECTIONS = frozenset({
    b"meta_data",
    b"pops",
    b"country_manager",
    b"states",
    b"laws",
    b"technology",
    b"building_manager",
    b"building_ownership_manager",
    b"companies",
    b"script_container_manager",
})

INT64_SIGN_BIT = 1 << 63
UINT64_MOD = 1 << 64
PDX_FIXED_SCALE = 100000.0


def decode_pdx_fixed(raw_identity: int) -> float:
    """Decode Victoria 3 fixed-point variable identity (signed int64 / 100000)."""
    if raw_identity >= INT64_SIGN_BIT:
        raw_identity -= UINT64_MOD
    return raw_identity / PDX_FIXED_SCALE


def _brace_delta(line: bytes) -> int:
    """Fast brace delta for a single line, respecting quoted strings when present."""
    if b'"' not in line:
        return line.count(b"{") - line.count(b"}")
    in_q = False
    esc = False
    delta = 0
    for ch in line:
        if esc:
            esc = False
            continue
        if ch == 92 and in_q:  # '\\'
            esc = True
        elif ch == 34:  # '"'
            in_q = not in_q
        elif not in_q:
            if ch == 123:  # '{'
                delta += 1
            elif ch == 125:  # '}'
                delta -= 1
    return delta


def _strip_quotes(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return s[1:-1]
    return s


def _round_num(v: float | None, ndigits: int = 4) -> float | None:
    if v is None:
        return None
    return round(v, ndigits)


# ---------------------------------------------------------------------------
# Playset definitions loader (ADR-0346 native mod compatibility)
# ---------------------------------------------------------------------------


@dataclass
class PlaysetDefs:
    """Building group hierarchy, building -> group map, and pop strata map."""

    group_parent: dict[str, str] = field(default_factory=dict)
    group_subsistence: set[str] = field(default_factory=set)
    railway_types: set[str] = field(default_factory=set)
    building_group: dict[str, str] = field(default_factory=dict)
    pop_strata: dict[str, str] = field(default_factory=lambda: dict(FALLBACK_POP_STRATA))
    sources: list[str] = field(default_factory=list)
    _sector_cache: dict[str, str] = field(default_factory=dict)
    _company_hq_cache: dict[str, bool] = field(default_factory=dict)

    def group_ancestors(self, group: str) -> set[str]:
        seen: set[str] = set()
        cur = group
        while cur and cur not in seen:
            seen.add(cur)
            cur = self.group_parent.get(cur, "")
        return seen

    def is_company_hq_type(self, btype: str) -> bool:
        cached = self._company_hq_cache.get(btype)
        if cached is not None:
            return cached
        if btype in PILLAR_COMPANY_HQS or btype.startswith(("building_company_", "building_regional_company_")):
            res = True
        else:
            bg = self.building_group.get(btype, "")
            res = bool(bg and (self.group_ancestors(bg) & COMPANY_HQ_GROUPS))
        self._company_hq_cache[btype] = res
        return res

    def classify_building_sector(self, btype: str) -> str:
        """Return e1..e4, subsistence, owner_buildings, other, or unknown."""
        cached = self._sector_cache.get(btype)
        if cached is not None:
            return cached
        bg = self.building_group.get(btype)
        if not bg:
            # Check base pillars even if game_dir wasn't loaded
            if btype in (PILLAR_FD, PILLAR_MH) or btype in PILLAR_COMPANY_HQS or btype.startswith(("building_company_", "building_regional_company_")):
                res = "owner_buildings"
            else:
                res = "unknown"
            self._sector_cache[btype] = res
            return res

        anc = self.group_ancestors(bg)
        if anc & self.group_subsistence:
            res = "subsistence"
        elif "bg_owner_buildings" in anc or (anc & COMPANY_HQ_GROUPS):
            res = "owner_buildings"
        elif anc & SECTOR_E1_GROUPS:
            res = "e1"
        elif anc & SECTOR_E2_GROUPS:
            res = "e2"
        elif anc & SECTOR_E3_GROUPS:
            res = "e3"
        elif anc & SECTOR_E4_GROUPS:
            res = "e4"
        else:
            res = "other"
        self._sector_cache[btype] = res
        return res

    def classify_pop_class(self, pop_type: str) -> str:
        """Return P (peasants first), U, M, L, or unknown."""
        if pop_type == "peasants":
            return "P"
        st = self.pop_strata.get(pop_type)
        if st == "upper":
            return "U"
        if st == "middle":
            return "M"
        if st == "lower":
            return "L"
        return "unknown"


_RX_TOP_BLOCK = re.compile(r"^([A-Za-z0-9_.:-]+)\s*=\s*\{")
_RX_KV_SIMPLE = re.compile(r"^\s*([A-Za-z0-9_]+)\s*=\s*([^\s#{}]+)")


def _strip_pdx_comment(line: str) -> str:
    if "#" not in line:
        return line
    in_q = False
    for i, ch in enumerate(line):
        if ch == '"':
            in_q = not in_q
        elif ch == "#" and not in_q:
            return line[:i]
    return line


def _parse_common_blocks(path: Path) -> Iterator[tuple[str, list[str]]]:
    """Yield (top_key, inner_lines) for top-level blocks in a Paradox .txt file."""
    try:
        text = path.read_text("utf-8-sig", errors="replace")
    except OSError:
        return
    cur_key: str | None = None
    cur_lines: list[str] = []
    depth = 0
    for raw in text.splitlines():
        line = _strip_pdx_comment(raw)
        if not line.strip():
            continue
        if depth == 0:
            m = _RX_TOP_BLOCK.match(line.lstrip())
            if m:
                cur_key = m.group(1)
                cur_lines = []
                d = line.count("{") - line.count("}")
                depth = d
                if depth <= 0:
                    yield cur_key, cur_lines
                    cur_key = None
                    depth = 0
        else:
            cur_lines.append(line)
            depth += line.count("{") - line.count("}")
            if depth <= 0:
                if cur_key is not None:
                    yield cur_key, cur_lines
                cur_key = None
                depth = 0


def load_playset_defs(
    game_dir: str | Path | None = None,
    mod_dirs: list[str | Path] | None = None,
) -> PlaysetDefs:
    """Load building_groups, buildings, and social_classes from vanilla + mods."""
    defs = PlaysetDefs()
    roots: list[Path] = []

    script_dir = Path(__file__).resolve().parent
    fork_root = script_dir.parent
    workspace_root = fork_root.parent

    if game_dir is not None:
        roots.append(Path(game_dir))
    else:
        default_vanilla = workspace_root / "vic3_mods_out" / ".vanillaVIC3"
        if default_vanilla.is_dir():
            roots.append(default_vanilla)

    if mod_dirs:
        roots.extend(Path(p) for p in mod_dirs)
    else:
        if (fork_root / "common").is_dir():
            roots.append(fork_root)

    for root in roots:
        common = root / "common"
        if not common.is_dir():
            continue
        defs.sources.append(str(root))

        # 1. building_groups
        bg_dir = common / "building_groups"
        if bg_dir.is_dir():
            for fp in sorted(bg_dir.glob("*.txt")):
                for key, lines in _parse_common_blocks(fp):
                    for ln in lines:
                        m = _RX_KV_SIMPLE.match(ln)
                        if not m:
                            continue
                        k, v = m.group(1), _strip_quotes(m.group(2))
                        if k == "parent_group":
                            defs.group_parent[key] = v
                        elif k == "is_subsistence" and v == "yes":
                            defs.group_subsistence.add(key)

        # 2. buildings
        b_dir = common / "buildings"
        if b_dir.is_dir():
            for fp in sorted(b_dir.glob("*.txt")):
                for key, lines in _parse_common_blocks(fp):
                    # Handle REPLACE:building_foo or INJECT:building_foo prefixes
                    clean_key = key.split(":", 1)[-1]
                    if re.search(r"\bunlocking_technologies\s*=\s*\{[^}]*\brailways\b", "\n".join(lines)):
                        defs.railway_types.add(clean_key)
                    elif not key.startswith("INJECT:"):
                        defs.railway_types.discard(clean_key)
                    for ln in lines:
                        m = _RX_KV_SIMPLE.match(ln)
                        if m and m.group(1) == "building_group":
                            defs.building_group[clean_key] = _strip_quotes(m.group(2))
                            break

        # 3. social_classes (default_social_hierarchy)
        sc_dir = common / "social_classes"
        if sc_dir.is_dir():
            for fp in sorted(sc_dir.glob("*.txt")):
                for _key, lines in _parse_common_blocks(fp):
                    hierarchy = ""
                    strata = ""
                    in_profs = False
                    profs: list[str] = []
                    for ln in lines:
                        s = ln.strip()
                        if in_profs:
                            if "}" in s:
                                before = s.split("}", 1)[0]
                                profs.extend(before.split())
                                in_profs = False
                            else:
                                profs.extend(s.split())
                            continue
                        m = _RX_KV_SIMPLE.match(ln)
                        if m:
                            k, v = m.group(1), _strip_quotes(m.group(2))
                            if k == "social_hierarchy":
                                hierarchy = v
                            elif k == "strata":
                                strata = v
                        elif s.startswith("allowed_professions"):
                            if "{" in s:
                                after = s.split("{", 1)[1]
                                if "}" in after:
                                    profs.extend(after.split("}", 1)[0].split())
                                else:
                                    profs.extend(after.split())
                                    in_profs = True
                    if hierarchy == "default_social_hierarchy" and strata in ("upper", "middle", "lower"):
                        for p in profs:
                            defs.pop_strata[_strip_quotes(p)] = strata

    return defs


# ---------------------------------------------------------------------------
# Lightweight PDX block parser (used only on small subblocks like queues)
# ---------------------------------------------------------------------------

_RX_TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[{}]|=|[^\s{}=]+')


def _parse_pdx_block(text: str) -> Any:
    """Parse a small PDX script block into nested dicts/lists/strings."""
    tokens = _RX_TOKEN.findall(text)
    pos = 0
    n = len(tokens)

    def parse_value() -> Any:
        nonlocal pos
        tok = tokens[pos]
        pos += 1
        if tok == "{":
            return parse_brace()
        return _strip_quotes(tok)

    def parse_brace() -> Any:
        nonlocal pos
        items_dict: dict[str, Any] = {}
        items_list: list[Any] = []
        is_dict = False
        while pos < n:
            tok = tokens[pos]
            if tok == "}":
                pos += 1
                break
            if pos + 1 < n and tokens[pos + 1] == "=":
                is_dict = True
                key = _strip_quotes(tok)
                pos += 2
                if pos >= n:
                    break
                val = parse_value()
                if key in items_dict:
                    prev = items_dict[key]
                    if isinstance(prev, list):
                        prev.append(val)
                    else:
                        items_dict[key] = [prev, val]
                else:
                    items_dict[key] = val
            else:
                val = parse_value()
                items_list.append(val)
        if is_dict and not items_list:
            return items_dict
        if items_list and not is_dict:
            return items_list
        if is_dict and items_list:
            items_dict["_list"] = items_list
            return items_dict
        return {}

    return parse_brace()


# ---------------------------------------------------------------------------
# Save stream opener (plain text or ZIP-compressed .v3)
# ---------------------------------------------------------------------------


def _open_save_stream(path: Path) -> tuple[BinaryIO, bool, zipfile.ZipFile | None, list[str]]:
    """Open .v3 save as a binary line stream. Supports plain-text and ZIP saves."""
    diags: list[str] = []
    with open(path, "rb") as probe:
        head = probe.read(64)

    # ZIP save (standard compressed Victoria 3 save)
    if head.startswith(b"PK\x03\x04"):
        zf = zipfile.ZipFile(path, "r")
        names = zf.namelist()
        if "gamestate" not in names:
            zf.close()
            raise ValueError(f"ZIP save missing 'gamestate' entry (entries: {names[:5]})")
        stream = zf.open("gamestate", "r")
        return stream, True, zf, diags

    # Plain-text save with SAV0100... header (or direct meta_data={)
    if head.startswith(b"SAV"):
        # Check if binary-encoded Ironman/compressed save: SAV0101 / SAV0102 vs text SAV0100
        # Text saves have readable 'meta_data={' near the start
        with open(path, "rb") as probe2:
            sample = probe2.read(2048)
        if b"meta_data={" not in sample and b"PK\x03\x04" in sample:
            # Embedded ZIP after SAV header (standard Vic3 compressed save format!)
            zip_off = sample.index(b"PK\x03\x04")
            raw_f = open(path, "rb")
            raw_f.seek(zip_off)
            # Read zip from offset via BytesIO? No, zipfile can read from seekable file
            # if we wrap with a sub-stream, or zipfile.ZipFile handles prepended headers natively!
            raw_f.close()
            zf = zipfile.ZipFile(path, "r")
            if "gamestate" in zf.namelist():
                stream = zf.open("gamestate", "r")
                return stream, True, zf, diags
            zf.close()
            raise ValueError("Embedded ZIP save missing 'gamestate' entry")
        if b"meta_data={" not in sample:
            raise ValueError("Binary or unsupported .v3 save format (meta_data={ not found)")
        return open(path, "rb"), False, None, diags

    # Direct text without SAV header (e.g. extracted gamestate)
    if b"meta_data={" in head:
        diags.append("no_sav_header_direct_gamestate")
        return open(path, "rb"), False, None, diags

    raise ValueError(f"Unrecognized .v3 save header: {head[:24]!r}")


# ---------------------------------------------------------------------------
# Streaming section parsers
# ---------------------------------------------------------------------------


def _parse_meta_data(stream: BinaryIO) -> dict[str, Any]:
    meta: dict[str, Any] = {"mods": []}
    depth = 1
    for line in stream:
        d = _brace_delta(line)
        s = line.strip()
        if depth == 1:
            if s.startswith(b"version="):
                meta["game_version"] = _strip_quotes(s[8:].decode("utf-8", "replace"))
            elif s.startswith(b"save_game_version="):
                try:
                    meta["save_game_version"] = int(s[18:])
                except ValueError:
                    pass
            elif s.startswith(b"game_date="):
                meta["game_date"] = _strip_quotes(s[10:].decode("utf-8", "replace"))
            elif s.startswith(b"mods={"):
                txt = s.decode("utf-8", "replace")
                meta["mods"] = re.findall(r'"([^"]+)"', txt)
        depth += d
        if depth <= 0:
            break
    return meta


def _parse_states(stream: BinaryIO) -> dict[int, int]:
    """Return {state_id: country_id} from states={ database={ ... } }."""
    state_country: dict[int, int] = {}
    depth = 1
    cur_state: int | None = None
    for line in stream:
        d = _brace_delta(line)
        if depth == 2:
            # Entry start: "123={" or "123=none"
            if line[0:1].isdigit():
                eq = line.find(b"=")
                if eq > 0 and line[eq + 1:eq + 2] == b"{":
                    cur_state = int(line[:eq])
                else:
                    cur_state = None
        elif depth == 3 and cur_state is not None:
            if line.startswith(b"\tcountry="):
                try:
                    state_country[cur_state] = int(line[9:].strip())
                except ValueError:
                    pass
        depth += d
        if depth <= 2:
            cur_state = None
        if depth <= 0:
            break
    return state_country


def _parse_pops(
    stream: BinaryIO,
    defs: PlaysetDefs,
    state_country: dict[int, int] | None = None,
) -> dict[int, dict[str, list[Any]]]:
    """Stream pops section; aggregate by (state_id, class_key) first to save memory.

    Returns {state_id: {cls: [pop_count, workforce, dependents, literate,
                               wealth_sum, sol_sum, wealth_hist_dict]}}.
    Note: pops appears BEFORE states in Vic3 saves, so we aggregate by state_id
    (only ~1,200 states!) and map state_id -> country_id once states is parsed.
    """
    # state_id -> cls -> [pop_count, workforce, dependents, literate, wealth_sum, sol_sum, Counter]
    by_state: dict[int, dict[str, list[Any]]] = {}
    depth = 1
    in_pop = False
    p_type = ""
    p_wf = 0
    p_dep = 0
    p_loc = -1
    p_lit = 0
    p_wealth = 0
    p_sol = 0

    for line in stream:
        d = _brace_delta(line)
        if depth == 2:
            if line[0:1].isdigit():
                eq = line.find(b"=")
                if eq > 0 and line[eq + 1:eq + 2] == b"{":
                    in_pop = True
                    p_type = ""
                    p_wf = 0
                    p_dep = 0
                    p_loc = -1
                    p_lit = 0
                    p_wealth = 0
                    p_sol = 0
        elif depth == 3 and in_pop:
            if line.startswith(b"\ttype="):
                p_type = line[6:].strip().decode("utf-8", "replace").strip('"')
            elif line.startswith(b"\tworkforce="):
                try:
                    p_wf = int(line[11:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tdependents="):
                try:
                    p_dep = int(line[12:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tlocation="):
                try:
                    p_loc = int(line[10:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tnum_literate="):
                try:
                    p_lit = int(line[14:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\twealth="):
                try:
                    p_wealth = int(line[8:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tprevious_quality_of_life="):
                try:
                    p_sol = int(line[26:].strip())
                except ValueError:
                    pass

        depth += d
        if depth == 2 and in_pop:
            in_pop = False
            pop_tot = p_wf + p_dep
            if pop_tot > 0 and p_loc >= 0:
                cls = defs.classify_pop_class(p_type)
                st_map = by_state.get(p_loc)
                if st_map is None:
                    st_map = {}
                    by_state[p_loc] = st_map
                acc = st_map.get(cls)
                if acc is None:
                    acc = [0, 0, 0, 0, 0, 0, defaultdict(int)]
                    st_map[cls] = acc
                acc[0] += pop_tot
                acc[1] += p_wf
                acc[2] += p_dep
                acc[3] += p_lit
                acc[4] += p_wealth * pop_tot
                acc[5] += p_sol * pop_tot
                acc[6][p_wealth] += pop_tot
        if depth <= 0:
            break

    return by_state


def _parse_country_manager(stream: BinaryIO) -> dict[int, dict[str, Any]]:
    """Stream country_manager for tags, GDP, queues, and Ledgerdemain variables."""
    countries: dict[int, dict[str, Any]] = {}
    depth = 1
    cur_cid: int | None = None
    cur: dict[str, Any] = {}

    # Subblock state
    sub_mode: str | None = None  # 'gdp' | 'private_queue' | 'government_queue' | 'variables'
    sub_start_depth = 0
    buf: list[bytes] = []

    # Fast variable parsing inside variables={ ... }
    var_flag: str | None = None
    var_type: str | None = None
    var_ident: int | None = None
    in_var_list = False
    list_name: str | None = None
    list_item_type: str | None = None

    for line in stream:
        d = _brace_delta(line)

        if depth == 2:
            if line[0:1].isdigit():
                eq = line.find(b"=")
                if eq > 0 and line[eq + 1:eq + 2] == b"{":
                    cur_cid = int(line[:eq])
                    cur = {
                        "id": cur_cid,
                        "tag": "",
                        "country_type": "",
                        "gdp": None,
                        "private_queue": [],
                        "government_queue": [],
                        "vars": {},
                        "fund_ids": [],
                    }
                    countries[cur_cid] = cur
                    sub_mode = None
        elif cur_cid is not None:
            if sub_mode is None and depth == 3:
                if line.startswith(b"\tdefinition="):
                    cur["tag"] = _strip_quotes(line[12:].decode("utf-8", "replace"))
                elif line.startswith(b"\tcountry_type="):
                    cur["country_type"] = _strip_quotes(line[14:].decode("utf-8", "replace"))
                elif line.startswith(b"\tgdp={"):
                    sub_mode = "gdp"
                    sub_start_depth = 3
                elif line.startswith(b"\tprivate_queue={"):
                    sub_mode = "private_queue"
                    sub_start_depth = 3
                    buf = []
                elif line.startswith(b"\tgovernment_queue={"):
                    sub_mode = "government_queue"
                    sub_start_depth = 3
                    buf = []
                elif line.startswith(b"\tvariables={"):
                    sub_mode = "variables"
                    sub_start_depth = 3
                    var_flag = None
                    var_type = None
                    var_ident = None
                    in_var_list = False
                    list_name = None
                    list_item_type = None
            elif sub_mode == "gdp":
                # Look for values={ ... } inside channels={ 0={ ... } }
                if b"values={" in line:
                    idx = line.find(b"values={")
                    end = line.find(b"}", idx)
                    seg = line[idx + 8:end] if end > idx else line[idx + 8:]
                    parts = seg.split()
                    if parts:
                        try:
                            cur["gdp"] = float(parts[-1])
                        except ValueError:
                            pass
            elif sub_mode in ("private_queue", "government_queue"):
                buf.append(line)
            elif sub_mode == "variables":
                s = line.strip()
                if s.startswith(b"list={"):
                    in_var_list = True
                    list_name = None
                    list_item_type = None
                elif not in_var_list:
                    if s.startswith(b"flag="):
                        fl = s[5:].decode("utf-8", "replace").strip('"')
                        if fl in COUNTRY_VAR_NAMES:
                            var_flag = fl
                            var_type = None
                            var_ident = None
                        else:
                            var_flag = None
                    elif var_flag is not None:
                        if s.startswith(b"type="):
                            var_type = s[5:].decode("utf-8", "replace").strip('"')
                        elif s.startswith(b"identity="):
                            try:
                                var_ident = int(s[9:])
                            except ValueError:
                                var_ident = None
                        elif s == b"}" and var_type is not None:
                            if var_type == "value":
                                cur["vars"][var_flag] = (
                                    decode_pdx_fixed(var_ident) if var_ident is not None else 0.0
                                )
                            var_flag = None
                            var_type = None
                            var_ident = None
                else:
                    # Inside variables.list={ ... }: look for name="zz_ef_funds"
                    if s.startswith(b'name="'):
                        nm = s[6:].rstrip(b'"').decode("utf-8", "replace")
                        list_name = nm if nm == "zz_ef_funds" else None
                        list_item_type = None
                    elif list_name == "zz_ef_funds":
                        if s.startswith(b"type="):
                            list_item_type = s[5:].decode("utf-8", "replace").strip('"')
                        elif s.startswith(b"identity=") and list_item_type == "container":
                            try:
                                cur["fund_ids"].append(int(s[9:]))
                            except ValueError:
                                pass
                            # More container identities can follow in this list.
                            list_item_type = None

        depth += d
        if sub_mode is not None and depth <= sub_start_depth:
            if sub_mode in ("private_queue", "government_queue") and buf:
                raw_txt = b"".join(buf).decode("utf-8", "replace")
                parsed = _parse_pdx_block(raw_txt)
                elems = parsed.get("construction_elements", []) if isinstance(parsed, dict) else []
                if isinstance(elems, dict):
                    elems = [elems]
                cur[sub_mode] = [e for e in elems if isinstance(e, dict)]
                buf = []
            sub_mode = None
            in_var_list = False
        if depth <= 2:
            cur_cid = None
        if depth <= 0:
            break

    return countries


def _parse_laws(stream: BinaryIO) -> dict[int, list[tuple[str, str | None]]]:
    """Return {country_id: [(law_name, activation_date), ...]} for active=yes laws."""
    by_country: dict[int, list[tuple[str, str | None]]] = defaultdict(list)
    depth = 1
    in_rec = False
    law_name = ""
    cid = -1
    is_active = False
    act_date: str | None = None

    for line in stream:
        d = _brace_delta(line)
        if depth == 2:
            if line[0:1].isdigit():
                eq = line.find(b"=")
                if eq > 0 and line[eq + 1:eq + 2] == b"{":
                    in_rec = True
                    law_name = ""
                    cid = -1
                    is_active = False
                    act_date = None
        elif depth == 3 and in_rec:
            if line.startswith(b"\tlaw="):
                law_name = line[5:].strip().decode("utf-8", "replace").strip('"')
            elif line.startswith(b"\tcountry="):
                try:
                    cid = int(line[9:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tactive=yes"):
                is_active = True
            elif line.startswith(b"\tactivation_date="):
                act_date = line[17:].strip().decode("utf-8", "replace").strip('"')

        depth += d
        if depth == 2 and in_rec:
            in_rec = False
            if is_active and cid >= 0 and law_name:
                by_country[cid].append((law_name, act_date))
        if depth <= 0:
            break

    return by_country


def _parse_technology(stream: BinaryIO) -> dict[int, list[str]]:
    """Return {country_id: [acquired_tech, ...]} from technology section."""
    by_country: dict[int, list[str]] = {}
    depth = 1
    in_rec = False
    cid = -1
    acquired: list[str] = []
    in_acq_multi = False

    for line in stream:
        d = _brace_delta(line)
        if depth == 2:
            if line[0:1].isdigit():
                eq = line.find(b"=")
                if eq > 0 and line[eq + 1:eq + 2] == b"{":
                    in_rec = True
                    cid = -1
                    acquired = []
                    in_acq_multi = False
        elif in_rec:
            if in_acq_multi:
                end = line.find(b"}")
                seg = line[:end] if end >= 0 else line
                for tok in seg.split():
                    acquired.append(tok.decode("utf-8", "replace").strip('"'))
                if end >= 0:
                    in_acq_multi = False
            elif depth == 3:
                if line.startswith(b"\tcountry="):
                    try:
                        cid = int(line[9:].strip())
                    except ValueError:
                        pass
                elif line.startswith(b"\tacquired_technologies={"):
                    after = line[23:]
                    end = after.find(b"}")
                    seg = after[:end] if end >= 0 else after
                    for tok in seg.split():
                        acquired.append(tok.decode("utf-8", "replace").strip('"'))
                    if end < 0:
                        in_acq_multi = True

        depth += d
        if depth == 2 and in_rec:
            in_rec = False
            if cid >= 0:
                by_country[cid] = acquired
        if depth <= 0:
            break

    return by_country


def _parse_buildings(stream: BinaryIO) -> dict[int, dict[str, Any]]:
    """Stream building_manager for building type, state, levels, finances, PMs."""
    buildings: dict[int, dict[str, Any]] = {}
    depth = 1
    bid: int | None = None
    btype = ""
    levels = 0
    active = False
    state = -1
    cash = 0.0
    sales = 0.0
    cost = 0.0
    profit = 0.0
    divs = 0.0
    gov_divs = 0.0
    staffing = 0.0
    pms: list[str] = []

    for line in stream:
        d = _brace_delta(line)
        if depth == 2:
            if line[0:1].isdigit():
                eq = line.find(b"=")
                if eq > 0 and line[eq + 1:eq + 2] == b"{":
                    bid = int(line[:eq])
                    btype = ""
                    levels = 0
                    active = False
                    state = -1
                    cash = 0.0
                    sales = 0.0
                    cost = 0.0
                    profit = 0.0
                    divs = 0.0
                    gov_divs = 0.0
                    staffing = 0.0
                    pms = []
        elif depth == 3 and bid is not None:
            if line.startswith(b"\tbuilding="):
                btype = line[10:].strip().decode("utf-8", "replace").strip('"')
            elif line.startswith(b"\tlevels="):
                try:
                    levels = int(line[8:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tactive=yes"):
                active = True
            elif line.startswith(b"\tstate="):
                try:
                    state = int(line[7:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tcash_reserves="):
                try:
                    cash = float(line[15:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tgoods_sales="):
                try:
                    sales = float(line[13:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tgoods_cost="):
                try:
                    cost = float(line[12:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tprofit_after_reserves="):
                try:
                    profit = float(line[23:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tdividends="):
                try:
                    divs = float(line[11:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tgovernment_dividends="):
                try:
                    gov_divs = float(line[22:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tstaffing="):
                try:
                    staffing = float(line[10:].strip())
                except ValueError:
                    pass
            elif line.startswith(b"\tproduction_methods={"):
                txt = line.decode("utf-8", "replace")
                pms = re.findall(r'"([^"]+)"', txt)

        depth += d
        if depth == 2 and bid is not None:
            buildings[bid] = {
                "type": btype,
                "levels": levels,
                "active": active,
                "state": state,
                "cash": cash,
                "sales": sales,
                "cost": cost,
                "profit": profit,
                "divs": divs,
                "gov_divs": gov_divs,
                "staffing": staffing,
                "pms": pms,
            }
            bid = None
        if depth <= 0:
            break

    return buildings


def _parse_ownership(stream: BinaryIO) -> list[tuple[int, int, str, int, int, bool]]:
    """Return list of (target_building_id, levels, owner_kind, owner_id, ownership_id, privatization).

    owner_kind is 'country' or 'building'.
    """
    records: list[tuple[int, int, str, int, int, bool]] = []
    depth = 1
    in_rec = False
    target_b = -1
    levels = 0
    owner_kind = ""
    owner_id = -1

    for line in stream:
        d = _brace_delta(line)
        if depth == 2:
            if line[0:1].isdigit():
                eq = line.find(b"=")
                if eq > 0 and line[eq + 1:eq + 2] == b"{":
                    in_rec = True
                    rec_id = int(line[:eq])
                    privatization = False
                    target_b = -1
                    levels = 0
                    owner_kind = ""
                    owner_id = -1
        elif in_rec:
            if depth == 3:
                if line.strip() == b"privatization=yes":
                    privatization = True
                elif line.startswith(b"\tlevels="):
                    try:
                        levels = int(line[8:].strip())
                    except ValueError:
                        pass
                elif line.startswith(b"\tbuilding="):
                    try:
                        target_b = int(line[10:].strip())
                    except ValueError:
                        pass
            elif depth == 4:
                # Inside identity={ ... }
                if line.startswith(b"\t\tcountry="):
                    owner_kind = "country"
                    try:
                        owner_id = int(line[10:].strip())
                    except ValueError:
                        pass
                elif line.startswith(b"\t\tbuilding="):
                    owner_kind = "building"
                    try:
                        owner_id = int(line[11:].strip())
                    except ValueError:
                        pass

        depth += d
        if depth == 2 and in_rec:
            in_rec = False
            if target_b >= 0 and levels > 0:
                records.append((target_b, levels, owner_kind, owner_id, rec_id, privatization))
        if depth <= 0:
            break

    return records


def _parse_companies(stream: BinaryIO) -> list[dict[str, Any]]:
    """Stream companies section for country, HQ building ID, type, and mod vars."""
    companies: list[dict[str, Any]] = []
    depth = 1
    in_rec = False
    comp_id = -1
    cid = -1
    hq_b = -1
    ctype = ""
    cvars: dict[str, float] = {}
    var_flag: str | None = None
    var_type: str | None = None
    var_ident: int | None = None

    for line in stream:
        d = _brace_delta(line)
        if depth == 2:
            if line[0:1].isdigit():
                eq = line.find(b"=")
                if eq > 0 and line[eq + 1:eq + 2] == b"{":
                    in_rec = True
                    comp_id = int(line[:eq])
                    cid = -1
                    hq_b = -1
                    ctype = ""
                    cvars = {}
                    var_flag = None
                    var_type = None
                    var_ident = None
        elif in_rec:
            if depth == 3:
                if line.startswith(b"\tcountry="):
                    try:
                        cid = int(line[9:].strip())
                    except ValueError:
                        pass
                elif line.startswith(b"\tbuilding="):
                    try:
                        hq_b = int(line[10:].strip())
                    except ValueError:
                        pass
                elif line.startswith(b"\tcompany_type="):
                    ctype = line[14:].strip().decode("utf-8", "replace").strip('"')
            elif depth >= 5:
                s = line.strip()
                if s.startswith(b"flag="):
                    fl = s[5:].decode("utf-8", "replace").strip('"')
                    if fl in COMPANY_VAR_NAMES:
                        var_flag = fl
                        var_type = None
                        var_ident = None
                    else:
                        var_flag = None
                elif var_flag is not None:
                    if s.startswith(b"type="):
                        var_type = s[5:].decode("utf-8", "replace").strip('"')
                    elif s.startswith(b"identity="):
                        try:
                            var_ident = int(s[9:])
                        except ValueError:
                            var_ident = None
                    elif s == b"}" and var_type is not None:
                        if var_type == "value":
                            cvars[var_flag] = (
                                decode_pdx_fixed(var_ident) if var_ident is not None else 0.0
                            )
                        var_flag = None
                        var_type = None
                        var_ident = None

        depth += d
        if depth == 2 and in_rec:
            in_rec = False
            if cid >= 0:
                companies.append({
                    "id": comp_id,
                    "country": cid,
                    "building": hq_b,
                    "type": ctype,
                    "vars": cvars,
                })
        if depth <= 0:
            break

    return companies


def _parse_script_containers(
    stream: BinaryIO,
    fund_ids: set[int],
) -> dict[int, dict[str, Any]]:
    """Stream script_container_manager, extracting only referenced fund containers."""
    containers: dict[int, dict[str, Any]] = {}
    if not fund_ids:
        # Still consume section to leave stream aligned
        depth = 1
        for line in stream:
            depth += _brace_delta(line)
            if depth <= 0:
                break
        return containers

    depth = 1
    cur_id: int | None = None
    cur_vars: dict[str, Any] = {}
    var_flag: str | None = None
    var_type: str | None = None
    var_val: Any = None

    for line in stream:
        d = _brace_delta(line)
        if depth == 2:
            if line[0:1].isdigit():
                eq = line.find(b"=")
                if eq > 0 and line[eq + 1:eq + 2] == b"{":
                    cid = int(line[:eq])
                    if cid in fund_ids:
                        cur_id = cid
                        cur_vars = {}
                        var_flag = None
                        var_type = None
                        var_val = None
                    else:
                        cur_id = None
        elif cur_id is not None and depth >= 5:
            s = line.strip()
            if s.startswith(b"flag=") and var_flag is None:
                fl = s[5:].decode("utf-8", "replace").strip('"')
                if fl in FUND_VAR_NAMES:
                    var_flag = fl
                    var_type = None
                    var_val = None
            elif var_flag is not None:
                if s.startswith(b"type="):
                    var_type = s[5:].decode("utf-8", "replace").strip('"')
                elif s.startswith(b"flag=") and var_type == "flag":
                    var_val = s[5:].decode("utf-8", "replace").strip('"')
                elif s.startswith(b"identity="):
                    try:
                        var_val = int(s[9:])
                    except ValueError:
                        var_val = None
                elif s == b"}" and var_type is not None:
                    if var_type == "value":
                        cur_vars[var_flag] = (
                            decode_pdx_fixed(var_val) if isinstance(var_val, int) else 0.0
                        )
                    elif var_type == "flag":
                        cur_vars[var_flag] = var_val or ""
                    elif var_type in ("ctry", "container", "company"):
                        cur_vars[var_flag] = {"type": var_type, "id": var_val}
                    var_flag = None
                    var_type = None
                    var_val = None

        depth += d
        if depth == 2 and cur_id is not None:
            containers[cur_id] = cur_vars
            cur_id = None
        if depth <= 0:
            break

    return containers


# ---------------------------------------------------------------------------
# Aggregation helpers
# ---------------------------------------------------------------------------


def _weighted_median_from_hist(hist: dict[int, int]) -> float | None:
    total = sum(hist.values())
    if total <= 0:
        return None
    half = total / 2.0
    cum = 0
    for val in sorted(hist):
        cum += hist[val]
        if cum >= half:
            return float(val)
    return None


def _empty_owner_bucket() -> dict[str, int]:
    return {
        "manor_house": 0,
        "financial_district": 0,
        "company": 0,
        "state": 0,
        "self_owned": 0,
        "other_building": 0,
        "total": 0,
        "foreign_levels": 0,
    }


def _empty_sector_bucket() -> dict[str, Any]:
    return {
        "levels": 0,
        "active_levels": 0,
        "cash_reserves": 0.0,
        "goods_sales": 0.0,
        "goods_cost": 0.0,
        "profit_after_reserves": 0.0,
        "dividends": 0.0,
        "government_dividends": 0.0,
        "staffing": 0.0,
    }


def _classify_owner_building(
    owner_bid: int,
    target_bid: int,
    buildings: dict[int, dict[str, Any]],
    company_hq_ids: set[int],
    defs: PlaysetDefs,
) -> str:
    if owner_bid == target_bid:
        return "self_owned"
    ob = buildings.get(owner_bid)
    if ob is None:
        return "other_building"
    otype = ob["type"]
    if otype == PILLAR_MH:
        return "manor_house"
    if otype == PILLAR_FD:
        return "financial_district"
    if owner_bid in company_hq_ids or defs.is_company_hq_type(otype):
        return "company"
    return "other_building"


def _classify_queue_owner(
    elem: dict[str, Any],
    buildings: dict[int, dict[str, Any]],
    company_hq_ids: set[int],
    defs: PlaysetDefs,
) -> str:
    ident = elem.get("identity")
    if not isinstance(ident, dict):
        return "unknown"
    if "country" in ident:
        return "state"
    if "building" in ident:
        try:
            obid = int(ident["building"])
        except (ValueError, TypeError):
            return "unknown"
        return _classify_owner_building(obid, -1, buildings, company_hq_ids, defs)
    po = ident.get("potential_owner")
    if isinstance(po, dict):
        bt = str(po.get("building_type", ""))
        if bt == PILLAR_FD:
            return "financial_district"
        if bt == PILLAR_MH:
            return "manor_house"
        if defs.is_company_hq_type(bt):
            return "company"
        if bt:
            return "other_building"
    return "unknown"


# ---------------------------------------------------------------------------
# Main extraction pipeline
# ---------------------------------------------------------------------------


def extract_save(
    path: str | Path,
    *,
    game_dir: str | Path | None = None,
    mod_dirs: list[str | Path] | None = None,
    defs: PlaysetDefs | None = None,
) -> dict[str, Any]:
    """Extract a structured audit slice from a single Victoria 3 .v3 save."""
    t0 = time.perf_counter()
    save_path = Path(path)
    if not save_path.is_file():
        raise FileNotFoundError(f"Save file not found: {save_path}")

    if defs is None:
        defs = load_playset_defs(game_dir=game_dir, mod_dirs=mod_dirs)

    file_size = save_path.stat().st_size
    stream, is_zip, zf, diagnostics = _open_save_stream(save_path)

    meta_raw: dict[str, Any] = {}
    pops_by_state: dict[int, dict[str, list[Any]]] = {}
    countries_raw: dict[int, dict[str, Any]] = {}
    state_country: dict[int, int] = {}
    laws_raw: dict[int, list[tuple[str, str | None]]] = {}
    tech_raw: dict[int, list[str]] = {}
    buildings: dict[int, dict[str, Any]] = {}
    ownership_recs: list[tuple[int, int, str, int, int, bool]] = []
    companies_raw: list[dict[str, Any]] = []
    containers_raw: dict[int, dict[str, Any]] = {}
    all_fund_ids: set[int] = set()
    sections_seen: list[str] = []

    try:
        for line in stream:
            # Top-level named section starts at column 0 with [a-z_]+={
            b0 = line[0:1]
            if not b0 or not (97 <= b0[0] <= 122):
                continue
            eq = line.find(b"={")
            if eq <= 0:
                continue
            sec = line[:eq]
            if sec not in TARGET_SECTIONS:
                continue
            sections_seen.append(sec.decode("ascii"))
            if sec == b"meta_data":
                meta_raw = _parse_meta_data(stream)
            elif sec == b"pops":
                pops_by_state = _parse_pops(stream, defs)
            elif sec == b"country_manager":
                countries_raw = _parse_country_manager(stream)
                for c in countries_raw.values():
                    all_fund_ids.update(c["fund_ids"])
            elif sec == b"states":
                state_country = _parse_states(stream)
            elif sec == b"laws":
                laws_raw = _parse_laws(stream)
            elif sec == b"technology":
                tech_raw = _parse_technology(stream)
            elif sec == b"building_manager":
                buildings = _parse_buildings(stream)
            elif sec == b"building_ownership_manager":
                ownership_recs = _parse_ownership(stream)
            elif sec == b"companies":
                companies_raw = _parse_companies(stream)
            elif sec == b"script_container_manager":
                containers_raw = _parse_script_containers(stream, all_fund_ids)
    finally:
        stream.close()
        if zf is not None:
            zf.close()

    # Check completeness
    missing_secs = sorted(
        s.decode("ascii") for s in TARGET_SECTIONS if s.decode("ascii") not in sections_seen
    )
    if missing_secs:
        diagnostics.append(f"missing_sections:{','.join(missing_secs)}")

    # Identify alive countries (those owning >= 1 state) and stable keys
    alive_cids = set(state_country.values())
    cid_to_key: dict[int, str] = {}
    tag_counts: Counter[str] = Counter()
    for cid in sorted(alive_cids):
        c = countries_raw.get(cid)
        tag = c["tag"] if c and c["tag"] else f"C{cid}"
        tag_counts[tag] += 1
    for cid in sorted(alive_cids):
        c = countries_raw.get(cid)
        tag = c["tag"] if c and c["tag"] else f"C{cid}"
        # Disambiguate civil war / split tags by appending #cid if duplicate
        cid_to_key[cid] = f"{tag}#{cid}" if tag_counts[tag] > 1 else tag

    centralized_count = sum(
        1
        for cid in alive_cids
        if countries_raw.get(cid, {}).get("country_type") != "decentralized"
    )
    world_gdp = sum(
        c["gdp"]
        for cid, c in countries_raw.items()
        if cid in alive_cids and isinstance(c.get("gdp"), (int, float))
    )

    company_hq_ids: set[int] = {
        comp["building"] for comp in companies_raw if comp.get("building", -1) >= 0
    }

    # -----------------------------------------------------------------------
    # 1. Ownership + reconciliation + 4 sectors from building_manager
    # -----------------------------------------------------------------------
    total_building_levels = 0
    world_sectors: dict[str, dict[str, Any]] = {}
    country_sectors: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    railway_levels = Counter()
    fc_types = {k for k, group in defs.building_group.items()
                if "bg_financial_centre" in defs.group_ancestors(group)}
    fc = defaultdict(Counter)
    building_sector_map: dict[int, str] = {}

    for bid, b in buildings.items():
        lvl = b["levels"]
        total_building_levels += lvl
        if b["type"] in fc_types or b["type"].startswith("building_financial_centre"):
            key = cid_to_key.get(state_country.get(b["state"]))
            if key:
                fc[key].update(fc_goods_cost=b["cost"], fc_goods_sales=b["sales"], fc_gov_dividends=b["gov_divs"])
        if b["type"] in defs.railway_types:
            railway_levels[state_country.get(b["state"])] += lvl
        sec_key = defs.classify_building_sector(b["type"])
        building_sector_map[bid] = sec_key

        ws = world_sectors.get(sec_key)
        if ws is None:
            ws = _empty_sector_bucket()
            world_sectors[sec_key] = ws
        ws["levels"] += lvl
        if b["active"]:
            ws["active_levels"] += lvl
        ws["cash_reserves"] += b["cash"]
        ws["goods_sales"] += b["sales"]
        ws["goods_cost"] += b["cost"]
        ws["profit_after_reserves"] += b["profit"]
        ws["dividends"] += b["divs"]
        ws["government_dividends"] += b["gov_divs"]
        ws["staffing"] += b["staffing"]

        cid = state_country.get(b["state"], -1)
        ckey = cid_to_key.get(cid)
        if ckey:
            cs_map = country_sectors[ckey]
            cs = cs_map.get(sec_key)
            if cs is None:
                cs = _empty_sector_bucket()
                cs_map[sec_key] = cs
            cs["levels"] += lvl
            if b["active"]:
                cs["active_levels"] += lvl
            cs["cash_reserves"] += b["cash"]
            cs["goods_sales"] += b["sales"]
            cs["goods_cost"] += b["cost"]
            cs["profit_after_reserves"] += b["profit"]
            cs["dividends"] += b["divs"]
            cs["government_dividends"] += b["gov_divs"]
            cs["staffing"] += b["staffing"]

    # Ownership aggregation + per-building reconciliation
    own_sum_by_building: dict[int, int] = defaultdict(int)
    world_own_all = _empty_owner_bucket()
    world_own_sme = _empty_owner_bucket()
    world_own_by_sector: dict[str, dict[str, int]] = defaultdict(_empty_owner_bucket)
    country_own_all: dict[str, dict[str, int]] = defaultdict(_empty_owner_bucket)
    country_own_sme: dict[str, dict[str, int]] = defaultdict(_empty_owner_bucket)
    country_owned_abroad: Counter[str] = Counter()

    sme_sector_keys = frozenset({"e1", "e2", "e3", "e4"})
    total_ownership_levels = 0
    missing_owner_levels = 0

    orphan_details = []
    for target_b, lvl, okind, oid, rec_id, private in ownership_recs:
        missing_owner = ((okind == "building" and oid not in buildings)
                         or (okind == "country" and oid not in countries_raw) or not okind)
        if target_b not in buildings or missing_owner:
            orphan_details.append(dict(ownership_id=rec_id, target_id=target_b, owner_id=oid,
                                       owner_kind=okind, privatization=private, levels=lvl,
                                       missing_owner=missing_owner, missing_target=target_b not in buildings))
        total_ownership_levels += lvl
        own_sum_by_building[target_b] += lvl
        tb = buildings.get(target_b)
        if tb is None:
            continue

        target_cid = state_country.get(tb["state"], -1)
        target_ckey = cid_to_key.get(target_cid)
        sec_key = building_sector_map.get(target_b, "unknown")
        is_sme = sec_key in sme_sector_keys

        if okind == "country":
            cat = "state"
            owner_cid = oid
        elif okind == "building":
            cat = _classify_owner_building(oid, target_b, buildings, company_hq_ids, defs)
            ob = buildings.get(oid)
            if ob is None:
                missing_owner_levels += lvl
            owner_cid = state_country.get(ob["state"], -1) if ob else -1
        else:
            cat = "other_building"
            owner_cid = -1

        is_foreign = (owner_cid >= 0 and target_cid >= 0 and owner_cid != target_cid)

        world_own_all[cat] += lvl
        world_own_all["total"] += lvl
        if is_foreign:
            world_own_all["foreign_levels"] += lvl

        sb = world_own_by_sector[sec_key]
        sb[cat] += lvl
        sb["total"] += lvl
        if is_foreign:
            sb["foreign_levels"] += lvl

        if is_sme:
            world_own_sme[cat] += lvl
            world_own_sme["total"] += lvl
            if is_foreign:
                world_own_sme["foreign_levels"] += lvl

        if target_ckey:
            ca = country_own_all[target_ckey]
            ca[cat] += lvl
            ca["total"] += lvl
            if is_foreign:
                ca["foreign_levels"] += lvl
            if is_sme:
                cs = country_own_sme[target_ckey]
                cs[cat] += lvl
                cs["total"] += lvl
                if is_foreign:
                    cs["foreign_levels"] += lvl

        if is_foreign:
            owner_ckey = cid_to_key.get(owner_cid)
            if owner_ckey:
                country_owned_abroad[owner_ckey] += lvl

    mismatch_buildings = 0
    for bid, b in buildings.items():
        if own_sum_by_building.get(bid, 0) != b["levels"]:
            mismatch_buildings += 1
    # Preserve the raw ledger discrepancy separately from the live building check.
    orphan_ids = own_sum_by_building.keys() - buildings.keys()
    orphan_levels = sum(own_sum_by_building[i] for i in orphan_ids)

    # Median ownership shares across alive countries with SME levels > 0
    owner_cats = ("manor_house", "financial_district", "company", "state", "self_owned", "other_building")
    country_medians: dict[str, float | None] = {}
    for cat in owner_cats:
        shares = [
            bkt[cat] / bkt["total"]
            for bkt in country_own_sme.values()
            if bkt["total"] > 0
        ]
        country_medians[cat] = round(statistics.median(shares), 4) if shares else None

    ownership_by_country: dict[str, Any] = {}
    for cid in sorted(alive_cids):
        ckey = cid_to_key[cid]
        if ckey in country_own_all or ckey in country_owned_abroad:
            ownership_by_country[ckey] = {
                "id": cid,
                "all": country_own_all[ckey],
                "sme": country_own_sme[ckey],
                "owned_abroad": country_owned_abroad.get(ckey, 0),
            }

    # -----------------------------------------------------------------------
    # 2. Construction queues
    # -----------------------------------------------------------------------
    def _new_q_bucket() -> dict[str, Any]:
        return {"count": 0, "construction_left": 0.0, "speed": 0.0}

    q_world_by_owner: dict[str, dict[str, Any]] = defaultdict(_new_q_bucket)
    q_world_by_sector: dict[str, dict[str, Any]] = defaultdict(_new_q_bucket)
    q_world_priv = 0
    q_world_gov = 0
    q_world_left = 0.0
    q_world_speed = 0.0
    q_by_country: dict[str, Any] = {}

    for cid in sorted(alive_cids):
        c = countries_raw.get(cid)
        if not c:
            continue
        pq = c["private_queue"]
        gq = c["government_queue"]
        if not pq and not gq:
            continue
        ckey = cid_to_key[cid]
        c_by_owner: dict[str, dict[str, Any]] = defaultdict(_new_q_bucket)
        c_left = 0.0
        c_speed = 0.0
        for q_kind, elems in (("private", pq), ("government", gq)):
            for elem in elems:
                btype = str(elem.get("type", ""))
                try:
                    cleft = float(elem.get("construction_left", 0.0))
                except (ValueError, TypeError):
                    cleft = 0.0
                try:
                    cspeed = float(elem.get("construction_speed", 0.0))
                except (ValueError, TypeError):
                    cspeed = 0.0
                okind = _classify_queue_owner(elem, buildings, company_hq_ids, defs)
                skey = defs.classify_building_sector(btype) if btype else "unknown"

                if q_kind == "private":
                    q_world_priv += 1
                else:
                    q_world_gov += 1
                q_world_left += cleft
                q_world_speed += cspeed
                c_left += cleft
                c_speed += cspeed

                for tgt in (q_world_by_owner[okind], c_by_owner[okind], q_world_by_sector[skey]):
                    tgt["count"] += 1
                    tgt["construction_left"] += cleft
                    tgt["speed"] += cspeed

        q_by_country[ckey] = {
            "id": cid,
            "private_count": len(pq),
            "government_count": len(gq),
            "construction_left": round(c_left, 2),
            "speed": round(c_speed, 2),
            "by_owner_kind": {
                k: {
                    "count": v["count"],
                    "construction_left": round(v["construction_left"], 2),
                    "speed": round(v["speed"], 2),
                }
                for k, v in sorted(c_by_owner.items())
            },
        }

    # -----------------------------------------------------------------------
    # 3. Sectors (building slices + Ledgerdemain country sector variables)
    # -----------------------------------------------------------------------
    def _round_sector(d: dict[str, Any]) -> dict[str, Any]:
        return {
            "levels": d["levels"],
            "active_levels": d["active_levels"],
            "cash_reserves": round(d["cash_reserves"], 2),
            "goods_sales": round(d["goods_sales"], 2),
            "goods_cost": round(d["goods_cost"], 2),
            "profit_after_reserves": round(d["profit_after_reserves"], 2),
            "dividends": round(d["dividends"], 2),
            "government_dividends": round(d["government_dividends"], 2),
            "staffing": round(d["staffing"], 2),
        }

    sectors_by_country: dict[str, Any] = {}
    for cid in sorted(alive_cids):
        ckey = cid_to_key[cid]
        c = countries_raw.get(cid, {})
        cv = c.get("vars", {})
        sec_vars = {
            k: round(cv[k], 5)
            for k in (
                "zz_ef_sec_lv_1", "zz_ef_sec_lv_2", "zz_ef_sec_lv_3", "zz_ef_sec_lv_4",
                "zz_ef_sec_px_e1", "zz_ef_sec_px_e2", "zz_ef_sec_px_e3", "zz_ef_sec_px_e4",
                "zz_ef_sec_np_y", "zz_ef_sec_cap_rate", "zz_ef_sec_listed", "zz_ef_sec_inc",
                "zz_ef_fd_lv", "zz_ef_fd_pub",
            )
            if k in cv
        }
        cs_map = country_sectors.get(ckey)
        if cs_map or sec_vars:
            sectors_by_country[ckey] = {
                "id": cid,
                "buildings": {k: _round_sector(v) for k, v in sorted((cs_map or {}).items())},
                "mod_vars": sec_vars,
            }

    # -----------------------------------------------------------------------
    # 4. Populations (4 classes U/M/L/P + unknown)
    # -----------------------------------------------------------------------
    world_pops: dict[str, list[Any]] = {}
    country_pops: dict[int, dict[str, list[Any]]] = {}

    for sid, cls_map in pops_by_state.items():
        cid = state_country.get(sid, -1)
        c_map = country_pops.get(cid)
        if c_map is None and cid >= 0:
            c_map = {}
            country_pops[cid] = c_map
        for cls, acc in cls_map.items():
            # World merge
            wacc = world_pops.get(cls)
            if wacc is None:
                wacc = [0, 0, 0, 0, 0, 0, defaultdict(int)]
                world_pops[cls] = wacc
            for i in range(6):
                wacc[i] += acc[i]
            for wval, wcnt in acc[6].items():
                wacc[6][wval] += wcnt
            # Country merge
            if c_map is not None:
                cacc = c_map.get(cls)
                if cacc is None:
                    cacc = [0, 0, 0, 0, 0, 0, defaultdict(int)]
                    c_map[cls] = cacc
                for i in range(6):
                    cacc[i] += acc[i]
                for wval, wcnt in acc[6].items():
                    cacc[6][wval] += wcnt

    def _finalize_pop_map(pmap: dict[str, list[Any]]) -> dict[str, Any]:
        tot_pop = sum(acc[0] for acc in pmap.values())
        out: dict[str, Any] = {"total_pop": tot_pop, "classes": {}}
        literate = sum(acc[3] for acc in pmap.values())
        workforce = sum(acc[1] for acc in pmap.values())
        out["literacy"] = round(literate / tot_pop, 6) if tot_pop else None
        out["literacy_workforce"] = round(literate / workforce, 6) if workforce else None
        for cls in ("U", "M", "L", "P", "unknown"):
            acc = pmap.get(cls)
            if acc is None:
                if cls == "unknown":
                    continue
                out["classes"][cls] = {
                    "pop": 0, "share": 0.0, "workforce": 0, "dependents": 0,
                    "literacy": None, "wealth_mean": None, "wealth_median": None, "sol_mean": None,
                }
                continue
            n = acc[0]
            out["classes"][cls] = {
                "pop": n,
                "share": round(n / tot_pop, 5) if tot_pop > 0 else 0.0,
                "workforce": acc[1],
                "dependents": acc[2],
                "literacy": round(acc[3] / n, 4) if n > 0 else None,
                "wealth_mean": round(acc[4] / n, 3) if n > 0 else None,
                "wealth_median": _weighted_median_from_hist(acc[6]),
                "sol_mean": round(acc[5] / n, 3) if n > 0 else None,
            }
        return out

    pops_by_country_out: dict[str, Any] = {}
    for cid in sorted(alive_cids):
        ckey = cid_to_key[cid]
        pmap = country_pops.get(cid)
        if not pmap:
            continue
        entry = _finalize_pop_map(pmap)
        entry["id"] = cid
        cv = countries_raw.get(cid, {}).get("vars", {})
        cl_vars = {
            k: round(cv[k], 5)
            for k in ("zz_ef_cl_u", "zz_ef_cl_m", "zz_ef_cl_l", "zz_ef_cl_p")
            if k in cv
        }
        if cl_vars:
            entry["mod_cl_vars"] = cl_vars
        pops_by_country_out[ckey] = entry

    # -----------------------------------------------------------------------
    # 5. Laws and Technologies
    # -----------------------------------------------------------------------
    world_law_counts: Counter[str] = Counter()
    tech_gdp = Counter()
    world_key_tech_counts: Counter[str] = Counter()
    laws_tech_by_country: dict[str, Any] = {}

    for cid in sorted(alive_cids):
        ckey = cid_to_key[cid]
        active_laws = laws_raw.get(cid, [])
        techs = tech_raw.get(cid, [])
        if not active_laws and not techs:
            continue

        law_names = [ln for ln, _dt in active_laws]
        for ln in law_names:
            world_law_counts[ln] += 1

        econ_laws = [ln for ln in law_names if ln in KEY_ECONOMIC_LAWS]
        land_laws = [ln for ln in law_names if ln in KEY_LAND_LAWS]
        mon_laws = [
            ln for ln in law_names
            if ln in KEY_MONETARY_LAWS or ln.startswith("ld_cb_") or ln.startswith("law_ld_cb_")
        ]

        key_techs = KEY_TECH_SET.intersection(techs)
        for t in key_techs:
            world_key_tech_counts[t] += 1
            tech_gdp[t] += countries_raw.get(cid, {}).get("gdp") or 0

        laws_tech_by_country[ckey] = {
            "id": cid,
            "economic_laws": econ_laws,
            "land_laws": land_laws,
            "monetary_laws": mon_laws,
            "active_laws_count": len(law_names),
            "key_techs": sorted(key_techs),
            "acquired_techs_count": len(techs),
        }

    # -----------------------------------------------------------------------
    # 6. Funds and Companies
    # -----------------------------------------------------------------------
    companies_by_country: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for comp in companies_raw:
        cid = comp["country"]
        ckey = cid_to_key.get(cid)
        if not ckey:
            continue
        companies_by_country[ckey].append({
            "id": comp["id"],
            "type": comp["type"],
            "hq_building": comp["building"],
            "lv": _round_num(comp["vars"].get("zz_ef_co_lv"), 2),
            "np_y": _round_num(comp["vars"].get("zz_ef_co_np_y"), 2),
            "acc": _round_num(comp["vars"].get("zz_ef_co_acc"), 2),
            "debt": _round_num(comp["vars"].get("zz_ef_co_debt"), 2),
        })

    funds_by_country: dict[str, list[dict[str, Any]]] = defaultdict(list)
    world_fund_totals = {
        "fund_count": 0,
        "stress_funds": 0,
        "total_equity": 0.0,
        "total_debt": 0.0,
        "total_cash": 0.0,
        "total_bank_units": 0.0,
        "total_pop_units": 0.0,
    }

    for cid in sorted(alive_cids):
        c = countries_raw.get(cid)
        if not c or not c["fund_ids"]:
            continue
        ckey = cid_to_key[cid]
        for fid in dict.fromkeys(c["fund_ids"]):
            fv = containers_raw.get(fid)
            if fv is None:
                continue
            eq = float(fv.get("zz_ef_equity", 0.0) or 0.0)
            dbt = float(fv.get("zz_ef_debt", 0.0) or 0.0)
            csh = float(fv.get("zz_ef_cash", 0.0) or 0.0)
            bu = float(fv.get("zz_ef_bank_units", 0.0) or 0.0)
            pu = float(fv.get("zz_ef_pop_units", 0.0) or 0.0)
            nav = fv.get("zz_ef_nav")
            tot_units = bu + pu
            nav_calc = (eq / tot_units) if tot_units > 0 else None
            d2e = (dbt / eq) if eq > 0 else None

            world_fund_totals["fund_count"] += 1
            if eq <= 0:
                world_fund_totals["stress_funds"] += 1
            world_fund_totals["total_equity"] += eq
            world_fund_totals["total_debt"] += dbt
            world_fund_totals["total_cash"] += csh
            world_fund_totals["total_bank_units"] += bu
            world_fund_totals["total_pop_units"] += pu

            f_rec: dict[str, Any] = {
                "id": fid,
                "style": fv.get("zz_ef_style", ""),
                "kind": fv.get("zz_ef_kind", ""),
                "nav": _round_num(nav, 5) if isinstance(nav, (int, float)) else None,
                "nav_calc": _round_num(nav_calc, 5),
                "cash": round(csh, 2),
                "equity": round(eq, 5),
                "debt": round(dbt, 2),
                "target_debt": _round_num(fv.get("zz_ef_target_debt"), 2)
                if isinstance(fv.get("zz_ef_target_debt"), (int, float)) else None,
                "bank_units": round(bu, 5),
                "pop_units": round(pu, 5),
                "debt_to_equity": _round_num(d2e, 4),
                "stress": eq <= 0,
            }
            for rqk in ("b", "m", "e1", "e2", "e3", "e4"):
                v = fv.get(f"zz_ef_rq_tot_fd_{rqk}")
                if isinstance(v, (int, float)):
                    f_rec[f"rq_{rqk}"] = round(v, 2)
            funds_by_country[ckey].append(f_rec)

    elapsed = round(time.perf_counter() - t0, 3)

    return {
        "meta": {
            "schema_version": SCHEMA_VERSION,
            "source_file": str(save_path),
            "file_size_bytes": file_size,
            "is_zip": is_zip,
            "game_version": meta_raw.get("game_version"),
            "save_game_version": meta_raw.get("save_game_version"),
            "game_date": meta_raw.get("game_date"),
            "mods": meta_raw.get("mods", []),
            "alive_countries": len(alive_cids),
            "centralized_countries": centralized_count,
            "world_gdp": round(world_gdp, 2),
            "defs_sources": defs.sources,
            "elapsed_sec": elapsed,
            "diagnostics": diagnostics,
        },
        "fc_budget_summary": [dict(country=k, **fc[k]) for k in
                              sorted(fc, key=lambda k: -fc[k]["fc_goods_cost"])[:5]],
        "ownership": {
            "orphan_details": orphan_details,
            "reconciliation": {
                "orphan_target_levels": orphan_levels,
                "orphan_owner_levels": sum(r["levels"] for r in orphan_details if r["missing_owner"]),
                "orphan_self_owned_levels": sum(r["levels"] for r in orphan_details
                                                if r["owner_kind"] == "building" and r["target_id"] == r["owner_id"]),
                "orphan_privatization_levels": sum(r["levels"] for r in orphan_details if r["privatization"]),
                "total_building_levels": total_building_levels,
                "total_ownership_levels": total_ownership_levels,
                "diff": total_ownership_levels - total_building_levels,
                "mismatch_buildings": mismatch_buildings + len(orphan_ids),
                "missing_target_buildings": len(orphan_ids),
                "missing_target_levels": orphan_levels,
                "missing_owner_levels": missing_owner_levels,
                "matched_diff": total_ownership_levels - orphan_levels - total_building_levels,
                "matched_mismatch_buildings": mismatch_buildings,
                "buildings_count": len(buildings),
                "ownership_records_count": len(ownership_recs),
            },
            "world": {
                "all_levels": world_own_all,
                "sme_sectors_levels": world_own_sme,
                "excluded_non_sme_levels": world_own_all["total"] - world_own_sme["total"],
                "by_sector": {k: v for k, v in sorted(world_own_by_sector.items())},
                "country_medians_sme": country_medians,
            },
            "by_country": ownership_by_country,
        },
        "construction": {
            "world": {
                "private_count": q_world_priv,
                "government_count": q_world_gov,
                "total_count": q_world_priv + q_world_gov,
                "total_construction_left": round(q_world_left, 2),
                "total_speed": round(q_world_speed, 2),
                "by_owner_kind": {
                    k: {
                        "count": v["count"],
                        "construction_left": round(v["construction_left"], 2),
                        "speed": round(v["speed"], 2),
                    }
                    for k, v in sorted(q_world_by_owner.items())
                },
                "by_sector": {
                    k: {
                        "count": v["count"],
                        "construction_left": round(v["construction_left"], 2),
                        "speed": round(v["speed"], 2),
                    }
                    for k, v in sorted(q_world_by_sector.items())
                },
            },
            "by_country": q_by_country,
        },
        "railway_levels": {
            "world": sum(railway_levels.values()),
            "by_country": {key: railway_levels[cid] for cid, key in cid_to_key.items()},
        },
        "gdp_by_country": {key: countries_raw.get(cid, {}).get("gdp") for cid, key in cid_to_key.items()},
        "sectors": {
            "world": {k: _round_sector(v) for k, v in sorted(world_sectors.items())},
            "by_country": sectors_by_country,
        },
        "pops": {
            "world": _finalize_pop_map(world_pops),
            "by_country": pops_by_country_out,
        },
        "tech_progress": {
            k: {"countries": world_key_tech_counts[k],
                "gdp_share_pct": round(100 * tech_gdp[k] / world_gdp, 6) if world_gdp else None}
            for k in KEY_TECHNOLOGIES
        },
        "laws_and_tech": {
            "world": {
                "active_law_counts": dict(world_law_counts.most_common()),
                "key_tech_counts": {k: world_key_tech_counts.get(k, 0) for k in KEY_TECHNOLOGIES},
            },
            "by_country": laws_tech_by_country,
        },
        "funds_and_companies": {
            "world": {
                "company_count": len(companies_raw),
                "countries_with_companies": len(companies_by_country),
                "countries_with_funds": len(funds_by_country),
                "fund_count": world_fund_totals["fund_count"],
                "stress_funds": world_fund_totals["stress_funds"],
                "total_equity": round(world_fund_totals["total_equity"], 5),
                "total_debt": round(world_fund_totals["total_debt"], 2),
                "total_cash": round(world_fund_totals["total_cash"], 2),
                "total_bank_units": round(world_fund_totals["total_bank_units"], 5),
                "total_pop_units": round(world_fund_totals["total_pop_units"], 5),
            },
            "by_country": {
                ckey: {
                    "companies": companies_by_country.get(ckey, []),
                    "funds": funds_by_country.get(ckey, []),
                }
                for ckey in sorted(set(companies_by_country) | set(funds_by_country))
            },
        },
    }


def extract_saves(
    path_or_dir: str | Path,
    *,
    game_dir: str | Path | None = None,
    mod_dirs: list[str | Path] | None = None,
) -> dict[str, Any]:
    """Extract a single .v3 save or all *.v3 saves in a directory sequentially."""
    target = Path(path_or_dir)
    defs = load_playset_defs(game_dir=game_dir, mod_dirs=mod_dirs)

    if target.is_file():
        return extract_save(target, defs=defs)

    if not target.is_dir():
        raise FileNotFoundError(f"Path not found: {target}")

    files = sorted(target.glob("*.v3"))
    slices: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for fp in files:
        try:
            slices.append(extract_save(fp, defs=defs))
        except Exception as exc:
            skipped.append({"file": str(fp), "error": str(exc)})

    slices.sort(key=lambda s: (s.get("meta", {}).get("game_date") or "", s.get("meta", {}).get("source_file") or ""))
    return {
        "schema_version": SCHEMA_VERSION,
        "source_dir": str(target),
        "saves_count": len(slices),
        "skipped": skipped,
        "saves": slices,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Fast streaming Victoria 3 (.v3) save extractor for Ledgerdemain."
    )
    ap.add_argument("input", help="Path to a .v3 save file or a directory of *.v3 saves")
    ap.add_argument("-o", "--output", help="Output JSON path (default: stdout)")
    ap.add_argument("--game-dir", help="Path to vanilla Victoria 3 game directory")
    ap.add_argument("--mod-dir", action="append", default=[], help="Additional mod directory (repeatable)")
    ap.add_argument("--pretty", action="store_true", help="Pretty-print JSON with indent=2")
    args = ap.parse_args(argv)

    result = extract_saves(
        args.input,
        game_dir=args.game_dir,
        mod_dirs=args.mod_dir or None,
    )

    dump_kwargs: dict[str, Any] = {"ensure_ascii": False}
    if args.pretty:
        dump_kwargs["indent"] = 2
    else:
        dump_kwargs["separators"] = (",", ":")

    payload = json.dumps(result, **dump_kwargs)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
        meta = result.get("meta")
        if meta:
            rec = result["ownership"]["reconciliation"]
            print(
                f"OK {out_path} ({len(payload):,} bytes) | date={meta['game_date']} "
                f"| alive={meta['alive_countries']} | levels={rec['total_building_levels']} "
                f"(diff={rec['diff']}, mismatch={rec['mismatch_buildings']}) "
                f"| {meta['elapsed_sec']:.2f}s"
            )
        else:
            print(
                f"OK {out_path} ({len(payload):,} bytes) | saves={result['saves_count']} "
                f"| skipped={len(result['skipped'])}"
            )
    else:
        sys.stdout.write(payload)
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
